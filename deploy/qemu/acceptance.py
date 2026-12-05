#!/usr/bin/env python3
"""Bounded synthetic desktop acceptance with unconditional guest cleanup.

Requires a booted, logged-in disposable test desktop, no other input owner,
private Compose env paths, and explicit --synthetic-desktop-confirmed.
No scheduled task, policy bypass, GPU handoff, model reset or model inference.
"""
import argparse
import base64
import json
import os
import re
from pathlib import Path
import subprocess
import time

from qga import QGA
from qmp import QMP

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--runtime',type=Path,required=True)
p.add_argument('--deploy-env',type=Path,required=True)
p.add_argument('--save-failure-frame',action='store_true',help='Opt in to a private synthetic failure screenshot')
p.add_argument('--report-prefix',default='phase1-acceptance',help='Fresh basename inside the private evidence directory')
p.add_argument('--synthetic-desktop-confirmed',action='store_true',required=True)
a=p.parse_args()
if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*',a.report_prefix):p.error('Use a report basename, not a path')
report=a.runtime/'evidence'/(a.report_prefix+'.json')
attempt=a.runtime/'evidence'/(a.report_prefix+'-attempt.json')
if report.exists() or attempt.exists():p.error('Evidence already exists; choose a fresh --report-prefix')
repo=Path(__file__).resolve().parents[2]
control=a.runtime/'control'
compose=['docker','compose','--env-file',str(a.deploy_env),'-f',str(repo/'client/compose.linux.yaml')]
result={'capture_source':'qmp-virtual-display','game_tested':False,'gpu_passthrough_tested':False}

def ps(script):
    with QGA(control/'qga.sock') as q:
        r=q.powershell(script,timeout=30)
    if r['exitcode']!=0 or r['stderr'].strip():raise RuntimeError(r['stderr'] or r['stdout'])
    return r['stdout'].strip().lstrip('\ufeff')

def state():
    # The UI refreshes this file. A reader can race an atomic replacement;
    # retry only this read, never repeat inputs to hide a failed action.
    for attempt in range(6):
        try:
            value=json.loads(ps("Get-Content 'C:\\Lumine2\\smoke-state.json' -Raw"))
            if abs(time.time()*1000-value['time'])>2000:raise RuntimeError('Stale synthetic state')
            return value
        except (RuntimeError,json.JSONDecodeError):
            if attempt==5:raise
            time.sleep(.1)
def released():
    s=state()
    assert not any(s[k] for k in ('wDown','shiftDown','leftDown','rightDown')),s
    return s

def vm_identity():
    return subprocess.check_output(['docker','inspect','--format','{{.Id}} {{.State.Pid}} {{.State.StartedAt}}','lumine-windows'],text=True).strip()

before=vm_identity()
with QMP(control/'qmp.sock') as q:
    original_pointer=next(m for m in q.call('query-mice') if m['current'])
boot=ps('(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString("o")')
launched=False
frames_before=set((a.runtime/'frames').iterdir())
try:
    # Exact test paths only; refuse to replace a pre-existing script.
    ps("$paths=@('C:\\Lumine2\\GuestSmoke.cs','C:\\Lumine2\\Lumine2Smoke.exe','C:\\Lumine2\\smoke-state.json','C:\\Lumine2\\smoke-state.json.tmp','C:\\Lumine2\\smoke-events.jsonl'); if(@($paths | Where-Object { Test-Path -LiteralPath $_ }).Count){throw 'Test artifacts already exist; inspect before retry'}; New-Item -ItemType Directory -Force 'C:\\Lumine2' | Out-Null")
    with QGA(control/'qga.sock') as q:
        handle=q.call('guest-file-open',{'path':'C:\\Lumine2\\GuestSmoke.cs','mode':'w'})
        launched=True
        try:q.call('guest-file-write',{'handle':handle,'buf-b64':base64.b64encode((Path(__file__).parent/'GuestSmoke.cs').read_bytes()).decode()})
        finally:q.call('guest-file-close',{'handle':handle})
    launched=True
    ps("Add-Type -Path 'C:\\Lumine2\\GuestSmoke.cs' -OutputAssembly 'C:\\Lumine2\\Lumine2Smoke.exe' -OutputType WindowsApplication -ReferencedAssemblies 'System.Windows.Forms','System.Drawing','System.Web.Extensions'")
    with QMP(control/'qmp.sock') as q:
        q.run_dialog('c:\\lumine2\\lumine2smoke.exe')
        q.call('send-key', {'keys':[{'type':'qcode','data':'ret'}], 'hold-time':100})
    for _ in range(20):
        time.sleep(.5)
        try:
            s=state()
            if s['foreground'] and (s['width'],s['height'])==(1920,1080):break
        except RuntimeError:pass
    else:raise RuntimeError('Test window did not become foreground at 1080p')
    probe=subprocess.check_output(compose+['run','--rm','--no-deps','client','--probe'],text=True,timeout=60)
    result['probe']=json.loads(probe[probe.index('{\n'):])
    for scenario in ['basic','exception']:
        output=subprocess.check_output(compose+['run','--rm','--no-deps','-e','RUN_QMP_ACCEPTANCE=1','--entrypoint','python','client','tests/windows_acceptance.py',scenario],text=True,timeout=30)
        result[scenario]=json.loads(output.strip())
        time.sleep(.3);released()
    marker=a.runtime/'client-logs/acceptance-held.json';marker.unlink(missing_ok=True)
    subprocess.run(compose+['run','-d','--no-deps','--name','lumine-acceptance-signal','-e','RUN_QMP_ACCEPTANCE=1','--entrypoint','python','client','tests/windows_acceptance.py','signal'],check=True,capture_output=True,timeout=30)
    try:
        for _ in range(60):
            if marker.exists():break
            time.sleep(.1)
        else:raise RuntimeError('Signal worker did not hold inputs')
        time.sleep(.3)
        held=state();assert held['foreground'] and held['wDown'] and held['shiftDown'] and held['leftDown'],held
        started=time.monotonic()
        subprocess.run(['docker','stop','-t','15','lumine-acceptance-signal'],check=True,capture_output=True,timeout=20)
        result['stop_ms']=round((time.monotonic()-started)*1000,2)
        result['stop_exitcode']=int(subprocess.check_output(['docker','inspect','--format','{{.State.ExitCode}}','lumine-acceptance-signal'],text=True))
        assert result['stop_exitcode']==0
        time.sleep(.3);result['released_after_signal']=released()
    finally:
        subprocess.run(['docker','stop','-t','15','lumine-acceptance-signal'],capture_output=True,timeout=20)
        subprocess.run(['docker','rm','lumine-acceptance-signal'],capture_output=True,timeout=15)
        marker.unlink(missing_ok=True)
    # Hard kill is deliberately NOT treated as key-up. A new trusted client
    # must acquire the released owner lock and drain the private held ledger.
    marker.unlink(missing_ok=True)
    subprocess.run(compose+['run','-d','--no-deps','--name','lumine-acceptance-crash','-e','RUN_QMP_ACCEPTANCE=1','--entrypoint','python','client','tests/windows_acceptance.py','signal'],check=True,capture_output=True,timeout=30)
    try:
        for _ in range(60):
            if marker.exists():break
            time.sleep(.1)
        else:raise RuntimeError('Crash worker did not hold inputs')
        subprocess.run(['docker','kill','lumine-acceptance-crash'],check=True,capture_output=True,timeout=15)
        time.sleep(.3)
        held=state()
        result['held_after_hard_kill']={key:held[key] for key in ('wDown','shiftDown','leftDown')}
        subprocess.run(compose+['run','--rm','--no-deps','client','--release-inputs'],check=True,capture_output=True,timeout=30)
        time.sleep(.3);released()
        result['explicit_recovery_released']=True
    finally:
        subprocess.run(['docker','stop','-t','15','lumine-acceptance-crash'],capture_output=True,timeout=20)
        subprocess.run(compose+['run','--rm','--no-deps','client','--release-inputs'],check=True,capture_output=True,timeout=30)
        subprocess.run(['docker','rm','lumine-acceptance-crash'],capture_output=True,timeout=15)
        marker.unlink(missing_ok=True)
    events=[json.loads(line.lstrip('\ufeff')) for line in ps("Get-Content 'C:\\Lumine2\\smoke-events.jsonl'").splitlines() if line.strip()]
    result['synthetic_events']=events
    attempt.write_text(json.dumps(result,indent=2))
    for kind,value in [('key-down','W'),('key-up','W'),('button-down','Left'),('button-up','Left'),('button-down','Right'),('button-up','Right'),('button-down','Middle'),('button-up','Middle'),('wheel',120),('wheel',-120)]:
        assert any(e['kind']==kind and e['value']==value for e in events),(kind,value)
    moves=[e['value'] for e in events if e['kind']=='move'];assert len(moves)>1 and moves[0]!=moves[-1],moves
    click_positions=[e['value'] for e in events if e['kind']=='button-down-position']
    expected=result['basic']['expected_final_click_position']
    assert len(click_positions)>=3 and all(abs(a-b)<=2 for a,b in zip(click_positions[1],expected)),click_positions
    assert all(abs(a-b)<=2 for a,b in zip(click_positions[2],expected)),click_positions
    result['relative_pointer_click_positions']=click_positions[:3]
    result['guest_input_events']={'count':len(events),'verified':['W-down/up','left/right/middle-down/up','relative-motion','wheel+120/-120']}
    result['vm_identity_unchanged']=vm_identity()==before
    result['guest_boot_unchanged']=ps('(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString("o")')==boot
    assert result['vm_identity_unchanged'] and result['guest_boot_unchanged']
    with QMP(control/'qmp.sock') as q:
        final_pointer=next(m for m in q.call('query-mice') if m['current'])
    result['pointer_restored']=original_pointer==final_pointer and not (control/'lumine-pointer-owner.json').exists()
    assert result['pointer_restored'],final_pointer
except BaseException:
    if a.save_failure_frame:
        try:
            with QMP(control/'qmp.sock') as q:
                q.call('screendump', {'filename':'/frames/acceptance-focus-failure.png','format':'png'})
        except (OSError,RuntimeError):pass
    raise
finally:
    # Terminate only the exact synthetic script process we created, then remove
    # only its known test files. This runs on both success and failure.
    if launched:
        ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'Lumine2Smoke.exe' -and $_.ExecutablePath -eq 'C:\\Lumine2\\Lumine2Smoke.exe' } | ForEach-Object { Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }; Start-Sleep -Milliseconds 300; Remove-Item -LiteralPath 'C:\\Lumine2\\GuestSmoke.cs','C:\\Lumine2\\Lumine2Smoke.exe','C:\\Lumine2\\smoke-state.json.tmp','C:\\Lumine2\\smoke-state.json','C:\\Lumine2\\smoke-events.jsonl' -Force -ErrorAction SilentlyContinue; exit 0")
    # A deliberately killed worker cannot run its frame cleanup. Remove only
    # new client UUID frame files created during this single-owner test.
    for frame in set((a.runtime/'frames').iterdir())-frames_before:
        if re.fullmatch(r'lumine-[0-9a-f]{32}\.ppm',frame.name):
            frame.unlink(missing_ok=True)
output=report
output.write_text(json.dumps(result,indent=2));output.chmod(0o600)
print(json.dumps({k:v for k,v in result.items() if k != 'synthetic_events'},indent=2))
