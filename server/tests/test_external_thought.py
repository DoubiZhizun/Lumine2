"""CPU-only contract and real serving-function regressions; no torch or weights."""
import ast
import asyncio
import copy
import json
from pathlib import Path
import sys
import threading
import time
import uuid
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sash.protocol.external_thought import (
    MESSAGE_KEY, PROTOCOL_VERSION, attach_instruction, finish_external_reply,
    parse_external_thought, thought_prefix,
)
from sash.protocol.action_only import validated_decoder_policy, parse_action_only, parse_allow_self_thinking
from sash.protocol.reasoning_history import ReasoningHistory
from sash.special_tokens import ACTION_START_ID, ACTION_END_ID, IM_END_ID, THOUGHT_START_ID

ACTION = "<|action_start|>0 0 0" + "<|action_sep|>W" * 6 + "<|action_end|>"
INSTRUCTION = {"id": "run:plan:2", "text": "朝任务标记前进"}


def functions(*names, **extra):
    # Exercise actual server function bodies with an append-only CPU executor.
    # GPU-dependent imports are intentionally not executed.
    tree = ast.parse((ROOT / "sash/server.py").read_text())
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    if len(nodes) != len(names):
        raise AssertionError("Missing serving functions")
    for n in nodes:
        n.decorator_list = []
    ns = dict(copy=copy, json=json, time=time, torch=SimpleNamespace(Tensor=object),
              ReasoningHistory=ReasoningHistory, EXTERNAL_THOUGHT_KEY=MESSAGE_KEY,
              thought_prefix=thought_prefix, finish_external_reply=finish_external_reply,
              EXTERNAL_THOUGHT_PROTOCOL_VERSION=PROTOCOL_VERSION,
              validated_decoder_policy=validated_decoder_policy,
              ACTION_START_ID=ACTION_START_ID, ACTION_END_ID=ACTION_END_ID,
              THOUGHT_START_ID=THOUGHT_START_ID, IM_END_ID=IM_END_ID,
              STOP_IDS=(ACTION_END_ID, IM_END_ID))
    ns.update(extra)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / "sash/server.py"), "exec"), ns)
    return ns


class ProtocolTests(unittest.TestCase):
    def test_self_thinking_control_is_explicit_boolean_and_defaults_to_on(self):
        self.assertTrue(parse_allow_self_thinking({}))
        self.assertFalse(parse_allow_self_thinking({'allow_self_thinking':False}))
        for invalid in (0, 1, None, 'false'):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                parse_allow_self_thinking({'allow_self_thinking':invalid})
    def parse(self, value, **kwargs):
        return parse_external_thought({"external_thought": value}, reasoning=kwargs.get("reasoning", True), action_only=kwargs.get("action_only", False))

    def test_absent_field_leaves_existing_api_unchanged(self):
        self.assertIsNone(parse_external_thought({}, reasoning=False, action_only=True))
        self.assertEqual(finish_external_reply(None, ACTION), ACTION)
        self.assertEqual(thought_prefix(None), "")

    def test_plain_instruction_is_bounded_and_copied(self):
        value = self.parse(INSTRUCTION)
        self.assertEqual(value, INSTRUCTION)
        self.assertIsNot(value, INSTRUCTION)
        self.assertEqual(self.parse({"id": "x", "text": "  原地观察  "})["text"], "原地观察")

    def test_rejects_incompatible_mode(self):
        for kwargs in [{"reasoning": False}, {"action_only": True}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.parse(INSTRUCTION, **kwargs)

    def test_rejects_bad_shape_and_special_tokens(self):
        for value in ["plan", {}, {**INSTRUCTION, "extra": 1},
                      {"id": "x", "text": ""}, {"id": "", "text": "plan"},
                      {"id": "x\n", "text": "plan"}, {"id": "x"*129, "text": "plan"},
                      {"id": "x", "text": "a"*513}, {"id": "x", "text": "𠮷"*513},
                      {"id": "x", "text": "<|im_end|>"},
                      {"id": "x", "text": "<think>plan</think>"},
                      {"id": "x", "text": "p\x00lan"}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.parse(value)

    def test_internal_metadata_cannot_bypass_top_level_validation(self):
        msg = {"role": "user", "content": "frame", MESSAGE_KEY: {"text": "unvalidated"}}
        self.assertNotIn(MESSAGE_KEY, attach_instruction(msg, None))
        attached = attach_instruction(msg, INSTRUCTION)
        self.assertEqual(attached[MESSAGE_KEY], INSTRUCTION)
        self.assertEqual(msg[MESSAGE_KEY], {"text": "unvalidated"})
        with self.assertRaises(ValueError):
            attach_instruction({"role": "assistant", "content": "not an observation"}, INSTRUCTION)

    def test_prefix_only_completed_real_action(self):
        self.assertEqual(finish_external_reply(INSTRUCTION, ACTION), thought_prefix(INSTRUCTION)+ACTION)
        for reply in ["", "<|action_start|>0 0 0", thought_prefix(INSTRUCTION)+ACTION,
                      "<|action_start|>0 0 0<|action_sep|>NotAKey<|action_end|>"]:
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                finish_external_reply(INSTRUCTION, reply)


class ServingTests(unittest.TestCase):
    def test_current_assistant_prefill_has_exactly_one_thought(self):
        processor = SimpleNamespace(apply_chat_template=lambda messages, **kwargs:
            "".join(m["role"]+":"+m["content"]+";" for m in messages))
        ns = functions("_tokenise", _processor=processor, _tokenise_rendered=lambda text, images: (text, images))
        messages = [{"role": "system", "content": "跟随最新指示操作"},
                    attach_instruction({"role": "user", "content": "frame"}, INSTRUCTION)]
        rendered, images = ns["_tokenise"](messages, [])
        self.assertTrue(rendered.endswith("<|im_start|>assistant\n"+thought_prefix(INSTRUCTION)))
        self.assertEqual(rendered.count("<|thought_start|>"), 1)
        messages[-1].pop(MESSAGE_KEY)
        plain, _ = ns["_tokenise"](messages, [])
        self.assertTrue(plain.endswith("<|im_start|>assistant\n"))
        self.assertNotIn("<|thought_start|>", plain)

    def test_new_instruction_does_not_reset_existing_session(self):
        reset = Mock()
        state = SimpleNamespace(turn_kv_counts=[10], system_prompt="跟随最新指示操作",
                                reasoning_context=ReasoningHistory(), context_initialized=True)
        ns = functions("_prepare_chat", _state=state, _reasoning=True,
                       _predecoded_tls=SimpleNamespace(entry=None),
                       _parse_user_content=lambda content: (content, None), _do_reset=reset)
        for instruction in [INSTRUCTION, {"id": "run:plan:3", "text": "原地停步"}]:
            current = attach_instruction({"role": "user", "content": "frame"}, instruction)
            prefill, _, _, _, cold = ns["_prepare_chat"]([
                {"role": "system", "content": state.system_prompt}, current])
            self.assertEqual(prefill, [current])
            self.assertFalse(cold)
        reset.assert_not_called()
        self.assertEqual(state.turn_kv_counts, [10])

    def test_native_episode_promotion_keeps_older_reasoning(self):
        history = ReasoningHistory(history_rounds=15)
        old = {"role": "user", "content": "old frame", "observation_index": 1}
        history.append_turn(old, "<|thought_start|>旧决策<|thought_end|>"+ACTION)
        history.append_turn({"role": "user", "content": "intermediate frame"}, ACTION)
        state = SimpleNamespace(reasoning_context=history)
        ns = functions("_record_history", _state=state, _reasoning=True,
                       _reasoning_history_rounds=15, _executor=SimpleNamespace())
        current = attach_instruction({"role": "user", "content": "new frame", "observation_index": 3}, INSTRUCTION)
        ns["_record_history"](current, finish_external_reply(INSTRUCTION, ACTION))
        self.assertEqual(len(history.reasoning), 2)
        self.assertEqual(history.reasoning[0][0], old)
        self.assertEqual(history.reasoning[-1][0][MESSAGE_KEY], INSTRUCTION)
        self.assertEqual(history.reasoning[-1][1]["content"], thought_prefix(INSTRUCTION)+ACTION)
        self.assertEqual(history.action_frames, 0)  # Normal lower-sash boundary.
        self.assertEqual(state.reasoning_boundary, "reasoning_new_thought")

    def test_completed_episode_retokenization_does_not_duplicate_prefix(self):
        processor = SimpleNamespace(apply_chat_template=lambda messages, **kwargs:
            "".join(m["role"]+":"+m["content"]+";" for m in messages))
        ns = functions("_tokenise_turn_pair", _processor=processor,
                       _parse_user_content=lambda content: (content, None),
                       _tokenise_rendered=lambda text, images: (text, images))
        current = attach_instruction({"role": "user", "content": "frame"}, INSTRUCTION)
        rendered, _ = ns["_tokenise_turn_pair"](current, finish_external_reply(INSTRUCTION, ACTION))
        self.assertEqual(rendered.count("<|thought_start|>"), 1)
        self.assertEqual(rendered.count("<|action_start|>"), 1)

    def test_decode_continues_actions_and_accounts_for_prefilled_thought(self):
        class Scalar(int):
            def item(self):return int(self)
        state = SimpleNamespace(req=SimpleNamespace(pos=10), turn_mtp_counts=[],
                                pending_close=False)
        ex = SimpleNamespace(kv_seq=Scalar(10), mtp_seq=Scalar(0),
                             tail_unbacked=False, _slot_accept_rates=[1.0],
                             set_action_only=Mock())
        event = SimpleNamespace(record=lambda: None, elapsed_time=lambda other: 0.)
        reset = Mock();sample = Mock(return_value=ACTION_START_ID)
        ids = SimpleNamespace(shape=(1, 7))
        def prefill(*args):
            state.req.pos += 7;ex.kv_seq = Scalar(state.req.pos)
            return None, None
        def decode(*args, **kwargs):
            self.assertTrue(kwargs.get("action_only"))
            state.req.pos += 2;ex.kv_seq = Scalar(state.req.pos);ex.mtp_seq=Scalar(2)
            return [ACTION_START_ID, ACTION_END_ID], 1.0, 1, ACTION, None
        ns = functions("_prefill_and_decode", _state=state, _executor=ex,
                       _reasoning=True, _trim_mtp_cache=lambda: None,
                       _ev=[event]*5, _tokenise=lambda *args: (ids,None,None),
                       _pending_prefix_len=lambda: 0, _prepend_pending_close=lambda value:value,
                       _check_capacity=Mock(), _prefill_reasoning=prefill,
                       _sample_first_token=sample, _decode_with_format_guard=decode,
                       _cuda_sync=lambda: None, _do_reset=reset, _min_action_tokens=lambda: 6)
        current = attach_instruction({"role": "user", "content": "frame"}, INSTRUCTION)
        reply, net_kv, timing = ns["_prefill_and_decode"]([current], [], 64, None, force_thinking=True)
        self.assertEqual(reply, thought_prefix(INSTRUCTION)+ACTION)
        self.assertEqual(net_kv, 9)
        self.assertTrue(timing["started_thinking"])
        self.assertFalse(timing["forced_thinking"])
        self.assertEqual(timing["external_thought"]["source"], "external_planner")
        self.assertEqual(timing["external_thought"]["id"], INSTRUCTION["id"])
        self.assertEqual(timing["n_generated"], 2)  # Supplied thought is input, not sampled output.
        self.assertTrue(timing["decoder_policy"]["action_only_effective"])
        ex.set_action_only.assert_called_once_with(True)
        sample.assert_called_once_with(None, force_thinking=True, action_only=True)
        reset.assert_not_called()


class EndpointTests(unittest.TestCase):
    def setup_endpoint(self):
        class HTTPError(Exception):
            def __init__(self, status_code, detail):
                self.status_code, self.detail = status_code, detail
        class Response:
            def __init__(self, body, background=None):
                self.body = json.dumps(body).encode()
                self.headers = {}
        class Scalar(int):
            def item(self): return int(self)
        state = SimpleNamespace(history=[], episode_turns=0, total_turns=0,
            reasoning_context=ReasoningHistory(), turn_kv_counts=[], turn_mtp_counts=[],
            reasoning_prefix_turns=0, reasoning_new_thoughts=0, system_prefix=0,
            req=SimpleNamespace(pos=0, rope_pos=0))
        ex = SimpleNamespace(kv_seq=Scalar(0), mtp_seq=Scalar(0),
            set_action_only=Mock(), _last_turn_vision=None)
        emit = Mock(); received = []
        async def predecode(user): return None
        def handle(messages, max_tokens, **kwargs):
            received.append(copy.deepcopy(messages))
            external = messages[-1].get(MESSAGE_KEY)
            state.episode_turns += 1
            state.total_turns += 1
            extras = dict(pos_before=0, kv_before=0, n_cached=0, image_wh=None,
                n_prefill_tok=20, n_image_tok=0, n_generated=2,
                finish_reason="stop", tail_unbacked=False, n_evicted=0,
                cold_start=state.episode_turns==1, forced_thinking=False,
                started_thinking=bool(external), steps_since_thinking=0,
                accept_rate=1., slot_accept_rates=[1.], n_steps=1,
                parse_ms=0., prepare_ms=0., preprocess_ms=0., prefill_ms=0., decode_ms=0., close_ms=0.)
            if external:
                extras['external_thought'] = {**external, 'source': 'external_planner', 'protocol_version': PROTOCOL_VERSION}
            if kwargs.get('action_only'):
                extras['decoder_policy'] = {'action_only_effective':True,'reasoning_tokens_generated':0}
            return finish_external_reply(external, ACTION), extras
        ns = functions("chat_completions", "_record_history", "_stream_checked_reasoning", "_stream_chat_sync", Request=object,
            asyncio=asyncio, os=os, uuid=uuid, HTTPException=HTTPError, JSONResponse=Response,
            _reasoning=True, _reasoning_history_rounds=15, _state=state, _executor=ex,
            MODEL_PATH='/model/test', config=SimpleNamespace(get_bool=lambda key:False, get_int=lambda key:0),
            parse_action_only=parse_action_only, parse_allow_self_thinking=parse_allow_self_thinking,
            parse_external_thought=parse_external_thought,
            attach_instruction=attach_instruction, _predecoded_tls=SimpleNamespace(),
            _predecode_user_image_maybe_async=predecode, _request_slot_lock=threading.Lock(),
            _inference_lock=threading.Lock(), _handle_chat=handle,
            _drain_pending_context_compact_locked=lambda:None,
            _async_context_compact_enabled=lambda:False, _advance_context_window=lambda:False,
            _emit=emit)
        return ns, state, received, emit, HTTPError

    def request(self, body):
        class Request:
            headers = {'x-evaluation-request-id': 'test-request'}
            async def body(self): return json.dumps(body).encode()
        return Request()

    def test_http_metadata_and_logs_identify_external_origin(self):
        ns, state, received, emit, _ = self.setup_endpoint()
        body = {'messages': [{'role':'system', 'content':'跟随最新指示操作'},
                             {'role':'user', 'content':'frame'}], 'external_thought':INSTRUCTION}
        response = asyncio.run(ns['chat_completions'](self.request(body)))
        result = json.loads(response.body)
        self.assertEqual(result['choices'][0]['message']['content'], thought_prefix(INSTRUCTION)+ACTION)
        self.assertEqual(result['external_thought']['id'], INSTRUCTION['id'])
        self.assertEqual(result['external_thought']['source'], 'external_planner')
        self.assertEqual(emit.call_args.args[0]['external_thought'], result['external_thought'])
        self.assertEqual(received[0][-1][MESSAGE_KEY], INSTRUCTION)
        self.assertEqual(len(state.reasoning_context.reasoning), 1)
        self.assertFalse(ns['_request_slot_lock'].locked())

    def test_plain_request_after_external_turn_preserves_history(self):
        ns, state, received, _, _ = self.setup_endpoint()
        messages = [{'role':'system', 'content':'跟随最新指示操作'}, {'role':'user', 'content':'frame'}]
        for body in [{'messages':messages, 'external_thought':INSTRUCTION}, {'messages':messages}]:
            response = asyncio.run(ns['chat_completions'](self.request(body)))
        self.assertNotIn('external_thought', json.loads(response.body))
        self.assertNotIn(MESSAGE_KEY, received[-1][-1])
        self.assertEqual(received[-1][1]['content'], 'frame')
        self.assertEqual(received[-1][2]['content'], thought_prefix(INSTRUCTION)+ACTION)
        self.assertEqual(len(state.reasoning_context.reasoning), 1)
        self.assertEqual(state.reasoning_context.action_frames, 1)

    def test_invalid_external_request_is_rejected_before_inference(self):
        for extra in [{'external_thought':{'text':'missing id'}},
                      {'external_thought':INSTRUCTION, 'action_only':True}]:
            ns, _, received, _, error = self.setup_endpoint()
            with self.subTest(extra=extra), self.assertRaises(error) as caught:
                asyncio.run(ns['chat_completions'](self.request({'messages':[{'role':'user','content':'frame'}], **extra})))
            self.assertEqual(caught.exception.status_code, 400)
            self.assertFalse(received)
            self.assertFalse(ns['_request_slot_lock'].locked())

    def test_self_thinking_off_keeps_external_episodes_and_forces_action_decoder(self):
        ns, state, received, _, _ = self.setup_endpoint()
        messages = [{'role':'system','content':'fixed'}, {'role':'user','content':'frame'}]
        for i in range(20):
            # External hints and plain action turns share the original SASH state.
            for hint in (True, False):
                body = {'messages':messages, 'allow_self_thinking':False}
                if hint: body['external_thought'] = {**INSTRUCTION, 'id':str(i)}
                result = json.loads(asyncio.run(ns['chat_completions'](self.request(body))).body)
                self.assertTrue(result['decoder_policy']['action_only_effective'])
                self.assertEqual(result['decoder_policy']['reasoning_tokens_generated'],0)
                if not hint:
                    self.assertEqual(result['choices'][0]['message']['content'], ACTION)
                    self.assertNotIn('external_thought',result)
        self.assertEqual(len(state.reasoning_context.reasoning),15)
        self.assertEqual(state.reasoning_context.action_frames,1)
        self.assertEqual(state.episode_turns,40)
        self.assertGreater(len(received[-1]),3)

    def test_stream_self_thinking_off_preserves_external_history_and_receipt(self):
        ns, state, _, _, _ = self.setup_endpoint()
        for hint in (True, False):
            user = attach_instruction({'role':'user','content':'frame'},INSTRUCTION if hint else None)
            messages = [{'role':'system','content':'fixed'}]+list(state.history)+[user]
            chunks = list(ns['_stream_chat_sync'](messages,64,'request','model',allow_self_thinking=False))
            first = json.loads(chunks[0].decode().removeprefix('data: '))
            self.assertTrue(first['decoder_policy']['action_only_effective'])
            self.assertEqual(first['decoder_policy']['reasoning_tokens_generated'],0)
        self.assertEqual(len(state.reasoning_context.reasoning),1)
        self.assertEqual(state.reasoning_context.action_frames,1)

    def test_stream_contains_origin_and_promotes_actual_action(self):
        ns, state, _, emit, _ = self.setup_endpoint()
        messages = [{'role':'system', 'content':'跟随最新指示操作'},
                    attach_instruction({'role':'user', 'content':'frame'}, INSTRUCTION)]
        chunks = list(ns['_stream_chat_sync'](messages, 64, 'request', 'model'))
        first = json.loads(chunks[0].decode().removeprefix('data: '))
        self.assertEqual(first['external_thought']['source'], 'external_planner')
        self.assertEqual(first['choices'][0]['delta']['content'], thought_prefix(INSTRUCTION)+ACTION)
        self.assertEqual(chunks[-1], b'data: [DONE]\n\n')
        self.assertEqual(len(state.reasoning_context.reasoning), 1)
        self.assertEqual(emit.call_args.args[0]['external_thought']['id'], INSTRUCTION['id'])
        self.assertFalse(ns['_inference_lock'].locked())


if __name__ == "__main__":
    unittest.main()
