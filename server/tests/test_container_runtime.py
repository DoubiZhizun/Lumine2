"""Real child-process/container lifecycle with the upstream OCR model loader."""
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from sash.container_runtime import Settings, Supervisor, check_health, healthy


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


CHILD = '''import http.server,json,os,sys,threading,time
from pathlib import Path
root=Path(sys.argv[1]);kind=sys.argv[2];port=int(sys.argv[3])
(root/(kind+'.pid')).write_text(str(os.getpid()))
if kind=='ocr' and (root/'ocr-fail').exists():raise SystemExit(7)
if kind=='server' and (root/'server-delay').exists():time.sleep(2)
if kind=='ocr':time.sleep(.6)
body={'status':'ok','engine':'sash','busy':False} if kind=='server' else {
 'status':'ok','engine':'rapidocr-cuda','model_size':'medium','actor_idle_guard':True,
 'providers':[['CUDAExecutionProvider'],['CUDAExecutionProvider']]}
class Handler(http.server.BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  raw=json.dumps(body).encode();self.send_response(200)
  self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
with http.server.HTTPServer(('127.0.0.1',port),Handler) as server:
 if kind=='ocr' and (root/'ocr-exit').exists():
  threading.Timer(.8,lambda:os._exit(8)).start()
 if kind=='server' and (root/'server-exit').exists():
  threading.Timer(1.6,lambda:os._exit(9)).start()
 server.serve_forever(poll_interval=.1)
'''


class ContainerRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = {'APP_DIR': str(self.root), 'OCR_ENABLED': 'gpu',
                    'OCR_MODEL_DIR': str(self.root/'models'), 'OCR_DATA_DIR': str(self.root/'cache'),
                    'OCR_PYTHON': str(self.root/'ocr-python'), 'PORT': str(port()),
                    'OCR_PORT': str(port()), 'SERVER_STARTUP_TIMEOUT': '4',
                    'OCR_STARTUP_TIMEOUT': '4', 'CONTAINER_STOP_TIMEOUT': '2'}
        while self.env['PORT'] == self.env['OCR_PORT']:
            self.env['OCR_PORT'] = str(port())
        (self.root/'child.py').write_text(CHILD)
        for script, kind, endpoint in [('start.sh','server','PORT'),('ocr-python','ocr','OCR_PORT')]:
            command = shlex.join([sys.executable, str(self.root/'child.py'), str(self.root), kind, self.env[endpoint]])
            p = self.root/script; p.write_text('#!/bin/sh\nexec '+command+'\n');p.chmod(0o700)

    def tearDown(self):
        self.tmp.cleanup()

    def test_runtime_commands_preserve_server_args_and_select_gpu_only(self):
        cfg = Settings.from_env(self.env)
        self.assertEqual(cfg.server_command(['--idle-reset-secs','3600'])[-2:], ['--idle-reset-secs','3600'])
        cmd = cfg.ocr_command()
        self.assertEqual(cmd[cmd.index('--device')+1], 'cuda')
        self.assertEqual(cmd[cmd.index('--actor-port')+1], self.env['PORT'])
        self.assertNotIn('--cpu-fallback-port', cmd)

    def test_health_requires_both_services_when_ocr_enabled(self):
        cfg = Settings.from_env(self.env)
        with patch('sash.container_runtime.healthy', side_effect=[True,False]):
            self.assertFalse(check_health(cfg))
        with patch('sash.container_runtime.healthy', return_value=True) as probe:
            self.assertTrue(check_health(replace(cfg, ocr_enabled=False)))
            self.assertEqual(probe.call_count, 1)

    def test_invalid_runtime_settings_fail(self):
        for changes in ({'OCR_ENABLED':'cpu'}, {'OCR_PORT':self.env['PORT']},
                        {'SERVER_STARTUP_TIMEOUT':'nan'}, {'CONTAINER_STOP_TIMEOUT':'-1'}):
            with self.assertRaises(ValueError):Settings.from_env({**self.env, **changes})

    def test_health_rejects_malformed_cpu_or_fallback_responses(self):
        valid={'status':'ok','engine':'rapidocr-cuda','model_size':'medium','actor_idle_guard':True,
               'providers':[['CUDAExecutionProvider'],['CUDAExecutionProvider']]}
        bodies=[[],{**valid,'providers':[None,None]},
                {**valid,'providers':[['CPUExecutionProvider'],['CPUExecutionProvider']]},
                {**valid,'cpu_fallback_port':8003}]
        for body in bodies:
            with patch('sash.container_runtime.urllib.request.build_opener') as opener:
                opener.return_value.open.return_value=io.BytesIO(json.dumps(body).encode())
                self.assertFalse(healthy(int(self.env['OCR_PORT']),ocr=True))
        with patch('sash.container_runtime.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=io.BytesIO(json.dumps(valid).encode())
            self.assertTrue(healthy(int(self.env['OCR_PORT']),ocr=True))

    def start(self):
        code = '''import json,signal,sys
from sash.container_runtime import Settings,Supervisor
cfg=Settings.from_env(json.loads(sys.argv[1]))
s=Supervisor(cfg);signal.signal(signal.SIGTERM,s.signal);signal.signal(signal.SIGINT,s.signal)
raise SystemExit(s.run(['--idle-reset-secs','3600']))
'''
        return subprocess.Popen([sys.executable,'-c',code,json.dumps(self.env)],
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)

    def wait_until(self, condition, child, timeout=5):
        deadline=time.monotonic()+timeout
        while not condition():
            if child.poll() is not None:
                self.fail('Runtime exited before expected readiness: '+child.communicate()[1])
            if time.monotonic()>deadline:self.fail('Runtime readiness timed out')
            time.sleep(.03)

    def assert_children_gone(self):
        for name in ('server','ocr'):
            p=self.root/(name+'.pid')
            if not p.exists():continue
            with self.assertRaises(ProcessLookupError):os.kill(int(p.read_text()),0)

    def finish(self, child):
        if child.poll() is None:
            child.send_signal(signal.SIGTERM)
        try:child.communicate(timeout=6)
        except subprocess.TimeoutExpired:
            child.kill();child.communicate();raise

    def test_sigterm_stops_and_reaps_both_real_children(self):
        child=self.start();cfg=Settings.from_env(self.env)
        try:
            self.wait_until(lambda:healthy(cfg.server_port),child)
            self.assertFalse(healthy(cfg.ocr_port,ocr=True))
            self.wait_until(lambda:check_health(cfg),child)
            child.send_signal(signal.SIGTERM);child.communicate(timeout=5)
            self.assertEqual(child.returncode,0);self.assert_children_gone()
        finally:self.finish(child)

    def test_ocr_start_failure_shuts_down_server(self):
        (self.root/'ocr-fail').touch();child=self.start()
        try:
            child.communicate(timeout=6)
            self.assertEqual(child.returncode,1);self.assert_children_gone()
        finally:self.finish(child)

    def test_ocr_later_exit_shuts_down_server_and_fails_container(self):
        (self.root/'ocr-exit').touch();child=self.start();cfg=Settings.from_env(self.env)
        try:
            self.wait_until(lambda:check_health(cfg),child)
            child.communicate(timeout=6)
            self.assertEqual(child.returncode,1);self.assert_children_gone()
        finally:self.finish(child)

    def test_server_exit_shuts_down_ocr_and_fails_container(self):
        (self.root/'server-exit').touch();child=self.start();cfg=Settings.from_env(self.env)
        try:
            self.wait_until(lambda:check_health(cfg),child)
            child.communicate(timeout=6)
            self.assertEqual(child.returncode,1);self.assert_children_gone()
        finally:self.finish(child)

    def test_sigterm_during_server_loading_does_not_start_ocr(self):
        (self.root/'server-delay').touch();child=self.start()
        try:
            self.wait_until(lambda:(self.root/'server.pid').exists(),child)
            child.send_signal(signal.SIGTERM);child.communicate(timeout=5)
            self.assertEqual(child.returncode,0);self.assertFalse((self.root/'ocr.pid').exists())
            self.assert_children_gone()
        finally:self.finish(child)


if __name__=='__main__':unittest.main()
