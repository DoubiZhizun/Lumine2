#!/usr/bin/env python3
"""Small QEMU Guest Agent client for this Windows validation VM."""
import base64
import json
import os
from pathlib import Path
import secrets
import socket
import time


class QGA:
    def __init__(self, path, timeout=15):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(timeout)
        self.sock.connect(str(path))
        self.stream = self.sock.makefile('rwb')
        token = secrets.randbits(40)
        request = {'execute': 'guest-sync-delimited', 'arguments': {'id': token}}
        self.stream.write(b'\xff' + (json.dumps(request) + '\n').encode())
        self.stream.flush()
        # An interrupted old request can generate a parse error before the
        # sentinel. Per the QGA protocol discard everything until our delimited
        # synchronization response arrives.
        while True:
            line = self.stream.readline()
            if not line:
                self.close()
                raise ConnectionError('Guest Agent disconnected during synchronization')
            if b'\xff' not in line:
                continue
            reply = json.loads(line.split(b'\xff', 1)[1])
            if reply.get('return') == token:
                break

    def call(self, name, arguments=None):
        request = {'execute': name}
        if arguments is not None:
            request['arguments'] = arguments
        self.stream.write((json.dumps(request) + '\n').encode())
        self.stream.flush()
        while True:
            line = self.stream.readline()
            if not line:
                raise ConnectionError('Guest Agent disconnected')
            reply = json.loads(line.lstrip(b'\xff'))
            if 'error' in reply:
                raise RuntimeError(reply['error'])
            if 'return' in reply:
                return reply['return']

    def powershell(self, script, timeout=180):
        script = "$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false); " + script
        encoded = base64.b64encode(script.encode('utf-16le')).decode()
        result = self.call('guest-exec', {
            'path': 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe',
            'arg': ['-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
            'capture-output': True,
        })
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.call('guest-exec-status', {'pid': result['pid']})
            if status.get('exited'):
                return {'exitcode': status.get('exitcode'),
                        'stdout': base64.b64decode(status.get('out-data', '')).decode('utf-8', errors='replace'),
                        'stderr': base64.b64decode(status.get('err-data', '')).decode('utf-8', errors='replace'),
                        'truncated': status.get('out-truncated', False) or status.get('err-truncated', False)}
            time.sleep(.5)
        raise TimeoutError(f'Guest process {result["pid"]} exceeded {timeout} seconds; inspect before retrying')

    def close(self):
        self.stream.close()
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


if __name__ == '__main__':
    with QGA(Path(os.environ.get('QEMU_QGA_SOCKET', '/control/qga.sock'))) as client:
        print(json.dumps(client.call('guest-info')))
