#!/usr/bin/env bash
# Native same-host SPICE window; never starts/stops/recreates Windows.
set -euo pipefail
unit=lumine-local-console.service
case "${1:-help}" in
  start)
    (( EUID != 0 )) || { echo 'Run the viewer as your logged-in desktop user.' >&2; exit 1; }
    : "${LUMINE_VM_ENV:?Set LUMINE_VM_ENV to the private runtime.env file}"
    command -v remote-viewer >/dev/null || { echo 'Install virt-viewer from your distribution repository.' >&2; exit 1; }
    uri=$(python3 - "$LUMINE_VM_ENV" <<'PY'
from pathlib import Path
import stat,sys
from urllib.parse import quote
values={}
for line in Path(sys.argv[1]).read_text().splitlines():
    if '=' in line and not line.lstrip().startswith('#'):
        key,value=line.split('=',1);values[key.strip()]=value.strip().strip('"').strip("'")
assert values.get('WINDOWS_VM_LOCAL_CONSOLE','off')=='spice', 'Enable the optional SPICE channel before a normal Windows start'
path=Path(values['WINDOWS_VM_RUNTIME'])/'control/spice.sock'
assert path.is_absolute() and path.is_socket(), 'SPICE socket is unavailable; inspect the running Windows configuration'
assert not stat.S_IMODE(path.stat().st_mode)&0o007, 'SPICE socket must be private to the trusted IO owner/group'
print('spice+unix://'+quote(str(path)))
PY
)
    if systemctl --user is-active --quiet "$unit"; then
      systemctl --user show "$unit" -p ActiveState -p MainPID
      exit 0
    fi
    systemd-run --user --unit=lumine-local-console --collect \
      --property=MemoryMax=384M --property=CPUQuota=100% --property=TasksMax=64 \
      --property=NoNewPrivileges=yes \
      /usr/bin/remote-viewer --auto-resize=never --full-screen \
      --spice-disable-usbredir --spice-disable-audio \
      --title='Lumine2 Windows (local)' "$uri"
    ;;
  stop) systemctl --user stop "$unit" ;;
  status) systemctl --user show "$unit" -p ActiveState -p MainPID -p MemoryCurrent ;;
  *) echo 'Usage: local-console.sh {start|stop|status}; window only, not the VM.'; exit 2 ;;
esac
