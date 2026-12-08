"""Package relocation must preserve entry points, configuration and prompts."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lumine2_client import cli, config, paths
from lumine2_client.model import client


class PackageTests(unittest.TestCase):
    def test_health_probe_reconnects_once_without_sharing_inference_session(self):
        with client.ModelClient('http://127.0.0.1:8000/v1/chat/completions','Lumine2') as m:
            probes=[MagicMock(),MagicMock()]
            for p in probes:p.__enter__.return_value=p
            probes[0].get.side_effect=client.requests.ConnectionError('closed idle connection')
            response=SimpleNamespace(status_code=200,raise_for_status=lambda:None,json=lambda:{'status':'ok'},close=lambda:None)
            probes[1].get.return_value=response
            with patch.object(client.requests,'Session',side_effect=probes), patch.object(m,'_request') as shared:
                status=m.probe_alive()
            self.assertTrue(status['recovered']);self.assertEqual(status['attempts'],2)
            shared.assert_not_called()
            self.assertEqual(probes[1].get.call_args.kwargs['headers'],{'Connection':'close'})

    def test_unreachable_health_after_fresh_confirmation_is_a_peer_failure(self):
        with client.ModelClient('http://127.0.0.1:8000/v1/chat/completions','Lumine2') as m:
            probes=[MagicMock(),MagicMock()]
            for p in probes:
                p.__enter__.return_value=p;p.get.side_effect=client.requests.ConnectionError('peer unavailable')
            with patch.object(client.requests,'Session',side_effect=probes), self.assertRaises(client.requests.ConnectionError) as caught:
                m.probe_alive()
            self.assertEqual(caught.exception.peer_probe_diagnostics['attempts'],2)
            self.assertEqual(len(caught.exception.peer_probe_diagnostics['failures']),2)

    def test_external_thought_requires_capability_and_exact_acknowledgement(self):
        health={'reasoning':True,'force_thinking_steps':120,'action_window_frames':120,
                'reasoning_history_rounds':15,'max_len':131072}
        status=SimpleNamespace(raise_for_status=lambda:None,json=lambda:health)
        instruction={'id':'run:1:0','text':'朝黄色标记前进'}
        text='<|thought_start|>'+instruction['text']+'<|thought_end|><|action_start|>0 0 0<|action_end|>'
        receipt={**instruction,'source':'external_planner','protocol_version':'external_thought_v1'}
        def reply(value):return SimpleNamespace(raise_for_status=lambda:None,headers={},
                 content=json.dumps({'choices':[{'message':{'content':text}}],**value}).encode())
        with client.ModelClient('http://127.0.0.1:8000/v1/chat/completions','Lumine2') as m:
            m.require_external_thought=True
            with patch.object(m,'_request',return_value=status), self.assertRaises(RuntimeError):
                m.check_server_config(log_path=None)
            health.update(external_thought_supported=True,external_thought_protocol_version='external_thought_v1')
            with patch.object(m,'_request',return_value=status), redirect_stdout(io.StringIO()):
                m.check_server_config(log_path=None)
            with patch.object(m,'_request',return_value=reply({})), self.assertRaises(RuntimeError):
                m.complete([{'role':'user','content':[]}],external_thought=instruction)
            with patch.object(m,'_request',return_value=reply({'external_thought':receipt})) as request:
                self.assertEqual(m.complete([{'role':'user','content':[]}],external_thought=instruction),text)
                self.assertEqual(json.loads(request.call_args.kwargs['data'])['external_thought'],instruction)
                self.assertEqual(m.last_external_thought,receipt)

    def test_external_only_actor_controls_generation_without_losing_sash_history(self):
        health={'reasoning':True,'force_thinking_steps':120,'action_window_frames':120,
                'reasoning_history_rounds':15,'max_len':131072,
                'external_thought_supported':True,'external_thought_protocol_version':'external_thought_v1'}
        status=SimpleNamespace(raise_for_status=lambda:None,json=lambda:health)
        instruction={'id':'run:1:0','text':'朝黄标走'}
        action='<|action_start|>0 0 0<|action_end|>'
        policy={'action_only_effective':True,'reasoning_tokens_generated':0}
        history={'history':[[{'role':'user','content':[]},{'role':'assistant','content':'earlier thought'}]]}
        with client.ModelClient('http://127.0.0.1:8000/v1/chat/completions','Lumine2') as m:
            m.allow_self_thinking=False;m.require_external_thought=True
            with patch.object(m,'_request',return_value=status), self.assertRaises(RuntimeError):
                m.check_server_config(log_path=None)
            health.update(self_thinking_control_supported=True,self_thinking_control_protocol_version='self_thinking_control_v1')
            with patch.object(m,'_request',return_value=status),redirect_stdout(io.StringIO()):
                m.check_server_config(log_path=None)
            for hint in (instruction,None,None):
                text=('<|thought_start|>'+hint['text']+'<|thought_end|>' if hint else '')+action
                body={'choices':[{'message':{'content':text}}],'decoder_policy':policy,'reasoning_context':history}
                if hint:body['external_thought']={**hint,'source':'external_planner','protocol_version':'external_thought_v1'}
                response=SimpleNamespace(raise_for_status=lambda:None,headers={},content=json.dumps(body).encode())
                with patch.object(m,'_request',return_value=response) as request:
                    self.assertEqual(m.complete([{'role':'user','content':[]}],external_thought=hint),text)
                payload=json.loads(request.call_args.kwargs['data'])
                self.assertIs(payload['allow_self_thinking'],False)
                self.assertNotIn('action_only',payload)
                self.assertTrue(payload['include_reasoning_context'])
                self.assertEqual(m.last_reasoning_context,history)
                self.assertEqual(m.last_decoder_policy,policy)
                self.assertEqual(m.mode,'reasoning')

    def test_external_only_actor_requires_zero_generated_reasoning_receipt(self):
        with client.ModelClient('http://127.0.0.1:8000/v1/chat/completions','Lumine2') as m:
            m.server_reasoning=True;m.allow_self_thinking=False
            for policy in (None, {'action_only_effective':True,'reasoning_tokens_generated':1}):
                body={'choices':[{'message':{'content':'<|action_start|>0 0 0<|action_end|>'}}],'decoder_policy':policy}
                response=SimpleNamespace(raise_for_status=lambda:None,headers={},content=json.dumps(body).encode())
                with patch.object(m,'_request',return_value=response),self.assertRaises(RuntimeError):
                    m.complete([{'role':'user','content':[]}])

    def test_optional_config_export_and_history_do_not_gate_valid_response(self):
        with tempfile.TemporaryDirectory() as directory:
            blocker = Path(directory)/'blocker'
            blocker.write_bytes(b'keep')
            health = {'reasoning':True, 'force_thinking_steps':120, 'action_window_frames':120,
                      'reasoning_history_rounds':15, 'max_len':131072}
            status = SimpleNamespace(raise_for_status=lambda:None, json=lambda:health)
            text = '<|action_start|>0 0 0<|action_end|>'
            reply = SimpleNamespace(raise_for_status=lambda:None, headers={},
                                    content=json.dumps({'choices':[{'message':{'content':text}}]}).encode())
            with client.ModelClient('http://127.0.0.1:8000/v1/chat/completions','Lumine2') as model:
                with patch.object(model,'_request',side_effect=[status,reply]), redirect_stdout(io.StringIO()):
                    model.check_server_config(log_path=blocker/'export')
                    self.assertEqual(model.complete([{'role':'user','content':[]}]),text)
                    self.assertIsNone(model.last_reasoning_context)

    def test_config_and_prompts_resolve_from_another_working_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            code = (
                "from lumine2_client import paths, cli, config; import json; "
                "games = cli.list_games(); config.read_config(None, games); "
                "print(json.dumps([str(paths.CONFIG_PATH), str(paths.PROMPT_ROOT), len(games)]))"
            )
            result = subprocess.run(
                [sys.executable, "-c", code], cwd=directory,
                env={**os.environ, "PYTHONPATH": str(ROOT)},
                capture_output=True, text=True, check=True,
            )
        config_path, prompt_path, count = json.loads(result.stdout)
        self.assertEqual(Path(config_path), ROOT / "config.json")
        self.assertEqual(Path(prompt_path), ROOT / "prompts")
        self.assertEqual(count, len(list((ROOT / "prompts" / "games").glob("*.txt"))))

    def test_every_game_loads_both_mode_endings(self):
        for game in cli.list_games():
            for mode in ("reasoning", "instant"):
                with self.subTest(game=game, mode=mode), redirect_stdout(io.StringIO()):
                    template = cli.load_prompt(game, mode)
                    prompt = cli.build_system_prompt(template, "migration test", history_rounds=15)
                    self.assertIn("migration test", prompt)
                    self.assertNotIn("<instruction>", prompt)
                    self.assertNotIn("<history_rounds>", prompt)

    def test_cli_overrides_still_win_over_game_defaults(self):
        args = cli.parse_args(["--game", "genshin_impact_cn", "--instruction", "override", "--process-name", "Test.exe"])
        config.apply_config(args, cli.list_games())
        self.assertEqual(args.instruction, "override")
        self.assertEqual(args.process_name, "Test.exe")
        self.assertTrue(args.handoff_release_keys)

    def test_existing_launch_script_and_module_entry_have_the_same_options(self):
        outputs = []
        for command in ([sys.executable, str(ROOT / "run.py"), "--help"],
                        [sys.executable, "-m", "lumine2_client", "--help"]):
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
            outputs.append(result.stdout.split("options:", 1)[1])
        self.assertEqual(*outputs)
        self.assertIn("--game", outputs[0])
        self.assertIn("--config", outputs[0])

    def test_local_modules_do_not_shadow_the_client_package(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("config", "cli", "model", "env", "step_log"):
                (Path(directory) / f"{name}.py").write_text("raise AssertionError('wrong module')\n")
            subprocess.run(
                [sys.executable, "-m", "lumine2_client", "--help"], cwd=directory,
                env={**os.environ, "PYTHONPATH": str(ROOT)},
                capture_output=True, text=True, check=True,
            )

    def test_dotenv_locations_and_environment_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "project"
            work = Path(directory) / "work"
            project.mkdir()
            work.mkdir()
            (project / ".env").write_text("MODEL_BASE_URL=http://project\nMODEL_NAME=project\n")
            (work / ".env").write_text("MODEL_BASE_URL=http://work\nMODEL_NAME=work\n")
            with patch.object(client, "CLIENT_ROOT", project), patch.object(Path, "cwd", return_value=work):
                self.assertEqual(client._dotenv_candidates(), [project / ".env", work / ".env"])
                with patch.dict(os.environ, {"MODEL_BASE_URL": "http://explicit"}, clear=True), \
                        patch.object(client, "_DOTENV_LOADED", False):
                    client._load_dotenv()
                    self.assertEqual(os.environ["MODEL_BASE_URL"], "http://explicit")
                    self.assertEqual(os.environ["MODEL_NAME"], "work")

    def test_check_server_config_logs_optional_sampling_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            for reasoning, expected_keys, omitted_keys in (
                (True, ("reasoning_temperature", "reasoning_top_p", "action_temperature", "action_top_p"), ()),
                (False, ("action_temperature", "action_top_p"), ("reasoning_temperature", "reasoning_top_p")),
            ):
                log_path = Path(directory) / f"run_{reasoning}.jsonl"
                mc = client.ModelClient("http://127.0.0.1:8000/v1/chat/completions", "Lumine2")
                health = {
                    "reasoning": reasoning,
                    "force_thinking_steps": 120 if reasoning else -1,
                    "action_window_frames": 120 if reasoning else 135,
                    "reasoning_history_rounds": 15,
                    "max_len": 131072,
                    "reasoning_temperature": 1.0,
                    "reasoning_top_p": 0.95,
                    "action_temperature": 1.0,
                    "action_top_p": 0.99,
                }
                response = type("Resp", (), {
                    "raise_for_status": lambda self: None,
                    "json": lambda self: health,
                })()
                buf = io.StringIO()
                with patch.object(mc, "_request", return_value=response), redirect_stdout(buf):
                    cfg = mc.check_server_config(log_path=log_path)
                for key in expected_keys:
                    self.assertEqual(cfg[key], health[key])
                    self.assertIn(f'"{key}"', buf.getvalue())
                for key in omitted_keys:
                    self.assertNotIn(key, cfg)
                saved = json.loads(Path(f"{log_path}.server.jsonl").read_text(encoding="utf-8").splitlines()[-1])
                self.assertEqual(saved["server_config"], cfg)


if __name__ == "__main__":
    unittest.main()
