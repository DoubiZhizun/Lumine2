"""Virtual-display capture and QMP input using the existing action scheduler.

Only one trusted automatic input owner is supported. --target-ready is a manual
foreground check, not automatic guest focus detection or GPU capture.
"""
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import string
import threading
import time
import uuid

import cv2
import numpy as np

from lumine2_client.env.game_env import GeneralGameEnv
from lumine2_client.env.qmp import QMP
from lumine2_client.runtime_log import emit, exception_details

KEYS = {k: k for k in string.ascii_lowercase + string.digits}
KEYS.update({f'f{i}': f'f{i}' for i in range(1, 13)})
KEYS.update(dict(zip(";=,-./`[\\]'", ['semicolon', 'equal', 'comma', 'minus',
    'dot', 'slash', 'grave_accent', 'bracket_left', 'backslash', 'bracket_right', 'apostrophe'])))
KEYS.update({'esc': 'esc', 'escape': 'esc', 'enter': 'ret', 'space': 'spc',
    'ctrl': 'ctrl', 'shift': 'shift', 'alt': 'alt', 'altright': 'alt_r',
    'ctrlright': 'ctrl_r', 'shiftright': 'shift_r', 'capslock': 'caps_lock',
    'printscreen': 'print', 'pageup': 'pgup', 'pagedown': 'pgdn',
    **{k: k for k in ['tab', 'backspace', 'insert', 'delete', 'home', 'end',
                      'left', 'right', 'up', 'down']}})
BUTTONS = {'LMB': 'left', 'MMB': 'middle', 'RMB': 'right'}


class QMPRelativePointer:
    """Keep relative motion and buttons on one device, restoring manual mode.

    With an absolute tablet first, QEMU routes REL to PS/2 but BTN to the
    tablet. Its old absolute coordinates then undo the relative movement.
    The private record also permits recovery after the input owner is killed.
    """
    def __init__(self, qmp, state_path):
        self.qmp, self.path = qmp, Path(state_path)
        self.original = self.selected = None

    @staticmethod
    def identity(mouse):
        return {key: mouse[key] for key in ('index', 'name', 'absolute')}

    def acquire(self):
        mice = self.qmp.call('query-mice')
        current = next((m for m in mice if m['current']), None)
        relative = [m for m in mice if not m['absolute']]
        if current is None or not relative:
            raise RuntimeError('QMP relative input requires a relative mouse device')
        original = self.identity(current)
        if self.path.exists():
            original = json.loads(self.path.read_text())
            if not any(self.identity(m) == original for m in mice):
                raise RuntimeError('Recorded QMP pointer changed; inspect the private pointer record')
        self.original = original
        self.selected = self.identity(current if not current['absolute'] else relative[0])
        temporary = self.path.with_name(self.path.name + '.tmp')
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(original, stream)
        os.replace(temporary, self.path)
        if self.identity(current) != self.selected:
            self.qmp.call('human-monitor-command', {
                'command-line': f"mouse_set {self.selected['index']}"})
        selected = next((m for m in self.qmp.call('query-mice') if m['current']), None)
        if selected is None or self.identity(selected) != self.selected:
            raise RuntimeError('QEMU did not select the relative input device; refusing input')

    def restore(self):
        if self.original is None:
            return
        mice = self.qmp.call('query-mice')
        current = next((m for m in mice if m['current']), None)
        # Preserve a deliberate external change instead of overwriting it.
        if current is not None and self.identity(current) == self.selected:
            if not any(self.identity(m) == self.original for m in mice):
                raise RuntimeError('Original QMP pointer disappeared; private recovery record retained')
            if self.selected != self.original:
                self.qmp.call('human-monitor-command', {
                    'command-line': f"mouse_set {self.original['index']}"})
                restored = next((m for m in self.qmp.call('query-mice') if m['current']), None)
                if restored is None or self.identity(restored) != self.original:
                    raise RuntimeError('QEMU pointer restore failed; private recovery record retained')
        self.path.unlink(missing_ok=True)
        self.original = None


class QMPInput:
    def __init__(self, qmp, state_path=None):
        self.qmp = qmp
        self.state_path = Path(state_path) if state_path is not None else None
        self.held = set()
        if self.state_path is not None and self.state_path.exists():
            entries = json.loads(self.state_path.read_text())
            allowed = {'key:' + key for key in KEYS} | {'button:' + button for button in BUTTONS.values()}
            if not isinstance(entries, list) or any(not isinstance(item, str) or item not in allowed for item in entries):
                raise RuntimeError('Invalid private held-input ledger; inspect before taking control')
            self.held = set(entries)

    def _save(self):
        if self.state_path is None:
            return
        temporary = self.state_path.with_name(self.state_path.name + '.tmp')
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(sorted(self.held), stream)
        os.replace(temporary, self.state_path)

    def _hold(self, name, pressed, event):
        # Record before key-down: an interrupted/ambiguous RPC must still be
        # released on reconnect. Clear only after an acknowledged key-up.
        if pressed:
            self.held.add(name)
            self._save()
        result = self.send([event])
        if not pressed:
            self.held.discard(name)
            self._save()
        return result

    def send(self, events):
        self.qmp.call('input-send-event', {'events': events})
        return True

    def set_key(self, key, pressed):
        return self._hold('key:' + key, pressed, {'type': 'key', 'data': {'down': pressed,
            'key': {'type': 'qcode', 'data': KEYS[key]}}})

    def set_mouse_button(self, button, pressed):
        return self._hold('button:' + button, pressed, {'type': 'btn', 'data': {'down': pressed, 'button': button}})

    def move_mouse(self, dx, dy):
        return self.send([{'type': 'rel', 'data': {'axis': axis, 'value': int(value)}}
                          for axis, value in [('x', dx), ('y', dy)] if value])

    def scroll(self, clicks):
        # Fork wheel values are clicks, not raw Windows WHEEL_DELTA units.
        button = 'wheel-up' if clicks > 0 else 'wheel-down'
        for _ in range(abs(clicks)):
            self.send([{'type': 'btn', 'data': {'down': down, 'button': button}}
                       for down in (True, False)])
        return True

    def release_all(self):
        # Only release keys the client may have pressed. Unconditional key-up
        # on every supported key can trigger guest hotkeys (e.g. PrintScreen).
        for entry in sorted(self.held):
            kind, name = entry.split(':', 1)
            if kind == 'key':
                self.set_key(name, False)
            else:
                self.set_mouse_button(name, False)



class QMPGameEnv(GeneralGameEnv):
    def __init__(self, *, qmp_socket, frame_dir, guest_frame_dir='/frames',
                 target_ready=False, diagnostics=None, **kwargs):
        self.diagnostics = diagnostics
        self._capture_sequence = 0
        self._capture_state = None
        if not target_ready:
            raise ValueError('Inspect the virtual console and confirm --target-ready before input')
        self._frame_dir = Path(frame_dir)
        self._frame_dir.mkdir(parents=True, exist_ok=True)
        guest = PurePosixPath(guest_frame_dir)
        if not guest.is_absolute() or '..' in guest.parts:
            raise ValueError('guest_frame_dir must be an absolute shared frame directory')
        self._frame_name = f'lumine-{uuid.uuid4().hex}.ppm'
        self._local_frame = self._frame_dir / self._frame_name
        self._guest_frame = str(guest / self._frame_name)
        self._capture_duration_ms = None
        self._next_slice_deadline = None
        self._slice_clock_thread = None
        self._action_clock_rebases = 0
        self._closed_qmp = False
        # Advisory process lock survives neither exit nor container deletion.
        self._owner = (Path(qmp_socket).parent / 'lumine-input.lock').open('a')
        try:
            fcntl.flock(self._owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self._owner.close()
            raise RuntimeError('Another client owns QMP input; stop it before taking control')
        self.qmp = None
        self._pointer = None
        try:
            self.qmp = QMP(qmp_socket, diagnostics=diagnostics)
            self.inputs = QMPInput(self.qmp, Path(qmp_socket).parent / 'lumine-held-inputs.json')
            if not self.qmp.call('query-status')['running']:
                raise RuntimeError('Windows VM is not running')
            self._pointer = QMPRelativePointer(self.qmp, Path(qmp_socket).parent / 'lumine-pointer-owner.json')
            self._pointer.acquire()
            self.inputs.release_all()
            super().__init__(**kwargs)
        except BaseException:
            try:
                if self._pointer is not None:
                    self._pointer.restore()
            except BaseException as cleanup_error:
                emit(diagnostics, 'cleanup_failed', phase='pointer_init', error=exception_details(cleanup_error))
            finally:
                if self.qmp is not None:
                    try:
                        self.qmp.close()
                    except BaseException as cleanup_error:
                        emit(diagnostics, 'cleanup_failed', phase='qmp_init', error=exception_details(cleanup_error))
                self._owner.close()
            raise

    def _init_capture(self):
        self._capture_frame()

    def _capture_frame(self):
        # Capture at the observation boundary instead of reading a periodic
        # 5-Hz cache, which otherwise adds 0..200 ms of independent frame age.
        self._check_stop()
        started, started_at = time.monotonic(), time.time()
        self._capture_sequence = getattr(self, '_capture_sequence', 0) + 1
        capture = dict(capture_id=self._capture_sequence, started_at_unix=started_at,
                       phase='screendump', status='pending')
        self._capture_state = capture
        diagnostics = getattr(self, 'diagnostics', None)
        emit(diagnostics, 'capture_started', **capture)
        try:
            self.qmp.call('screendump', {'filename': self._guest_frame, 'format': 'ppm'})
            capture.update(qmp_ms=(time.monotonic() - started) * 1000,
                           qmp_timing=self.qmp.last_call_timing if diagnostics is not None else None,
                           phase='read_decode')
            reading = time.monotonic()
            emit(diagnostics, 'capture_phase', capture_id=capture['capture_id'], phase='read_decode',
                 qmp_ms=capture['qmp_ms'], qmp_timing=capture['qmp_timing'])
            raw_frame = self._local_frame.read_bytes()
            frame = cv2.imdecode(np.frombuffer(raw_frame, dtype=np.uint8), cv2.IMREAD_COLOR)
            capture.update(read_decode_ms=(time.monotonic() - reading) * 1000,
                           shape=list(frame.shape) if frame is not None else None)
            if frame is None or frame.shape != (1080, 1920, 3):
                raise RuntimeError('QMP virtual display must be 1920x1080 BGR; inspect Windows display settings')
            if time.monotonic() - started > self.max_frame_age_seconds:
                raise RuntimeError('QMP screenshot exceeded freshness limit')
            self._check_stop()
            # Use request start as a conservative timestamp: QMP/file/copy
            # latency must remain visible rather than resetting frame age.
            capture['phase'] = 'store_frame'
            storing = time.monotonic()
            self._store_frame(frame, captured_monotonic=started, captured_at_unix=started_at)
            self._native_frame = raw_frame
            capture['store_ms'] = (time.monotonic() - storing) * 1000
            self._capture_duration_ms = (time.monotonic() - started) * 1000
            capture.update(status='completed', phase='completed', frame_id=self.frame_num)
        except BaseException as exc:
            capture.update(status='cancelled' if isinstance(exc, KeyboardInterrupt) else 'error',
                           error=exception_details(exc))
            if isinstance(exc, Exception):
                self._capture_failed(exc)
            raise
        finally:
            capture['total_ms'] = (time.monotonic() - started) * 1000
            if capture['status'] == 'error' and diagnostics is not None:
                capture['qmp_snapshot'] = self.qmp.diagnostic_snapshot()
            emit(diagnostics, 'capture_finished', **capture)

    def diagnostic_snapshot(self):
        captured = self.frame_captured_monotonic
        return dict(capture=dict(self._capture_state) if getattr(self, '_capture_state', None) else None,
                    frame_id=self.frame_num,
                    frame_age_ms=(time.monotonic() - captured) * 1000 if captured is not None else None,
                    freshness_limit_ms=self.max_frame_age_seconds * 1000,
                    qmp=self.qmp.diagnostic_snapshot())

    def _get_obs(self):
        self._capture_frame()
        return super()._get_obs()

    def observe(self):
        # Refresh before the inherited stale-frame guard, including after a
        # long model response. Failed captures can never reuse the old cache.
        self._capture_frame()
        frame, metadata = super().observe()
        metadata['observation_capture_duration_ms'] = self._capture_duration_ms
        metadata['capture_id'] = self._capture_sequence
        metadata['capture_timing'] = dict(self._capture_state)
        return frame, metadata

    def native_screenshot(self):
        """Immutable bytes from the same capture; no reread or JPEG compression."""
        return getattr(self, '_native_frame', None)

    def step(self, action, *, keep_inputs=None):
        # One monotonic 30-Hz clock covers all six slices, including checks,
        # input RPCs and waits. Each batch starts a new 200-ms window so a
        # late reply cannot shorten its first slice to recover the old phase.
        # Native Windows retains its existing timer.
        now = time.monotonic()
        self._action_clock_rebases = 0
        self._next_slice_deadline = now + self.action_duration
        self._slice_clock_thread = threading.get_ident()
        try:
            return super().step(action, keep_inputs=keep_inputs)
        finally:
            self._slice_clock_thread = None

    def _execute_one_step(self, action):
        now = time.monotonic()
        if self._next_slice_deadline <= now:
            self._next_slice_deadline = now + self.action_duration
            self._action_clock_rebases += 1
        try:
            return super()._execute_one_step(action)
        finally:
            self._next_slice_deadline += self.action_duration

    def _wait(self, seconds):
        if self._slice_clock_thread == threading.get_ident():
            now = time.monotonic()
            if self._next_slice_deadline <= now:
                # An expensive input/check overran a slot. Give this action
                # a full new interval rather than bursting through old ones.
                self._next_slice_deadline = now + self.action_duration
                self._action_clock_rebases += 1
            seconds = self._next_slice_deadline - now
        return super()._wait(seconds)

    def reset(self, seed=None, options=None):
        self._check_stop()
        self._execute_no_op_action()
        return self._get_obs()

    def refocus_game_window(self):
        self._check_stop()
        return False  # Operator confirmed foreground; QMP cannot inspect guest HWNDs.

    def _assert_game_focus(self):
        self._check_stop()
        # One status round trip per action slice is sufficient; focus checks
        # also run before each press/move and must not multiply QMP latency.
        now = time.monotonic()
        if now - getattr(self, '_status_checked_at', float('-inf')) >= self.action_duration:
            if not self.qmp.call('query-status')['running']:
                raise RuntimeError('VM paused or stopped; refusing input')
            self._status_checked_at = now
        if self.capture_error:
            raise RuntimeError('Capture failed; refusing input') from self.capture_error
        if self.frame_captured_monotonic is None or time.monotonic() - self.frame_captured_monotonic > self.max_frame_age_seconds:
            if getattr(self, 'diagnostics', None) is not None:
                emit(self.diagnostics, 'stale_frame_guard', **self.diagnostic_snapshot())
            raise RuntimeError('No fresh virtual-display frame; refusing input')
        return False

    def close(self):
        if self._closed_qmp:
            return
        failures = []
        phases = [('environment_release', super().close),
                  ('held_input_release', self.inputs.release_all),
                  ('pointer_restore', self._pointer.restore if self._pointer is not None else lambda: None),
                  ('qmp_close', self.qmp.close),
                  ('temporary_frame', lambda: self._local_frame.unlink(missing_ok=True)),
                  ('input_owner_lock', self._owner.close)]
        for phase, function in phases:
            emit(self.diagnostics, 'cleanup_started', phase=phase)
            try:
                function()
            except BaseException as exc:
                failures.append(exc)
                emit(self.diagnostics, 'cleanup_failed', phase=phase, error=exception_details(exc))
            else:
                emit(self.diagnostics, 'cleanup_finished', phase=phase)
        self._closed_qmp = True
        if failures:
            raise failures[0]
