#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
: "${LUMINE_VM_ENV:?Set LUMINE_VM_ENV to the private runtime.env file}"
compose=(docker compose --env-file "$LUMINE_VM_ENV" -f "$here/compose.yaml")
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
    assert memory['MemAvailable'] >= 6*1024**3, 'Need >=6 GiB available memory for the 4 GiB desktop VM and host headroom'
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
