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

from lumine2_client.env.game_env import GeneralGameEnv
from lumine2_client.env.qmp import QMP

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
                 target_ready=False, **kwargs):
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
        self._capture_thread = None
        self._capture_stop = threading.Event()
        self._closed_qmp = False
        # Advisory process lock survives neither exit nor container deletion.
        self._owner = (Path(qmp_socket).parent / 'lumine-input.lock').open('a')
        try:
            fcntl.flock(self._owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self._owner.close()
            raise RuntimeError('Another client owns QMP input; stop it before taking control')
        self.qmp = None
        try:
            self.qmp = QMP(qmp_socket)
            self.inputs = QMPInput(self.qmp, Path(qmp_socket).parent / 'lumine-held-inputs.json')
            if not self.qmp.call('query-status')['running']:
                raise RuntimeError('Windows VM is not running')
            self.inputs.release_all()
            super().__init__(**kwargs)
        except BaseException:
            if self.qmp is not None:
                self.qmp.close()
            self._owner.close()
            raise

    def _init_capture(self):
        def capture():
            try:
                while not self._capture_stop.is_set():
                    started = time.monotonic()
                    self.qmp.call('screendump', {'filename': self._guest_frame, 'format': 'ppm'})
                    frame = cv2.imread(str(self._local_frame), cv2.IMREAD_COLOR)
                    if frame is None or frame.shape != (1080, 1920, 3):
                        raise RuntimeError('QMP virtual display must be 1920x1080 BGR; inspect Windows display settings')
                    if time.monotonic() - started > self.max_frame_age_seconds:
                        raise RuntimeError('QMP screenshot exceeded freshness limit')
                    self._store_frame(frame)
                    self._capture_stop.wait(max(0, 1 / self.obs_fps - (time.monotonic() - started)))
            except Exception as exc:
                self._capture_failed(exc)
        self._capture_thread = threading.Thread(target=capture, name='qmp-capture', daemon=True)
        self._capture_thread.start()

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
            raise RuntimeError('No fresh virtual-display frame; refusing input')
        return False

    def close(self):
        if self._closed_qmp:
            return
        try:
            super().close()
        finally:
            self._capture_stop.set()
            if self._capture_thread:
                self._capture_thread.join(timeout=4)
            try:
                self.inputs.release_all()
            finally:
                self.qmp.close()
                self._local_frame.unlink(missing_ok=True)
                self._owner.close()
                self._closed_qmp = True
