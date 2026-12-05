#!/usr/bin/env bash
# Native same-host SPICE window; never starts/stops/recreates Windows.
set -euo pipefail
unit=lumine-local-console.service
case "${1:-help}" in
  start)
    (( EUID != 0 )) || { echo 'Run the viewer as your logged-in desktop user.' >&2; exit 1; }
    : "${LUMINE_VM_ENV:?Set LUMINE_VM_ENV to the private runtime.env file}"
    command -v spicy >/dev/null || { echo 'Install spice-client-gtk from your distribution repository.' >&2; exit 1; }
    if systemctl --user is-active --quiet "$unit"; then
      systemctl --user show "$unit" -p ActiveState -p MainPID
      exit 0
    fi
    configuration=$(python3 - "$LUMINE_VM_ENV" <<'PY'
from pathlib import Path
import os,stat,sys
from urllib.parse import quote
values={}
for line in Path(sys.argv[1]).read_text().splitlines():
    if '=' in line and not line.lstrip().startswith('#'):
        key,value=line.split('=',1);values[key.strip()]=value.strip().strip('"').strip("'")
assert values.get('WINDOWS_VM_LOCAL_CONSOLE','off')=='spice', 'Enable the optional SPICE channel before a normal Windows start'
path=Path(values['WINDOWS_VM_RUNTIME'])/'control/spice.sock'
assert path.is_absolute() and path.is_socket(), 'SPICE socket is unavailable; inspect the running Windows configuration'
assert not stat.S_IMODE(path.stat().st_mode)&0o007, 'SPICE socket must be private to the trusted IO owner/group'
# Dedicated application settings; never alter the desktop user's global SPICE preferences.
config=Path(values['WINDOWS_VM_RUNTIME'])/'local-console-config'
settings=config/'spicy/settings'
settings.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
config.chmod(0o700);settings.parent.chmod(0o700)
temporary=settings.with_name('settings.tmp')
fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
with os.fdopen(fd,'w') as stream:
    stream.write('''# Managed by Lumine2: reset to view-only on every launch.
[general]
disable-inputs=true
grab-keyboard=true
grab-mouse=true
resize-guest=false
scaling=true
auto-clipboard=false
auto-usbredir=false
sync-modifiers=false
[ui]
toolbar=true
statusbar=true
''')
os.replace(temporary,settings)
print('spice+unix://'+quote(str(path)))
print(config)
PY
)
    mapfile -t settings <<< "$configuration"
    systemd-run --user --unit=lumine-local-console --collect \
      --property=MemoryMax=384M --property=CPUQuota=100% --property=TasksMax=64 \
      --property=NoNewPrivileges=yes \
      --setenv="XDG_CONFIG_HOME=${settings[1]}" \
      --setenv=GDK_BACKEND=x11 \
      /usr/bin/spicy \
      --spice-disable-usbredir --spice-disable-audio \
      --spice-preferred-compression=off \
      --title='Lumine2 Windows' --uri="${settings[0]}"
    ;;
  stop) systemctl --user stop "$unit" ;;
  status) systemctl --user show "$unit" -p ActiveState -p MainPID -p MemoryCurrent ;;
  *) echo 'Usage: local-console.sh {start|stop|status}; window only, not the VM.'; exit 2 ;;
esac
