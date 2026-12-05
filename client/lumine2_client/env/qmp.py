"""Serialized, bounded QMP connections. Never restart or stop the VM."""
import json
import socket
import threading


class QMP:
    def __init__(self, path, timeout=2):
        self.path, self.timeout = str(path), timeout
        self.lock = threading.Lock()
        self.sock = self.stream = None
        self.sequence = 0
        try:
            self.sock = socket.socket(socket.AF_UNIX)
            self.sock.settimeout(timeout)
            self.sock.connect(self.path)
            self.stream = self.sock.makefile('rwb')
            if 'QMP' not in self._read():
                raise RuntimeError('Not a QMP server')
            self.call('qmp_capabilities')
        except BaseException:
            self.close()
            raise

    def _read(self):
        line = self.stream.readline(1024 * 1024)
        if not line:
            raise ConnectionError('QMP disconnected; stop and reconnect to clear input')
        return json.loads(line)

    def call(self, command, arguments=None):
        with self.lock:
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
                    raise RuntimeError(f'QMP {command}: {reply["error"]}')
                return reply['return']

    def close(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        if self.sock is not None:
            self.sock.close()
            self.sock = None
