"""Manual SSH OCR tunnel shared through the client's existing /control mount."""
import argparse
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['start','stop','status'])
    parser.add_argument('--control-dir',type=Path,default=Path.home()/'.local/share/windows-vm-validation/control')
    parser.add_argument('--target',default='root@windows-computer.lan')
    parser.add_argument('--port',type=int,default=2222)
    args=parser.parse_args()
    root=args.control_dir.resolve();assert root.is_dir()
    data=root/'lumine-ocr.sock';master=root/'lumine-ocr-tunnel.ctl';marker=root/'lumine-ocr-tunnel.json'
    ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8','-p',str(args.port),'-S',str(master)]
    def control(action):
        return subprocess.run(ssh+['-O',action,args.target],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=12)
    def clean_owned_socket():
        if not marker.exists():
            if data.exists():raise RuntimeError('Unowned OCR socket; refusing to overwrite it')
            return
        record=json.loads(marker.read_text())
        assert record['socket']==str(data) and data.parent==root
        if data.is_socket():
            assert data.stat().st_uid==os.getuid();data.unlink()
    def health():
        connection=http.client.HTTPConnection('localhost',timeout=3)
        sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);sock.settimeout(3)
        try:
            sock.connect(str(data));connection.sock=sock;connection.request('GET','/health')
            response=connection.getresponse();value=json.loads(response.read(65536))
            assert (response.status==200 and value.get('status')=='ok'
                    and value.get('schema_version')==1
                    and value.get('engine') in ('rapidocr-cpu','rapidocr-cuda'))
            return value
        finally:connection.close();sock.close()
    running=control('check').returncode==0
    if args.action=='stop':
        if running:control('exit')
        clean_owned_socket()
        print(json.dumps({'tunnel_stopped':True,'socket':str(data)}));return
    if args.action=='status':
        print(json.dumps({'tunnel_running':running,'health':health() if running else None}));return
    if not running:
        clean_owned_socket()
        command=ssh+['-M','-fN','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15',
            '-o','ServerAliveCountMax=2','-o','StreamLocalBindUnlink=no','-o','StreamLocalBindMask=0117',
            '-L',str(data)+':127.0.0.1:8001',args.target]
        subprocess.run(command,check=True,timeout=12)
        marker.write_text(json.dumps({'socket':str(data),'target':args.target,'port':args.port})+'\n');marker.chmod(0o600)
        data.chmod(0o660)
        try:value=health()
        except Exception:
            control('exit');clean_owned_socket()
            raise RuntimeError('OCR unavailable; start server/start_ocr.py in the server container first') from None
    else:value=health()
    print(json.dumps({'tunnel_running':True,'socket':str(data),'mode':oct(data.stat().st_mode&0o777),'health':value}))


if __name__=='__main__':main()
