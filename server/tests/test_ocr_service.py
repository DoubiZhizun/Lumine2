"""OCR wire contract and backpressure without loading OCR models."""
import base64
import http.client
import importlib.util
import json
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from sash.ocr_service import (HTTP, MAX_BODY, OCR, BucketedRecognizer,
                              ActorIdleGate, GuardedDetector, OCRDeferred, CPUFallback)


class OCRServiceTests(unittest.TestCase):
    def setUp(self):
        class Engine:
            def read(self, raw, frame):
                if raw == b'bad':raise ValueError('bad image')
                return {'schema_version':1,'frame_id':frame,'width':1280,'height':720,'lines':[]}
        self.server=HTTP(('127.0.0.1',0),Engine())
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join(2)

    def post(self, value, headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=2)
        try:
            c.request('POST','/v1/ocr',json.dumps(value),headers or {})
            response=c.getresponse();return response.status,json.loads(response.read())
        finally:c.close()

    def request(self,raw=b'image'):
        return {'frame_id':'sample:1','image_base64':base64.b64encode(raw).decode()}

    def test_frame_identity_and_empty_text_are_preserved(self):
        status,body=self.post(self.request())
        self.assertEqual(status,200);self.assertEqual(body['frame_id'],'sample:1')
        self.assertEqual(body['lines'],[])

    def test_invalid_body_and_oversize_are_rejected(self):
        for value in [None,{},dict(self.request(),url='http://external'),
                      dict(self.request(),image_base64='not-base64')]:
            self.assertEqual(self.post(value)[0],400)
        self.assertEqual(self.post({},headers={'Content-Length':str(MAX_BODY+1)})[0],400)

    def test_busy_returns_immediately_and_slot_remains_usable(self):
        self.server.slot.acquire()
        try:self.assertEqual(self.post(self.request())[0],429)
        finally:self.server.slot.release()
        self.assertEqual(self.post(self.request())[0],200)

    def test_invalid_image_releases_request_slot(self):
        self.assertEqual(self.post(self.request(b'bad'))[0],422)
        self.assertEqual(self.post(self.request())[0],200)

    def test_rate_limit_rejects_bursts_without_poisoning_slot(self):
        self.server.min_interval=1
        self.assertEqual(self.post(self.request())[0],200)
        self.assertEqual(self.post(self.request())[0],429)
        self.assertFalse(self.server.slot.locked())
        self.server.last_started=time.monotonic()-2
        self.assertEqual(self.post(self.request())[0],200)

    def test_actor_busy_defers_ocr_without_poisoning_slot(self):
        with patch.object(self.server.engine,'read',side_effect=OCRDeferred('actor_busy')):
            self.assertEqual(self.post(self.request())[0],429)
        self.assertFalse(self.server.slot.locked())
        self.assertEqual(self.post(self.request())[0],200)

    def test_idle_gate_waits_and_fails_closed_before_gpu_launch(self):
        gate=ActorIdleGate();gate.enabled=True;gate.begin()
        with patch.object(gate,'idle',side_effect=[False,True]) as check:
            gate.wait_idle()
            self.assertEqual(check.call_count,2)
        called=[]
        detector=GuardedDetector(lambda pixels:called.append(pixels),gate)
        with patch.object(gate,'idle',side_effect=ConnectionError('unavailable')):
            with self.assertRaises(OCRDeferred):detector('must_not_launch')
        self.assertEqual(called,[])
        gate.deadline=time.monotonic()-1
        with patch.object(gate,'idle',return_value=False):
            with self.assertRaises(OCRDeferred):gate.wait_idle()
        self.assertEqual(gate.deferred_frames,2)

    def test_gpu_dependency_failure_is_explicit(self):
        fake=SimpleNamespace(preload_dlls=lambda:None,get_available_providers=lambda:['CPUExecutionProvider'])
        with patch.dict('sys.modules',{'rapidocr':SimpleNamespace(RapidOCR=lambda **k:None,ModelType=lambda x:x),'onnxruntime':fake}):
            with self.assertRaisesRegex(RuntimeError,'CUDA provider unavailable'):
                OCR(device='cuda',model_size='medium')

    def test_cpu_fallback_preserves_frame_and_failure_releases_connection(self):
        class Deferred:
            def read(self,raw,frame):raise OCRDeferred('actor_busy')
            def health(self):return {'engine':'rapidocr-cuda'}
        fallback=CPUFallback(Deferred(),self.server.server_port)
        self.assertEqual(fallback.read(b'image','fallback:1')['frame_id'],'fallback:1')
        self.assertEqual(fallback.frames,1)
        with self.assertRaises(OCRDeferred):fallback.read(b'bad','fallback:2')
        self.assertEqual(fallback.failures,1)
        self.assertEqual(fallback.read(b'image','fallback:3')['frame_id'],'fallback:3')

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'numeric adapter checked in OCR environment')
    def test_recognition_buckets_preserve_pixels_and_bound_width(self):
        import numpy as np
        class Delegate:
            def infer_argmax(self, pixels):
                self.pixels=pixels
                return 'result'
        delegate=Delegate();stage=BucketedRecognizer(delegate)
        pixels=np.ones((1,3,48,321),dtype=np.float32)
        self.assertEqual(stage.infer_argmax(pixels),'result')
        self.assertEqual(delegate.pixels.shape,(1,3,48,640))
        np.testing.assert_array_equal(delegate.pixels[:,:,:,:321],pixels)
        self.assertFalse(np.any(delegate.pixels[:,:,:,321:]))
        with self.assertRaisesRegex(ValueError,'bounded recognition width'):
            stage.infer_argmax(np.zeros((1,3,48,4097),dtype=np.float32))


if __name__=='__main__':unittest.main()
