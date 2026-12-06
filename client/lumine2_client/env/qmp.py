"""Serialized, bounded QMP connections. Never restart or stop the VM."""
import json
import socket
import threading
import time
from collections import deque

from lumine2_client.runtime_log import emit, exception_details, safe_message


class QMP:
    def __init__(self, path, timeout=2, *, diagnostics=None):
        self.path, self.timeout = str(path), timeout
        self.diagnostics = diagnostics
        self._state_lock = threading.Lock()
        self._pending = {}
        self._recent = deque(maxlen=128)
        self._local = threading.local()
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
        started = time.monotonic()
        ident = threading.get_ident()
        state = dict(command=command, thread=threading.current_thread().name,
                     started_monotonic=started, phase='lock_wait')
        with self._state_lock:
            self._pending[ident] = state
        acquired = False
        timing = dict(command=command, started_at_unix=time.time(), events_skipped=0)
        try:
            acquired = self.lock.acquire(timeout=self.timeout)
            timing['lock_wait_ms'] = (time.monotonic() - started) * 1000
            if not acquired:
                raise TimeoutError('QMP lock wait exceeded timeout')
            with self._state_lock:
                state['phase'] = 'write'
            self.sequence += 1
            timing['command_id'] = self.sequence
            request = {'execute': command, 'id': self.sequence}
            if arguments is not None:
                request['arguments'] = arguments
            self.sock.settimeout(self.timeout)
            self.stream.write((json.dumps(request) + '\n').encode())
            self.stream.flush()
            with self._state_lock:
                state['phase'] = 'reply_wait'
            rpc_started = time.monotonic()
            deadline = rpc_started + self.timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('QMP reply deadline exceeded')
                self.sock.settimeout(remaining)
                reply = self._read()
                if reply.get('id') != self.sequence:
                    timing['events_skipped'] += 1
                    continue
                if 'error' in reply:
                    error = reply['error']
                    raise RuntimeError(f'QMP {command}: {error.get("class", "command error")}: '
                                       f'{safe_message(error.get("desc", ""))}')
                timing['status'] = 'completed'
                return reply['return']
        except BaseException as exc:
            timing.update(status='error', error=exception_details(exc), phase=state['phase'])
            raise
        finally:
            if acquired:
                timing['rpc_ms'] = (time.monotonic() - started) * 1000 - timing['lock_wait_ms']
                self.lock.release()
            timing['total_ms'] = (time.monotonic() - started) * 1000
            self._local.last_timing = timing
            with self._state_lock:
                self._pending.pop(ident, None)
                self._recent.append(timing)
            if timing.get('status') == 'error' or timing['total_ms'] >= 100:
                emit(self.diagnostics, 'qmp_call', **timing)

    @property
    def last_call_timing(self):
        return getattr(self._local, 'last_timing', None)

    def diagnostic_snapshot(self):
        # Never acquire the transport lock or issue an extra VM command while
        # investigating a stall on that same connection.
        now = time.monotonic()
        with self._state_lock:
            pending = [{k: v for k, v in item.items() if k != 'started_monotonic'} |
                       {'elapsed_ms': (now - item['started_monotonic']) * 1000}
                       for item in self._pending.values()]
            return dict(pending=pending, recent=list(self._recent))

    def close(self):
        try:
            if self.stream is not None:
                self.stream.close()
                self.stream = None
        finally:
            if self.sock is not None:
                self.sock.close()
                self.sock = None
