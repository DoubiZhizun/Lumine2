"""Own the model server and optional GPU OCR, without importing either engine."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import sysconfig
import threading
import time
import urllib.request


def enabled(value, name='OCR_ENABLED'):
    if value in ('1', 'true', 'gpu'):
        return True
    if value in ('0', 'false'):
        return False
    raise ValueError(f'{name} must be gpu/1/true or 0/false')


@dataclass(frozen=True)
class Settings:
    app_dir: Path
    ocr_enabled: bool
    ocr_python: str
    model_dir: Path
    data_dir: Path
    server_port: int = 8000
    ocr_port: int = 8001
    ocr_host: str = '0.0.0.0'
    server_timeout: float = 1200
    ocr_timeout: float = 120
    stop_timeout: float = 30

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        value = cls(
            app_dir=Path(env.get('APP_DIR', '/app/server')),
            ocr_enabled=enabled(env.get('OCR_ENABLED', '0')),
            ocr_python=env.get('OCR_PYTHON', '/opt/ocr-gpu-venv/bin/python'),
            model_dir=Path(env.get('OCR_MODEL_DIR', '/models/ocr/PP-OCRv6-medium')),
            data_dir=Path(env.get('OCR_DATA_DIR', '/app/.install-cache/ocr-gpu')),
            server_port=int(env.get('PORT', '8000')),
            ocr_port=int(env.get('OCR_PORT', '8001')),
            ocr_host=env.get('OCR_HOST', '0.0.0.0'),
            server_timeout=float(env.get('SERVER_STARTUP_TIMEOUT', '1200')),
            ocr_timeout=float(env.get('OCR_STARTUP_TIMEOUT', '120')),
            stop_timeout=float(env.get('CONTAINER_STOP_TIMEOUT', '30')),
        )
        if not all(1 <= port <= 65535 for port in (value.server_port, value.ocr_port)):
            raise ValueError('Invalid service port')
        if value.ocr_enabled and value.server_port == value.ocr_port:
            raise ValueError('Server and OCR require distinct ports')
        if value.ocr_host not in ('127.0.0.1', '0.0.0.0'):
            raise ValueError('Invalid OCR_HOST')
        if not (0 < value.server_timeout <= 3600 and 0 < value.ocr_timeout <= 600
                and 0 < value.stop_timeout <= 120):
            raise ValueError('Invalid service timeout')
        return value

    def server_command(self, args):
        return ['/bin/bash', str(self.app_dir / 'start.sh'), *args]

    def ocr_command(self):
        return [self.ocr_python, '-m', 'sash.ocr_service', '--device', 'cuda',
                '--model-size', 'medium', '--model-dir', str(self.model_dir),
                '--host', self.ocr_host, '--port', str(self.ocr_port),
                '--actor-port', str(self.server_port), '--threads', '2']


def healthy(port, *, ocr=False):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f'http://127.0.0.1:{port}/health', timeout=1) as response:
            body = json.load(response)
        if not isinstance(body, dict) or body.get('status') != 'ok':
            return False
        if not ocr:
            return body.get('engine') == 'sash'
        providers = body.get('providers', [])
        return (body.get('engine') == 'rapidocr-cuda'
                and body.get('model_size') == 'medium'
                and body.get('actor_idle_guard') is True
                and isinstance(providers, list) and len(providers) == 2
                and all(isinstance(p, list) and p and p[0] == 'CUDAExecutionProvider' for p in providers)
                and body.get('cpu_fallback_port') is None)
    except (OSError, ValueError):
        return False


def check_health(settings):
    return (healthy(settings.server_port)
            and (not settings.ocr_enabled or healthy(settings.ocr_port, ocr=True)))


class Supervisor:
    def __init__(self, settings):
        self.settings = settings
        self.children = []
        self.stopping = threading.Event()

    def signal(self, _number, _frame):
        self.stopping.set()

    def spawn(self, command, env):
        child = subprocess.Popen(command, env=env, cwd=self.settings.app_dir,
                                 start_new_session=True)
        self.children.append(child)
        return child

    def any_exited(self):
        return any(child.poll() is not None for child in self.children)

    def wait_ready(self, port, timeout, *, ocr=False):
        deadline = time.monotonic() + timeout
        while not self.stopping.is_set():
            if self.any_exited():
                raise RuntimeError('A service exited before both services were ready')
            if healthy(port, ocr=ocr):
                return
            if time.monotonic() >= deadline:
                raise RuntimeError('OCR startup timed out' if ocr else 'Server startup timed out')
            self.stopping.wait(.2)

    def stop_children(self):
        for child in reversed(self.children):
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        deadline = time.monotonic() + self.settings.stop_timeout
        for child in reversed(self.children):
            try:
                child.wait(timeout=max(.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()

    def run(self, args):
        cfg = self.settings
        try:
            if cfg.ocr_enabled:
                if not Path(cfg.ocr_python).is_file():
                    raise ValueError('GPU OCR environment missing; build with WITH_OCR=gpu')
            env = dict(os.environ, PYTHONPATH=str(cfg.app_dir) + (
                os.pathsep + os.environ['PYTHONPATH'] if os.environ.get('PYTHONPATH') else ''))
            self.spawn(cfg.server_command(args), env)
            self.wait_ready(cfg.server_port, cfg.server_timeout)
            if cfg.ocr_enabled and not self.stopping.is_set():
                cfg.data_dir.mkdir(parents=True, exist_ok=True)
                libraries = sorted((Path(sysconfig.get_paths()['purelib']) / 'nvidia').glob('*/lib'))
                ocr_env = dict(env, OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='2',
                               CUDA_CACHE_PATH=str(cfg.data_dir / 'cuda-cache'),
                               LD_LIBRARY_PATH=os.pathsep.join([
                                   *(str(p) for p in libraries), env.get('LD_LIBRARY_PATH', '')]))
                self.spawn(cfg.ocr_command(), ocr_env)
                self.wait_ready(cfg.ocr_port, cfg.ocr_timeout, ocr=True)
            if not self.stopping.is_set():
                print(json.dumps({'event': 'container_ready', 'gpu_ocr': cfg.ocr_enabled}), flush=True)
            while not self.stopping.wait(.2):
                if self.any_exited():
                    raise RuntimeError('A required service exited')
            return 0
        except (OSError, ValueError, RuntimeError) as exc:
            print(str(exc), file=sys.stderr, flush=True)
            return 1
        finally:
            self.stop_children()


def main(args=None):
    args = sys.argv[1:] if args is None else args
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args == ['--healthcheck']:
        return 0 if check_health(settings) else 1
    if args in (['--help'], ['-h']):
        return subprocess.call(settings.server_command(args))
    supervisor = Supervisor(settings)
    signal.signal(signal.SIGTERM, supervisor.signal)
    signal.signal(signal.SIGINT, supervisor.signal)
    return supervisor.run(args)


if __name__ == '__main__':
    raise SystemExit(main())
