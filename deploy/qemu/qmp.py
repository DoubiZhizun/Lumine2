#!/usr/bin/env python3
"""One-shot QMP control; connecting or closing never restarts the VM."""
import argparse
import json
import os
from pathlib import Path
import socket
import time


class QMP:
    def __init__(self, path, timeout=15):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(timeout)
        self.sock.connect(str(path))
        self.stream = self.sock.makefile('rwb')
        self.sequence = 0
        if 'QMP' not in self._read():
            self.close()
            raise RuntimeError('Not a QMP server')
        self.call('qmp_capabilities')

    def _read(self):
        line = self.stream.readline()
        if not line:
            raise ConnectionError('QMP disconnected')
        return json.loads(line)

    def call(self, command, arguments=None):
        self.sequence += 1
        request = {'execute': command, 'id': self.sequence}
        if arguments is not None:
            request['arguments'] = arguments
        self.stream.write((json.dumps(request) + '\n').encode())
        self.stream.flush()
        while True:
            reply = self._read()
            if reply.get('id') != self.sequence:
                continue
            if 'error' in reply:
                raise RuntimeError(reply['error'])
            return reply['return']

    def key(self, code, down):
        return self.call('input-send-event', {'events': [
            {'type': 'key', 'data': {'down': down, 'key': {'type': 'qcode', 'data': code}}}
        ]})

    def text(self, text, interval=0.015):
        plain = {' ': 'spc', '-': 'minus', '=': 'equal', '.': 'dot',
                 '/': 'slash', '\\': 'backslash', ';': 'semicolon',
                 "'": 'apostrophe', '[': 'bracket_left', ']': 'bracket_right',
                 ',': 'comma', '`': 'grave_accent', '\n': 'ret'}
        shifted = dict(zip('!@#$%^&*()', '1234567890'))
        shifted.update({'_': 'minus', '+': 'equal', ':': 'semicolon',
                        '"': 'apostrophe', '?': 'slash', '|': 'backslash',
                        '<': 'comma', '>': 'dot', '{': 'bracket_left',
                        '}': 'bracket_right', '~': 'grave_accent'})
        for char in text:
            shift = char.isupper() or char in shifted
            code = shifted.get(char, plain.get(char, char.lower()))
            if char not in plain and char not in shifted and not char.isascii():
                raise ValueError('Only ASCII typing is supported')
            try:
                if shift:
                    self.key('shift', True)
                self.key(code, True)
                self.key(code, False)
            finally:
                if shift:
                    self.key('shift', False)
            time.sleep(interval)

    def run_dialog(self, command):
        if len(command) > 240:
            raise ValueError('Keep Run dialog commands short; use a console for longer commands')
        self.call('send-key', {'keys': [{'type': 'qcode', 'data': 'meta_l'},
                                      {'type': 'qcode', 'data': 'r'}], 'hold-time': 80})
        time.sleep(.6)
        self.text(command)
        self.key('ret', True)
        self.key('ret', False)

    def close(self):
        self.stream.close()
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--socket', type=Path, default=Path(os.environ.get('QEMU_QMP_SOCKET', '/control/qmp.sock')))
    commands = p.add_subparsers(dest='command', required=True)
    commands.add_parser('status')
    shot = commands.add_parser('screenshot')
    shot.add_argument('filename', help='Absolute path inside the QEMU container, e.g. /control/screen.png')
    key = commands.add_parser('key')
    key.add_argument('qcode', help='QEMU key name, such as shift, tab or ret')
    args = p.parse_args()
    with QMP(args.socket) as qmp:
        if args.command == 'status':
            result = {'status': qmp.call('query-status'), 'kvm': qmp.call('query-kvm')}
        elif args.command == 'screenshot':
            if not args.filename.startswith('/control/') or '..' in Path(args.filename).parts:
                p.error('Save screenshots inside /control/')
            result = qmp.call('screendump', {'filename': args.filename, 'format': 'png'})
        else:
            try:
                qmp.key(args.qcode, True)
            finally:
                qmp.key(args.qcode, False)
            result = {'key': args.qcode, 'released': True}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
