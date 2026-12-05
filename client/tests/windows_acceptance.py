"""Opt-in integration worker for a disposable synthetic Windows test window.

Invoked by deploy/qemu/acceptance.py; never run against a real game/account.
"""
import json
import os
from pathlib import Path
import sys
import time

import cv2
import numpy as np
import base64

from lumine2_client.env.qmp_env import QMPGameEnv
from lumine2_client.env.stop_hotkey import StopController
from lumine2_client.model.action_protocol import parse_output
from lumine2_client.model.inference import process_frame

if os.environ.get('RUN_QMP_ACCEPTANCE') != '1':
    raise SystemExit('Requires RUN_QMP_ACCEPTANCE=1 and a foreground synthetic test window')
scenario=sys.argv[1]
with StopController() as stop:
    env=QMPGameEnv(qmp_socket='/control/qmp.sock',frame_dir='/frames',target_ready=True,stop_event=stop.event)
    try:
        frame=env.reset()
        if scenario=='basic':
            colors=[frame[100,x].tolist() for x in (100,800,1400)]
            assert colors==[[0,0,255],[0,255,0],[255,0,0]],colors
            decoded=cv2.imdecode(np.frombuffer(base64.b64decode(process_frame(frame)),np.uint8),cv2.IMREAD_COLOR)
            assert decoded.shape==(720,1280,3)
            sample_started=time.monotonic(); first_id=env.frame_num
            stop.wait(1)
            observed_fps=(env.frame_num-first_id)/(time.monotonic()-sample_started)
            assert 3 <= observed_fps <= 7,observed_fps
            env.inputs.send([{'type':'abs','data':{'axis':axis,'value':round(pixel/maximum*32767)}}
                             for axis,pixel,maximum in [('x',400,1919),('y',400,1079)]])
            stop.wait(.15)
            _,batch=parse_output('<|action_start|>60 40 1'+'<|action_sep|>W LB'*6+'<|action_end|>')
            started=time.monotonic();env.step(batch);elapsed=time.monotonic()-started
            env.inputs.scroll(-1)
            env.inputs.set_mouse_button('right',True);stop.wait(.08);env.inputs.set_mouse_button('right',False)
            env.inputs.set_mouse_button('middle',True);stop.wait(.08);env.inputs.set_mouse_button('middle',False)
            print(json.dumps({'scenario':scenario,'colors_bgr':colors,'model_shape':list(decoded.shape),'six_slice_ms':round(elapsed*1000,2),'observed_fps':round(observed_fps,2),'active_keys':sorted(env.active_keys),'expected_final_click_position':[460,440]}),flush=True)
        elif scenario=='exception':
            try:env.step([((0,0,0),['w','LMB']),((0,0,0,0),[])])
            except ValueError:pass
            else:raise AssertionError('Expected invalid action failure')
            assert not env.active_keys
            print(json.dumps({'scenario':scenario,'released':True}),flush=True)
        elif scenario=='signal':
            for key in ['w','shift','LMB']:
                env.active_keys.add(key);env._set_key(key,True)
            Path('/logs/acceptance-held.json').write_text(json.dumps({'holding':True}))
            try:stop.wait(20)
            except KeyboardInterrupt:pass
            print(json.dumps({'scenario':scenario,'stop_received':stop.event.is_set()}),flush=True)
        else:raise ValueError(scenario)
    finally:env.close()
