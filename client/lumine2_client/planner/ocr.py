"""Latest-frame OCR mailbox; independent of both actor and planner requests."""
from collections import deque
from copy import deepcopy
import http.client
import json
import math
import socket
import threading
import time

import requests


def validate_result(body, frame):
    if not isinstance(body, dict) or body.get('schema_version') != 1 or body.get('frame_id') != frame['frame_id']:
        raise ValueError('OCR response identity mismatch')
    width, height = body.get('width'), body.get('height')
    if type(width) is not int or type(height) is not int or min(width, height) < 16 or width * height > 5_000_000:
        raise ValueError('Invalid OCR dimensions')
    lines = body.get('lines')
    if not isinstance(lines, list) or len(lines) > 80:
        raise ValueError('Invalid OCR lines')
    result = []
    total = 0
    for line in lines:
        if not isinstance(line, dict) or set(line) != {'text', 'score', 'box'}:
            raise ValueError('Invalid OCR line')
        text, score, box = line['text'], line['score'], line['box']
        if not isinstance(text, str) or not text.strip() or len(text) > 160:
            raise ValueError('Invalid OCR text')
        if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError('Invalid OCR confidence')
        if (not isinstance(box, list) or len(box) != 4 or
                any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in box) or
                box[0] > box[2] or box[1] > box[3]):
            raise ValueError('Invalid OCR box')
        total += len(text.encode('utf-8'))
        if total > 8000:
            raise ValueError('OCR text exceeds budget')
        result.append({'text': text, 'score': score, 'box': list(box)})
    return {**{k: frame[k] for k in ('actor_session_id', 'observation_index', 'captured_at', 'captured_monotonic')},
            'frame_id': 'ocr:' + frame['frame_id'], 'source_frame_id': frame['frame_id'],
            'source': 'ocr', 'width': width, 'height': height, 'lines': result}


class OCRWorker:
    def __init__(self, config, *, on_result=None):
        self.config = config
        self.on_result = on_result
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.closed = threading.Event()
        self.pending = None
        self.history = deque(maxlen=config.ocr_history_limit)
        self.last_error = None
        self.request_active = False
        self.paused = False
        self.completed = self.failed = self.overwritten = 0
        self.thread = None
        self.session = requests.Session()
        self.session.trust_env = False  # Private SSH endpoint must bypass HTTP proxies.

    def _infer(self, frame):
        payload={'frame_id':frame['frame_id'],'image_base64':frame['data_url'].split(',',1)[1]}
        if self.config.ocr_socket:
            connection=http.client.HTTPConnection('localhost',timeout=self.config.ocr_timeout_seconds)
            sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            sock.settimeout(self.config.ocr_timeout_seconds)
            try:
                sock.connect(self.config.ocr_socket);connection.sock=sock
                connection.request('POST','/v1/ocr',json.dumps(payload).encode(),{'Content-Type':'application/json'})
                response=connection.getresponse()
                if response.status!=200:raise ValueError('OCR returned HTTP '+str(response.status))
                raw=response.read(65537)
                if len(raw)>65536:raise ValueError('OCR response too large')
                return json.loads(raw)
            finally:
                connection.close();sock.close()
        with self.session.post(self.config.ocr_url,json=payload,
                timeout=(min(2,self.config.ocr_timeout_seconds),self.config.ocr_timeout_seconds),
                stream=True,allow_redirects=False) as response:
            response.raise_for_status();raw=bytearray()
            for part in response.iter_content(8192):
                raw.extend(part)
                if len(raw)>65536:raise ValueError('OCR response too large')
            return json.loads(raw)

    def start(self):
        self.thread = threading.Thread(target=self._loop, name='game-ocr', daemon=True)
        self.thread.start()
        return self

    def offer(self, frame):
        with self.lock:
            if self.paused or self.closed.is_set():return
            if self.pending is not None:
                self.overwritten += 1
            self.pending = dict(frame)
        self.wake.set()

    def set_paused(self, paused):
        with self.lock:
            self.paused = paused
            if paused:self.pending = None
        self.wake.set()

    def snapshot(self):
        now = time.monotonic()
        with self.lock:
            observations = [deepcopy(v) for v in self.history
                            if now - v['captured_monotonic'] <= self.config.ocr_max_age_seconds]
            for item in observations:
                item.pop('captured_monotonic', None)
            return {'status': 'ready' if observations else 'stale' if self.completed else 'unavailable' if self.failed else 'pending',
                    'observations': observations, 'completed': self.completed, 'failed': self.failed,
                    'overwritten': self.overwritten, 'request_active': self.request_active,
                    'last_error_type': self.last_error}

    def _loop(self):
        try:
            while not self.closed.is_set():
                self.wake.wait(.1)
                self.wake.clear()
                with self.lock:
                    frame, self.pending = self.pending, None
                    if self.paused:frame=None
                if frame is None or time.monotonic() - frame['captured_monotonic'] > self.config.ocr_max_age_seconds:
                    continue
                try:
                    with self.lock:
                        self.request_active = True
                    result = validate_result(self._infer(frame),frame)
                    if self.closed.is_set():
                        break
                    with self.lock:
                        if self.history and self.history[-1]['lines'] == result['lines']:
                            result['repeat_count'] = self.history[-1].get('repeat_count', 1) + 1
                            self.history[-1] = result
                        else:
                            result['repeat_count'] = 1
                            self.history.append(result)
                        self.completed += 1
                        self.last_error = None
                    if self.on_result:
                        self.on_result(result)
                except Exception as exc:
                    with self.lock:
                        self.failed += 1
                        self.last_error = type(exc).__name__
                finally:
                    with self.lock:
                        self.request_active = False
        finally:
            self.session.close()

    def close(self):
        self.closed.set()
        self.wake.set()
        if self.thread is not None:
            self.thread.join(timeout=.2)
        else:
            self.session.close()
