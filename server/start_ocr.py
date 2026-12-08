"""Start/stop only the optional loopback OCR process inside this container."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sysconfig
import time
import urllib.request


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python',required=True,help='Independent OCR environment Python')
    parser.add_argument('--data-dir',type=Path,default=Path('/app/.install-cache/ocr'))
    parser.add_argument('--model-dir',type=Path,help='External model mount (default: /models/ocr/PP-OCRv6-<size>)')
    parser.add_argument('--stop',action='store_true')
    parser.add_argument('--device',choices=['cpu','cuda'],default='cpu')
    parser.add_argument('--model-size',choices=['small','medium'])
    parser.add_argument('--port',type=int,default=8001)
    parser.add_argument('--threads',type=int)
    parser.add_argument('--startup-timeout',type=float,default=120)
    parser.add_argument('--cpu-fallback-port',type=int)
    args=parser.parse_args()
    args.model_size=args.model_size or ('medium' if args.device=='cuda' else 'small')
    args.model_dir=args.model_dir or Path('/models/ocr')/('PP-OCRv6-'+args.model_size)
    args.threads=args.threads or (2 if args.device=='cuda' else 4)
    if not 1 <= args.port <= 65535 or not 1 <= args.threads <= 8:
        parser.error('invalid port or thread count')
    if args.cpu_fallback_port is not None and (args.device!='cuda' or
            not 1 <= args.cpu_fallback_port <= 65535 or args.cpu_fallback_port in (8000,args.port)):
        parser.error('CPU fallback requires CUDA and a distinct loopback service port')
    root=args.data_dir.resolve();root.mkdir(parents=True,exist_ok=True,mode=0o700)
    uid,gid=(10001,10001) if os.geteuid()==0 else (os.getuid(),os.getgid())
    if os.geteuid()==0:os.chown(root,uid,gid)
    pidfile=root/'service.pid'
    pid=int(pidfile.read_text()) if pidfile.exists() else None
    alive=False
    if pid is not None:
        try:
            cmd=Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
            alive=b'sash.ocr_service' in cmd
            if not alive and any(cmd):raise RuntimeError('PID belongs to another process')
        except FileNotFoundError:pass
    if args.stop:
        if alive:
            os.kill(pid,signal.SIGTERM)
            deadline=time.monotonic()+10
            while Path(f'/proc/{pid}/cmdline').exists() and time.monotonic()<deadline:
                if not Path(f'/proc/{pid}/cmdline').read_bytes():break
                time.sleep(.1)
        print(json.dumps({'ocr_stopped':True,'pid':pid}));return
    if alive:
        def option(flag, default=None):
            key=flag.encode()
            return cmd[cmd.index(key)+1].decode() if key in cmd else default
        if (option('--port')!=str(args.port) or option('--device','cpu')!=args.device
                or option('--model-size','small')!=args.model_size
                or option('--model-dir')!=str(args.model_dir)
                or option('--cpu-fallback-port')!=(str(args.cpu_fallback_port) if args.cpu_fallback_port else None)):
            raise RuntimeError('Existing OCR configuration differs; stop this owned process first')
    if not alive:
        python=Path(args.python).absolute();assert python.is_file()
        env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parent),
                 OMP_NUM_THREADS=str(args.threads),OPENBLAS_NUM_THREADS='1',
                 MKL_NUM_THREADS=str(args.threads))
        if args.device=='cuda':
            # Reuse the image's CUDA 13/cuDNN libraries, without importing Torch
            # or installing anything into its environment. Only this child sees it.
            libs=sorted((Path(sysconfig.get_paths()['purelib'])/'nvidia').glob('*/lib'))
            env['LD_LIBRARY_PATH']=':'.join([*(str(p) for p in libs),
                                            env.get('LD_LIBRARY_PATH','')])
            env['CUDA_CACHE_PATH']=str(root/'cuda-cache')
        log=root/'service.log'
        fallback_args=['--cpu-fallback-port',str(args.cpu_fallback_port)] if args.cpu_fallback_port else []
        with log.open('ab') as output:
            p=subprocess.Popen([str(python),'-m','sash.ocr_service','--port',str(args.port),
                                '--threads',str(args.threads),'--device',args.device,
                                '--model-size',args.model_size,
                                '--model-dir',str(args.model_dir),*fallback_args],env=env,stdin=subprocess.DEVNULL,
                               stdout=output,stderr=output,start_new_session=True,user=uid,group=gid)
        log.chmod(0o600);pid=p.pid;pidfile.write_text(str(pid)+'\n');pidfile.chmod(0o600)
        if os.geteuid()==0:os.chown(pidfile,uid,gid);os.chown(log,uid,gid)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline=time.monotonic()+args.startup_timeout
    while True:
        if not Path(f'/proc/{pid}/cmdline').exists() or not Path(f'/proc/{pid}/cmdline').read_bytes():
            raise RuntimeError('OCR process exited; inspect private service.log')
        try:
            with opener.open(f'http://127.0.0.1:{args.port}/health',timeout=2) as r:health=json.load(r)
            assert health.get('engine')=='rapidocr-'+args.device
            assert health.get('model_size', 'small')==args.model_size
            assert health.get('pid', pid)==pid
            break
        except Exception:
            if time.monotonic()>deadline:raise RuntimeError('OCR startup failed; inspect private service.log') from None
            time.sleep(.2)
    print(json.dumps({'ocr_pid':pid,'health':health,'listener':f'127.0.0.1:{args.port}'}))


if __name__=='__main__':main()
