"""Read-only model/DNS and virtual-display probe; no reset, inference or input."""
import base64
import json
from pathlib import Path, PurePosixPath
import socket
import tempfile
import time
from urllib.parse import urlsplit
import uuid

import cv2
import numpy as np

from lumine2_client.env.qmp import QMP
from lumine2_client.model.client import make_model_client
from lumine2_client.model.inference import process_frame


def probe(args):
    result = {'capture_source': 'qmp-virtual-display', 'gpu_capture': False}
    with make_model_client() as model:
        host = urlsplit(model.api_url).hostname
        result['dns'] = sorted({entry[4][0] for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
        with tempfile.TemporaryDirectory() as work:
            config = model.check_server_config(log_path=Path(work) / 'probe')
        # A GET to the POST route checks routing without altering server state.
        response = model._request('get', model.api_url, timeout=model.timeout)
        if response.status_code != 405:
            raise RuntimeError(f'Expected POST-only chat route (GET 405), got {response.status_code}')
        result.update(model_mode=model.mode, api_path=urlsplit(model.api_url).path,
                      chat_get_status=response.status_code, action_window_frames=config['action_window_frames'])
    guest = PurePosixPath(args.guest_frame_dir)
    if not guest.is_absolute() or '..' in guest.parts:
        raise ValueError('Invalid guest frame directory')
    name = f'probe-{uuid.uuid4().hex}.png'
    local = Path(args.frame_dir) / name
    qmp = QMP(args.qmp_socket)
    try:
        result['kvm'] = qmp.call('query-kvm')
        result['vm'] = qmp.call('query-status')
        started = time.monotonic()
        qmp.call('screendump', {'filename': str(guest / name), 'format': 'png'})
        frame = cv2.imread(str(local), cv2.IMREAD_COLOR)
        if frame is None or frame.shape != (1080, 1920, 3):
            raise RuntimeError('Expected 1920x1080 virtual display; set guest resolution first')
        result['capture_ms'] = round((time.monotonic() - started) * 1000, 2)
        encoded = process_frame(frame)
        decoded = cv2.imdecode(np.frombuffer(base64.b64decode(encoded), np.uint8), cv2.IMREAD_COLOR)
        result.update(frame_shape=list(frame.shape), model_image_shape=list(decoded.shape), color_order='BGR')
    finally:
        qmp.close()
        local.unlink(missing_ok=True)
    print(json.dumps(result, indent=2))
    return result


def release_inputs(args):
    import fcntl
    from lumine2_client.env.qmp_env import QMPInput, QMPRelativePointer
    with (Path(args.qmp_socket).parent / 'lumine-input.lock').open('a') as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        qmp = QMP(args.qmp_socket)
        pointer = QMPRelativePointer(qmp, Path(args.qmp_socket).parent / 'lumine-pointer-owner.json')
        try:
            pointer.acquire()
            QMPInput(qmp, Path(args.qmp_socket).parent / 'lumine-held-inputs.json').release_all()
        finally:
            try:
                pointer.restore()
            finally:
                qmp.close()
    print('Released recorded QMP keys/buttons and restored owned pointer mode; VM lifecycle unchanged.')
