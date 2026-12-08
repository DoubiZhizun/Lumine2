"""Optional isolated OCR endpoint. Run separately on loopback; no torch imports."""
import argparse
import base64
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
import os
import threading
import time

MAX_BODY = 8 * 1024 * 1024
REC_WIDTHS = (320, 640, 1024, 1536, 2048, 3072, 4096)


class OCRDeferred(Exception):
    """Actor is busy or its health cannot be established; skip this OCR frame."""


class ActorIdleGate:
    """Best-effort admission between small GPU launches; never locks the actor.

    Health and the following CUDA launch are not atomic. This reduces measured
    contention, but cannot promise preemption or hardware isolation.
    """
    def __init__(self, wait_budget=.6, port=8000):
        self.port=port
        self.enabled=False
        self.wait_budget=wait_budget
        self.waited_seconds=0
        self.deferred_frames=0
        self.deadline=0
        self.connection=None

    def begin(self):
        self.deadline=time.monotonic()+self.wait_budget

    def idle(self):
        if self.connection is None:
            self.connection=http.client.HTTPConnection('127.0.0.1',self.port,timeout=.1)
        self.connection.request('GET','/health')
        response=self.connection.getresponse()
        body=json.loads(response.read())
        if response.status!=200 or body.get('status')!='ok' or type(body.get('busy')) is not bool:
            raise ValueError('Actor health unavailable')
        return not body['busy']

    def wait_idle(self):
        if not self.enabled:return
        started=time.monotonic()
        try:
            while True:
                if self.idle():return
                remaining=self.deadline-time.monotonic()
                if remaining<=0:raise OCRDeferred('actor_busy')
                time.sleep(min(.01,remaining))
        except Exception as exc:
            if self.connection is not None:self.connection.close()
            self.connection=None
            self.deferred_frames+=1
            raise OCRDeferred('actor_busy_or_unavailable') from exc
        finally:self.waited_seconds+=time.monotonic()-started


class GuardedDetector:
    def __init__(self, delegate, gate):
        self.delegate=delegate
        self.gate=gate

    def __getattr__(self, key):
        return getattr(self.delegate, key)

    def __call__(self, pixels):
        self.gate.wait_idle()
        return self.delegate(pixels)


class CPUFallback:
    """Use the already isolated CPU service when GPU work yields to the actor."""
    def __init__(self, primary, port):
        self.primary=primary
        self.port=port
        self.frames=0
        self.failures=0

    def health(self):
        return {**self.primary.health(), 'cpu_fallback_port': self.port,
                'cpu_fallback_frames': self.frames, 'cpu_fallback_failures': self.failures}

    def read(self, raw, frame):
        try:return self.primary.read(raw,frame)
        except OCRDeferred:pass
        connection=http.client.HTTPConnection('127.0.0.1',self.port,timeout=.8)
        try:
            body=json.dumps({'frame_id':frame,'image_base64':base64.b64encode(raw).decode()})
            connection.request('POST','/v1/ocr',body,{'Content-Type':'application/json'})
            response=connection.getresponse();data=response.read(128*1024+1)
            if response.status!=200 or len(data)>128*1024:raise ValueError('CPU fallback failed')
            result=json.loads(data)
            if result.get('frame_id')!=frame or result.get('schema_version')!=1:
                raise ValueError('CPU fallback frame mismatch')
            self.frames+=1
            return result
        except Exception as exc:
            self.failures+=1
            raise OCRDeferred('CPU fallback unavailable') from exc
        finally:connection.close()


class BucketedRecognizer:
    """Keep normalized text pixels intact; pad the right background to a bucket.

    A bounded shape set can be warmed before health is published. This avoids
    compiling a new CUDA convolution plan for every detected text-line width.
    """
    def __init__(self, delegate, gate=None):
        self.delegate = delegate
        self.gate = gate

    def __getattr__(self, key):
        return getattr(self.delegate, key)

    def infer_argmax(self, pixels):
        import numpy as np
        width = pixels.shape[-1]
        bucket = next((v for v in REC_WIDTHS if v >= width), None)
        if bucket is None:
            raise ValueError('OCR text line exceeds bounded recognition width')
        if bucket != width:
            pixels = np.pad(pixels, ((0, 0), (0, 0), (0, 0), (0, bucket-width)))
        if self.gate is not None:self.gate.wait_idle()
        return self.delegate.infer_argmax(pixels)


class OCR:
    def __init__(self, *, model_dir=None, threads=4, device='cpu', model_size='small', actor_port=8000):
        from rapidocr import RapidOCR, ModelType
        self.device = device
        self.model_size = model_size
        self.providers = []
        self.gate = None
        params = {'EngineConfig.onnxruntime.intra_op_num_threads': threads,
                  'EngineConfig.onnxruntime.inter_op_num_threads': 1,
                  'EngineConfig.onnxruntime.use_cuda': device == 'cuda',
                  'Det.model_type': ModelType(model_size), 'Rec.model_type': ModelType(model_size),
                  'Global.use_cls': False, 'Global.log_level': 'warning'}
        if device == 'cuda':
            import onnxruntime as ort
            ort.preload_dlls()
            if 'CUDAExecutionProvider' not in ort.get_available_providers():
                raise RuntimeError('CUDA provider unavailable; CPU fallback must be explicit')
            # Bound each session arena, avoid exhaustive cuDNN tuning/workspace,
            # and launch recognition crops individually to limit GPU bursts.
            # These are contention controls, not a hardware isolation guarantee.
            params.update({
                'EngineConfig.onnxruntime.cuda_ep_cfg.arena_extend_strategy': 'kSameAsRequested',
                'EngineConfig.onnxruntime.cuda_ep_cfg.gpu_mem_limit': 1024 * 1024 * 1024,
                'EngineConfig.onnxruntime.cuda_ep_cfg.cudnn_conv_algo_search': 'HEURISTIC',
                'EngineConfig.onnxruntime.cuda_ep_cfg.cudnn_conv_use_max_workspace': '0',
                'Det.limit_type': 'max', 'Det.limit_side_len': 1280,
                'Rec.rec_batch_num': 1,
            })
        if model_dir:
            params['Global.model_root_dir'] = model_dir
        self.engine = RapidOCR(params=params)
        if device == 'cuda':
            self.gate = ActorIdleGate(port=actor_port)
            det = self.engine._load_det_model()
            det.session = GuardedDetector(det.session, self.gate)
            stage = self.engine._load_rec_model()
            stage.session = BucketedRecognizer(stage.session, self.gate)

    def warm_recognition(self):
        if self.device == 'cuda':
            import numpy as np
            for width in REC_WIDTHS:
                self.engine.text_rec.session.infer_argmax(np.zeros((1, 3, 48, width), dtype=np.float32))

    def health(self):
        return {'engine': 'rapidocr-' + self.device, 'model_size': self.model_size,
                'providers': self.providers,
                'recognition_widths': list(REC_WIDTHS) if self.device == 'cuda' else None,
                'actor_idle_guard': self.gate.enabled if self.gate else False,
                'deferred_frames': self.gate.deferred_frames if self.gate else 0}

    def read(self, image_bytes, frame_id):
        from PIL import Image
        import numpy as np
        started = time.perf_counter()
        if self.gate is not None:self.gate.begin()
        with Image.open(io.BytesIO(image_bytes)) as image:
            width, height = image.size
            if width * height > 5_000_000 or min(width, height) < 16:
                raise ValueError('Unsupported image dimensions')
            pixels = np.asarray(image.convert('RGB'))[:, :, ::-1].copy()
        result = self.engine(pixels)
        if self.device == 'cuda' and not self.providers:
            for stage in (self.engine.text_det, self.engine.text_rec):
                session = stage.session.session
                providers = session.get_providers()
                if not providers or providers[0] != 'CUDAExecutionProvider':
                    raise RuntimeError('OCR session silently fell back to CPU')
                session.disable_fallback()
                self.providers.append(providers)
        lines = []
        total = 0
        if result.txts is not None:
            for text, score, box in zip(result.txts, result.scores, result.boxes):
                score = float(score)
                if not math.isfinite(score) or score < .5:
                    continue
                text = str(text).strip()[:160]
                size = len(text.encode('utf-8'))
                if not text or total + size > 8000 or len(lines) >= 80:
                    continue
                xs = [float(p[0]) / width for p in box]
                ys = [float(p[1]) / height for p in box]
                bounds = [min(xs), min(ys), max(xs), max(ys)]
                lines.append({'text': text, 'score': round(score, 3),
                              'box': [round(max(0, min(1, v)), 4) for v in bounds]})
                total += size
        return {'schema_version': 1, 'frame_id': frame_id, 'engine': 'rapidocr-' + self.device,
                'width': width, 'height': height, 'lines': lines,
                'elapsed_ms': round((time.perf_counter() - started) * 1000, 3)}


class HTTP(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 4

    def __init__(self, address, engine, min_interval=0):
        super().__init__(address, Handler)
        self.engine = engine
        self.slot = threading.Lock()
        self.min_interval = min_interval
        self.last_started = -math.inf


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass  # Screenshots, OCR text and request bodies never enter access logs.

    def reply(self, status, body):
        raw = json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.path != '/health':
            return self.reply(404, {'error': 'not_found'})
        detail = self.server.engine.health() if hasattr(self.server.engine, 'health') else {}
        self.reply(200, {'status': 'ok', 'schema_version': 1,
                         'pid': os.getpid(),
                         'busy': self.server.slot.locked(),
                         'min_interval_seconds': self.server.min_interval, **detail})

    def do_POST(self):
        if self.path != '/v1/ocr':
            self.close_connection = True
            return self.reply(404, {'error': 'not_found'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_BODY or self.headers.get('Transfer-Encoding'):
                raise ValueError('Invalid request length')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict) or set(body) != {'frame_id', 'image_base64'}:
                raise ValueError('Invalid fields')
            frame = body['frame_id']
            if not isinstance(frame, str) or not 0 < len(frame) <= 160:
                raise ValueError('Invalid frame id')
            if not isinstance(body['image_base64'], str):
                raise ValueError('Invalid image')
            raw = base64.b64decode(body['image_base64'], validate=True)
        except (ValueError, TypeError):
            self.close_connection = True
            return self.reply(400, {'error': 'invalid_request'})
        if not self.server.slot.acquire(blocking=False):
            return self.reply(429, {'error': 'ocr_busy'})
        try:
            now = time.monotonic()
            remaining = self.server.min_interval - (now - self.server.last_started)
            if remaining > .05:
                status,result=429,{'error': 'ocr_rate_limited'}
            else:
                if remaining > 0:
                    time.sleep(remaining)  # Tolerate small 1 Hz arrival jitter off the GPU.
                self.server.last_started = time.monotonic()
                status,result=200,self.server.engine.read(raw, frame)
        except OCRDeferred:
            status,result=429,{'error': 'actor_busy_or_unavailable'}
        except Exception as exc:
            status,result=422,{'error': 'ocr_failed', 'error_type': type(exc).__name__}
        finally:
            self.server.slot.release()
        self.reply(status,result)  # Network writes never retain the inference slot.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1', choices=['127.0.0.1', '::1', '0.0.0.0'])
    parser.add_argument('--port', type=int, default=8001)
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--model-dir', help='External OCR weight directory')
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    parser.add_argument('--model-size', choices=['small', 'medium'], default='small')
    parser.add_argument('--min-interval', type=float, default=None)
    parser.add_argument('--cpu-fallback-port', type=int)
    parser.add_argument('--actor-port', type=int, default=8000)
    args = parser.parse_args()
    if args.cpu_fallback_port is not None and (args.device!='cuda' or
            not 1 <= args.cpu_fallback_port <= 65535 or args.cpu_fallback_port in (8000,args.port)):
        parser.error('CPU fallback requires CUDA and a distinct loopback service port')
    args.model_dir = args.model_dir or '/models/ocr/PP-OCRv6-' + args.model_size
    if not 1 <= args.threads <= 8:
        parser.error('threads must be between 1 and 8')
    if not 1 <= args.actor_port <= 65535 or args.actor_port == args.port:
        parser.error('actor-port must be a distinct valid port')
    if args.min_interval is None:
        args.min_interval = 1.0 if args.device == 'cuda' else 0
    if not math.isfinite(args.min_interval) or args.min_interval < 0:
        parser.error('min-interval must be finite and nonnegative')
    engine = OCR(model_dir=args.model_dir, threads=args.threads,
                 device=args.device, model_size=args.model_size, actor_port=args.actor_port)
    # Health becomes available only after detection and recognition are warm.
    # This synthetic image contains no user data and avoids a slow first frame.
    from PIL import Image, ImageDraw, ImageFont
    sample=Image.new('RGB',(1280,720) if args.device == 'cuda' else (640,160),'white')
    ImageDraw.Draw(sample).text((20,40),'OCR READY 12345',fill='black',font=ImageFont.load_default(size=40))
    data=io.BytesIO();sample.save(data,format='PNG');engine.read(data.getvalue(),'warmup')
    engine.warm_recognition()
    if engine.gate is not None:engine.gate.enabled=True
    if args.cpu_fallback_port is not None:engine=CPUFallback(engine,args.cpu_fallback_port)
    # It owns its models and request slot; never enters the actor's lock.
    with HTTP((args.host, args.port), engine, args.min_interval) as server:
        print(json.dumps({'event': 'ocr_listening', 'host': args.host, 'port': args.port}), flush=True)
        server.serve_forever(poll_interval=.2)


if __name__ == '__main__':
    main()
