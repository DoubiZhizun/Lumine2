#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
: "${LUMINE_VM_ENV:?Set LUMINE_VM_ENV to the private runtime.env file}"
compose=(docker compose --env-file "$LUMINE_VM_ENV" -f "$here/compose.yaml")
configuration=$(python3 - "$LUMINE_VM_ENV" <<'PY_PROFILE'
from pathlib import Path
import sys
values={}
for line in Path(sys.argv[1]).read_text().splitlines():
    if '=' in line and not line.lstrip().startswith('#'):
        key,value=line.split('=',1);values[key.strip()]=value.strip().strip('"').strip("'")
profile=values.get('WINDOWS_VM_PROFILE','desktop')
if profile not in ('desktop','game'):raise SystemExit('Unknown Windows VM profile')
console=values.get('WINDOWS_VM_LOCAL_CONSOLE','off')
if console not in ('off','spice'):raise SystemExit('Unknown local Windows console')
print(profile,console)
PY_PROFILE
)
read -r profile local_console <<< "$configuration"
export LUMINE_SPICE_ARGS=''
if [[ "$local_console" == spice ]]; then
  export LUMINE_SPICE_ARGS='-spice unix=on,addr=/control/spice.sock,disable-ticketing=on,image-compression=off,jpeg-wan-compression=never,zlib-glz-wan-compression=never,streaming-video=off,max-refresh-rate=30,disable-copy-paste=on,disable-agent-file-xfer=on'
fi
if [[ "$profile" == game ]]; then
  compose+=(-f "$here/compose.game.yaml")
fi
case "${1:-help}" in
  start)
    if [[ "$(docker inspect --format '{{.State.Running}}' lumine-windows 2>/dev/null || true)" == true ]]; then
      "${compose[@]}" ps
      exit 0
    fi
    # Refuse accidental installation over a missing/wrong persistent mount.
    python3 - "$LUMINE_VM_ENV" <<'PY'
from pathlib import Path
import sys, shutil, subprocess
values={}
for line in Path(sys.argv[1]).read_text().splitlines():
    if '=' in line and not line.lstrip().startswith('#'):
        key,value=line.split('=',1);values[key.strip()]=value.strip().strip('"').strip("'")
runtime=Path(values['WINDOWS_VM_RUNTIME'])
assert runtime.is_absolute(), 'Runtime path must be absolute'
for name in ['data.qcow2','windows_secure.vars','windows_secure.tpm','windows.mac']:
    assert (runtime/'storage'/name).is_file(), f'Missing preserved guest state: {name}; refusing installation'
assert (runtime/'windows.env').is_file(), 'Missing private Windows environment file'
assert (runtime/'frames').is_dir(), 'Create the scoped, group-writable frames directory first'
assert Path(values['WINDOWS_VM_ISO']).is_file(), 'Missing original ISO'
assert shutil.disk_usage(runtime).free >= 50*1024**3, 'Less than 50 GiB real host free space'
status=subprocess.run(['docker','inspect','--format','{{.State.Running}}','lumine-windows'],capture_output=True,text=True)
if status.stdout.strip() != 'true':
    memory={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:')}
    game=values.get('WINDOWS_VM_PROFILE','desktop')=='game'
    needed=(10 if game else 6)*1024**3
    assert memory['MemAvailable'] >= needed, f'Need >={needed//1024**3} GiB available memory for the selected VM and host headroom'
    if game:
        import re
        devices=[values.get('WINDOWS_VM_GPU_PCI',''),values.get('WINDOWS_VM_AUDIO_PCI','')]
        group=values.get('WINDOWS_VM_VFIO_GROUP','')
        assert re.fullmatch(r'[0-9]+',group), 'Set the exact reviewed VFIO group'
        assert len(set(devices))==2 and all(re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]',b) for b in devices), 'Set two exact PCI functions'
        for bdf in devices:
            pci=Path('/sys/bus/pci/devices')/bdf
            assert (pci/'driver').resolve().name=='vfio-pci', 'Host GPU handoff must be completed manually first'
            assert (pci/'iommu_group').resolve().name==group, 'IOMMU group changed'
            assert {p.name for p in (pci/'iommu_group/devices').iterdir()}==set(devices), 'Unexpected device in IOMMU group'
        assert (Path('/dev/vfio')/group).exists(), 'VFIO group is unavailable'
print('Existing guest disk/firmware/TPM and resource checks passed; no installation requested.')
PY
    "${compose[@]}" up -d --pull never
    ;;
  status) "${compose[@]}" ps ;;
  stop)
    python3 - "$LUMINE_VM_ENV" "$here" <<'PY_STOP'
from pathlib import Path
import sys, subprocess, time
sys.path.insert(0,sys.argv[2])
from qga import QGA
values={}
for line in Path(sys.argv[1]).read_text().splitlines():
    if '=' in line and not line.lstrip().startswith('#'):
        key,value=line.split('=',1);values[key.strip()]=value.strip().strip('"').strip("'")
r=subprocess.run(['docker','inspect','--format','{{.State.Running}}','lumine-client'],capture_output=True,text=True)
if r.stdout.strip()=='true':raise SystemExit('Stop the client before shutting down Windows')
with QGA(Path(values['WINDOWS_VM_RUNTIME'])/'control/qga.sock') as guest:
    result=guest.powershell('shutdown.exe /s /t 3',timeout=15)
    if result['exitcode']!=0:raise SystemExit('Guest rejected shutdown; inspect the console')
for _ in range(120):
    running=subprocess.check_output(['docker','inspect','--format','{{.State.Running}}','lumine-windows'],text=True).strip()
    if running=='false':
        print('Windows shut down normally; disk/TPM/firmware retained');break
    time.sleep(1)
else:raise SystemExit('Windows has not exited; no force-stop performed. Inspect the console.')
PY_STOP
    ;;
  *) echo 'Usage: vm.sh {start|status|stop}; stop client and save guest work before stopping Windows.'; exit 2 ;;
esac
