#!/usr/bin/env python3
"""Authorized direct copy in bounded streaming-tar batches; no SHA256 pass.

Only reclaim staging files after Windows tar exits successfully for a full
batch. The original source PC must retain its installation as backup.
"""
import argparse
import base64
import json
import os
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import sqlite3
import stat
from pathlib import Path, PureWindowsPath
import secrets
import select
import shutil
import subprocess
import tarfile
import threading
import time

from qga import QGA


RELAY = r'''
import asyncio, sys
async def pipe(reader, writer):
    while data := await reader.read(262144):
        writer.write(data)
        await writer.drain()
async def handle(reader, writer):
    remote = None
    tasks = []
    try:
        upstream, remote = await asyncio.wait_for(asyncio.open_connection(sys.argv[1], int(sys.argv[2])), 10)
        tasks = [asyncio.create_task(pipe(reader, remote)), asyncio.create_task(pipe(upstream, writer))]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done: task.result()
    except (OSError, TimeoutError):
        pass
    finally:
        for task in tasks: task.cancel()
        if tasks: await asyncio.gather(*tasks, return_exceptions=True)
        for endpoint in (remote, writer):
            if endpoint is not None:
                endpoint.close()
                try: await endpoint.wait_closed()
                except OSError: pass
async def main():
    server = await asyncio.start_server(handle, '127.0.0.1', int(sys.argv[2]))
    print('READY', flush=True)
    try: await asyncio.wait_for(asyncio.to_thread(sys.stdin.buffer.read), 7200)
    finally:
        server.close()
        await server.wait_closed()
asyncio.run(main())
'''

def inventory(source):
    source = Path(source).resolve(strict=True)
    if source in {Path('/'), Path.home().resolve(), Path(__file__).resolve().parents[2]}:
        raise ValueError('Source must be a specific installation directory, not a broad root')
    if not source.is_dir():
        raise ValueError('Source is not a directory')
    files, directories, folded = [], [], set()
    for base, dirs, names in os.walk(source, followlinks=False):
        for name in dirs + names:
            path = Path(base) / name
            if path.is_symlink():
                raise ValueError('Symbolic links are not supported')
            relative = path.relative_to(source).as_posix()
            windows = PureWindowsPath(relative)
            if windows.drive or windows.is_absolute() or '..' in windows.parts:
                raise ValueError('Unsafe relative path')
            key = relative.casefold()
            if key in folded:
                raise ValueError('Case-insensitive destination collision')
            folded.add(key)
        for name in dirs:
            directories.append((Path(base) / name).relative_to(source).as_posix())
        for name in names:
            path = Path(base) / name
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Only regular source files are supported')
            files.append(dict(relative=path.relative_to(source).as_posix(), bytes=info.st_size,
                              inode=info.st_ino, mtime=info.st_mtime_ns, ctime=info.st_ctime_ns))
    return source, sorted(files, key=lambda row: row['relative']), sorted(directories)

class Ledger:
    def __init__(self, source, database, floor_bytes=50 * 1024**3, space_path=None):
        self.source = Path(source).resolve(strict=True)
        self.floor_bytes = floor_bytes
        self.space_path = Path(space_path or self.source).resolve(strict=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(database, check_same_thread=False)
        os.chmod(database, 0o600)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.db.execute('''CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY, relative TEXT UNIQUE NOT NULL, bytes INTEGER NOT NULL,
            inode INTEGER NOT NULL, mtime INTEGER NOT NULL, ctime INTEGER NOT NULL,
            sha256 TEXT, status TEXT NOT NULL DEFAULT 'pending')''')
        existing = self.db.execute("SELECT value FROM meta WHERE key='source'").fetchone()
        if existing:
            if existing[0] != str(self.source):
                raise ValueError('Ledger belongs to a different source')
            # Recover a crash between unlink and the final journal update.
            for row in self.db.execute("SELECT * FROM files WHERE status!='deleted'").fetchall():
                if not (self.source / row['relative']).exists():
                    if row['status'] not in ('verified', 'copied') or (row['status'] == 'verified' and not row['sha256']):
                        raise RuntimeError('Unverified source file is missing')
                    self.db.execute("UPDATE files SET status='deleted' WHERE id=?", (row['id'],))
        else:
            _, files, directories = inventory(self.source)
            self.db.executemany('INSERT INTO files(relative,bytes,inode,mtime,ctime) VALUES(:relative,:bytes,:inode,:mtime,:ctime)', files)
            self.db.executemany('INSERT INTO meta VALUES(?,?)', [('source', str(self.source)), ('directories', json.dumps(directories)), ('run_id', secrets.token_hex(8))])
        self.db.commit()

    def get(self, number):
        with self.lock:
            row = self.db.execute('SELECT * FROM files WHERE id=?', (number,)).fetchone()
            if row is None:
                raise ValueError('Unknown file id')
            return dict(row)

    def checked_path(self, row):
        path = self.source / row['relative']
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(self.source):
            raise RuntimeError('Source path changed or escaped its approved root')
        info = path.stat()
        if (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (row['inode'], row['bytes'], row['mtime'], row['ctime']):
            raise RuntimeError('Source changed since inventory; not copying or reclaiming')
        return path


    def progress(self):
        with self.lock:
            all_count, all_bytes = self.db.execute('SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM files').fetchone()
            done, done_bytes = self.db.execute("SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM files WHERE status='deleted'").fetchone()
        return dict(files=done, total_files=all_count, bytes=done_bytes, total_bytes=all_bytes,
                    GiB=round(done_bytes / 1024**3, 2), total_GiB=round(all_bytes / 1024**3, 2))

    def close(self):
        self.db.close()

class TransferServer(ThreadingHTTPServer):
    daemon_threads = True
    def verify_request(self, request, client_address):
        return client_address[0] == self.allowed_peer

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *_):
        pass  # Never log headers/tokens or install-directory contents.

    def authorized(self):
        if not hmac.compare_digest(self.headers.get('X-Transfer-Token', ''), self.server.token):
            self.send_error(403)
            return False
        return True


def guest_write(qga, path, content):
    handle = qga.call('guest-file-open', dict(path=path, mode='w'))
    try:
        result = qga.call('guest-file-write', {'handle': handle, 'buf-b64': base64.b64encode(content).decode()})
        if result.get('count') != len(content):
            raise RuntimeError('Private guest configuration write was incomplete')
    finally:
        qga.call('guest-file-close', dict(handle=handle))

class TarHandler(Handler):
    def do_GET(self):
        if not self.authorized():
            return
        if self.path != '/payload':
            self.send_error(404)
            return
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-tar')
            self.send_header('Connection', 'close')
            self.end_headers()
            with tarfile.open(fileobj=self.wfile, mode='w|', format=tarfile.PAX_FORMAT, bufsize=1024*1024) as archive:
                for row in self.server.batch:
                    source=self.server.ledger.checked_path(row)
                    info=archive.gettarinfo(str(source),arcname=row['relative'])
                    info.mtime=int(info.mtime);info.mode=0o644
                    info.uid=info.gid=0;info.uname=info.gname=''
                    with source.open('rb') as stream:
                        archive.addfile(info,stream)
            self.wfile.flush()
            self.server.sent=True
        except (OSError,RuntimeError):
            self.server.sent=False


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--runtime',type=Path,required=True)
    p.add_argument('--destination',default=r'C:\Games\miHoYo Launcher')
    p.add_argument('--listen',required=True)
    p.add_argument('--allowed-peer',required=True)
    p.add_argument('--vm-container',default='lumine-windows')
    p.add_argument('--reclaim-copied',action='store_true',required=True)
    a=p.parse_args()
    for address in (a.listen,a.allowed_peer):
        value=ipaddress.ip_address(address)
        if not value.is_private or value.is_unspecified or value.is_loopback:
            p.error("Use explicit private Docker bridge addresses")
    destination = PureWindowsPath(a.destination)
    if not destination.is_absolute() or len(destination.parts) < 3 or any(c in a.destination for c in '\r\n"'):
        p.error('Use a specific absolute guest installation directory')
    runtime=a.runtime.resolve(strict=True);state=runtime/'game-import'
    state.mkdir(mode=0o700, exist_ok=True)
    ledger=Ledger(a.source,state/'ledger.sqlite3',space_path=runtime/'storage')
    prior=ledger.db.execute("SELECT value FROM meta WHERE key='destination'").fetchone()
    if prior and prior[0].casefold()!=a.destination.casefold():raise RuntimeError('Ledger destination differs; migrate completed files first')
    if not prior and ledger.progress()['files']:raise RuntimeError('Completed files have no destination binding; inspect before resuming')
    ledger.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',('destination',a.destination))
    ledger.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',('mode','direct-copy-no-sha256'));ledger.db.commit()
    server=TransferServer((a.listen,0),TarHandler);server.allowed_peer=a.allowed_peer
    server.token=secrets.token_hex(32);server.ledger=ledger;server.batch=[];server.sent=False
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    relay=None;config_dir=r'C:\ProgramData\Lumine2Direct-'+secrets.token_hex(8)
    config_path=config_dir+r'\config.json';qga_path=runtime/'control/qga.sock'
    start=time.monotonic();initial=ledger.progress()['bytes']
    try:
        relay=subprocess.Popen(['docker','exec','-i','--user','1000:1000',a.vm_container,'python3','-u','-c',RELAY,a.listen,str(server.server_port)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        ready,_,_=select.select([relay.stdout],[],[],15)
        if not ready or relay.stdout.readline().strip()!='READY':raise RuntimeError('Loopback relay failed')
        with QGA(qga_path) as q:
            script=r'''$ErrorActionPreference='Stop';$p='__DIR__';New-Item -ItemType Directory -Path $p | Out-Null;$acl=[Security.AccessControl.DirectorySecurity]::new();$acl.SetAccessRuleProtection($true,$false);foreach($s in @('S-1-5-18','S-1-5-32-544')){$id=[Security.Principal.SecurityIdentifier]::new($s);$rule=[Security.AccessControl.FileSystemAccessRule]::new($id,[Security.AccessControl.FileSystemRights]::FullControl,[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow);$acl.AddAccessRule($rule)};Set-Acl -LiteralPath $p -AclObject $acl'''.replace('__DIR__',config_dir)
            r=q.powershell(script)
            if r['exitcode']!=0:raise RuntimeError('Private configuration setup failed')
            guest_write(q,config_path,json.dumps(dict(url=f'http://{a.listen}:{server.server_port}',token=server.token,destination=a.destination)).encode())
        while time.monotonic()-start<7200:
            rows=ledger.db.execute("SELECT * FROM files WHERE status!='deleted' ORDER BY bytes DESC,id").fetchall()
            if not rows:break
            batch=[];batch_bytes=0
            for row in rows:
                batch.append(dict(row));batch_bytes+=row['bytes']
                if batch_bytes>=1024**3 or len(batch)>=1000:break
            if shutil.disk_usage(runtime).free-batch_bytes<50*1024**3:raise RuntimeError('Host free-space floor reached')
            server.batch=batch;server.sent=False
            script=r'''
$ErrorActionPreference='Stop';$cfg=Get-Content -LiteralPath '__CONFIG__' -Raw|ConvertFrom-Json
$web=[Net.WebClient]::new();$web.Proxy=$null;$web.Headers['X-Transfer-Token']=$cfg.token
$pi=[Diagnostics.ProcessStartInfo]::new();$pi.FileName='C:\Windows\System32\tar.exe';$pi.Arguments='-xf - -C "'+$cfg.destination+'"';$pi.UseShellExecute=$false;$pi.CreateNoWindow=$true;$pi.RedirectStandardInput=$true;$pi.RedirectStandardError=$true
$proc=[Diagnostics.Process]::new();$proc.StartInfo=$pi;$started=$false;$stream=$null
try{
 if(-not $proc.Start()){throw 'tar did not start'};$started=$true;$err=$proc.StandardError.ReadToEndAsync()
 $stream=$web.OpenRead($cfg.url+'/payload');$stream.CopyTo($proc.StandardInput.BaseStream,1048576);$stream.Dispose();$stream=$null
 $proc.StandardInput.Close();$proc.WaitForExit()
 if($proc.ExitCode -ne 0){throw ('tar failed: '+$err.Result)}
 'COPY_OK'
}finally{
 if($stream){$stream.Dispose()};$web.Dispose()
 if($started -and -not $proc.HasExited){$proc.StandardInput.Close();if(-not $proc.WaitForExit(5000)){$proc.Kill()}}
 $proc.Dispose()
}
'''.replace('__CONFIG__',config_path)
            with QGA(qga_path) as q:r=q.powershell(script,timeout=600)
            if r['exitcode']!=0 or 'COPY_OK' not in r['stdout'] or not server.sent:
                raise RuntimeError('Batch did not complete; source retained: '+r['stderr'].replace(server.token,'[redacted]')[:600])
            for row in batch:
                path=ledger.checked_path(row)
                ledger.db.execute("UPDATE files SET status='copied' WHERE id=?",(row['id'],));ledger.db.commit()
                path.unlink()
                ledger.db.execute("UPDATE files SET status='deleted' WHERE id=?",(row['id'],));ledger.db.commit()
            progress=ledger.progress();elapsed=time.monotonic()-start
            rate=(progress['bytes']-initial)/max(1,elapsed)
            progress.update(MiB_per_second=round(rate/1024**2,1),remaining_minutes=round((progress['total_bytes']-progress['bytes'])/max(1,rate)/60,1),host_free_GiB=round(shutil.disk_usage(runtime).free/1024**3,1))
            print(json.dumps(progress),flush=True)
        else:raise TimeoutError('Finite transfer limit reached')
        result=ledger.progress();result.update(mode='direct-copy-no-sha256',destination=a.destination,elapsed_seconds=round(time.monotonic()-start,1))
        (state/'direct-result.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)
        if relay:
            relay.stdin.close();relay.wait(timeout=15)
        with QGA(qga_path) as q:
            q.powershell("Remove-Item -LiteralPath '"+config_path+"' -Force -ErrorAction SilentlyContinue;if(Test-Path -LiteralPath '"+config_dir+"'){[IO.Directory]::Delete('"+config_dir+"')};exit 0")
        ledger.close()


if __name__=='__main__':main()
