#!/usr/bin/env python3
"""Finite Linux/QMP cost probe with no model requests or nonzero input.

Requires the normal restricted control/frame mounts and an idle input owner.
Measures empty six-slice batches, zero-relative-motion QMP command latency,
PPM decode/copy costs and a separate fake-transport ledger-write cost.
Command acknowledgements do not measure guest input-to-display latency.
"""

def main():
    import collections,json,statistics,threading,time,uuid
    from pathlib import Path
    import cv2
    from lumine2_client.env.qmp_env import QMPGameEnv,QMPInput
    from lumine2_client.env.qmp import QMP
    stats=collections.defaultdict(list);lock=threading.Lock();context=threading.local()
    def add(k,v):
     with lock:stats[k].append(v)
    def describe(values):
     values=sorted(values)
     return {'count':len(values),'median_ms':round(statistics.median(values),4),'p95_ms':round(values[int((len(values)-1)*.95)],4),'max_ms':round(max(values),4)}
    original_call=QMP.call
    class TimedLock:
     def __init__(self,inner):self.inner=inner
     def __enter__(self):
      t=time.perf_counter();self.inner.acquire();context.lock_wait_ms=(time.perf_counter()-t)*1000
      return self
     def __exit__(self,*_):self.inner.release()
    def call(self,command,arguments=None):
     start=time.perf_counter();context.command=command
     if command=='screendump':context.capture_start=start
     result=original_call(self,command,arguments)
     add(command+'.roundtrip_ms',(time.perf_counter()-start)*1000)
     add(command+'.lock_wait_ms',getattr(context,'lock_wait_ms',0))
     return result
    QMP.call=call
    imread=cv2.imread
    def read(*args,**kwargs):
     t=time.perf_counter();result=imread(*args,**kwargs);add('ppm_imread_ms',(time.perf_counter()-t)*1000);return result
    cv2.imread=read
    store=QMPGameEnv._store_frame
    def stored(self,frame):
     t=time.perf_counter();result=store(self,frame);add('frame_copy_ms',(time.perf_counter()-t)*1000)
     if hasattr(context,'capture_start'):add('capture_total_ms',(time.perf_counter()-context.capture_start)*1000)
     return result
    QMPGameEnv._store_frame=stored
    g=QMPGameEnv(qmp_socket='/control/qmp.sock',frame_dir='/frames',target_ready=True)
    g.qmp.lock=TimedLock(g.qmp.lock)
    try:
     g.reset()
     empty=[((0,0,0),[])]*6
     for _ in range(50):
      t=time.perf_counter();g.step(empty);add('empty_six_slice_batch_ms',(time.perf_counter()-t)*1000)
     # Zero relative motion routes through QEMU's real injection command but does
     # not move the pointer or press any button/key.
     for _ in range(150):
      t=time.perf_counter();g.inputs.send([{'type':'rel','data':{'axis':'x','value':0}},{'type':'rel','data':{'axis':'y','value':0}}]);g._wait(max(0,1/30-(time.perf_counter()-t)))
     class NoGuestInput:
      def call(self,*_):return {}
     path=Path('/control')/('throughput-local-ledger-'+uuid.uuid4().hex+'.json')
     inp=QMPInput(NoGuestInput(),path)
     try:
      for _ in range(100):
       for down in (True,False):
        t=time.perf_counter();inp.set_key('w',down);add('held_ledger_update_without_injection_ms',(time.perf_counter()-t)*1000)
     finally:path.unlink(missing_ok=True)
    finally:g.close()
    print(json.dumps({key:describe(values) for key,values in stats.items()},sort_keys=True))

if __name__ == '__main__':
    main()
