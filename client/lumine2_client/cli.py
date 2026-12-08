"""Command line, prompt loading, and startup for the evaluation loop."""

import argparse
import os
import sys
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

from lumine2_client.config import CONFIG_PATH, apply_config
from lumine2_client.env.stop_hotkey import StopController
from lumine2_client.model.action_protocol import ACTION_FPS, OBS_FPS
from lumine2_client.model.frame_size import DEFAULT_FRAME_SIZE, parse_frame_size
from lumine2_client.model.interruptible import InterruptibleModel
from lumine2_client.runtime_log import RuntimeLog, emit, exception_details
from lumine2_client.paths import PROMPT_ROOT
from lumine2_client.step_log import best_effort_output


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Manually open a game and run evaluation; Ctrl+C/SIGTERM stops (Windows: Ctrl+F12).")
    parser.add_argument("--backend", choices=("windows", "linux", "qmp"),
                        default=os.environ.get("LUMINE_BACKEND", "windows" if sys.platform == "win32" else "qmp"))
    parser.add_argument("--qmp-socket", default=os.environ.get("QEMU_QMP_SOCKET", "/control/qmp.sock"))
    parser.add_argument("--frame-dir", default=os.environ.get("QEMU_FRAME_DIR", "/frames"))
    parser.add_argument("--guest-frame-dir", default=os.environ.get("QEMU_GUEST_FRAME_DIR", "/frames"))
    parser.add_argument("--target-ready", action="store_true",
                        help="Confirm you inspected the virtual console and the intended window is foreground; manual focus only")
    parser.add_argument("--record-frames", action="store_true", help="Also embed processed frames in step data; native screenshots are recorded separately on a best-effort basis")
    parser.add_argument("--release-inputs", action="store_true", help="Clear recorded held QMP keys/buttons after stopping the sole client")
    parser.add_argument("--probe", action="store_true", help="Check container DNS, model health/protocol and screenshot without reset or input")
    parser.add_argument("--instruction",
                        help="Task instruction; overrides games.<game>.instruction and "
                             "default_instruction in config.json")
    parser.add_argument("--process-name",
                        help="Running game executable name, e.g. GTA5.exe (used to focus the game window); "
                             "overrides games.<game>.process_name in config.json")
    parser.add_argument("--game", help="Prompt name in prompts/games/; omit to choose interactively")
    parser.add_argument("--start-delay", type=float, default=5,
                        help="Seconds before focusing/controlling the game (default: %(default)s)")
    parser.add_argument("--monitor-index", type=int, default=1)
    parser.add_argument("--max-steps", type=int, default=0, help="0 runs until Ctrl+F12")
    parser.add_argument("--frame-size", default=None,
                        help="Max model input WxH, or auto (capped at 1920x1080); overrides LUMINE_FRAME_SIZE")
    parser.add_argument("--no-crop-window", action="store_true", help="Capture the full monitor instead of the Windows game window")
    parser.add_argument("--user-mouse-pause-ms", type=float, default=0.0,
                        help="Windows: pause after physical mouse input for N ms (0 disables; try 750)")
    parser.add_argument("--execution-data-path", type=Path, help="Optional additional append-only JSONL export, outside automatic retention")
    parser.add_argument("--config", type=Path,
                        help=f"JSON config file (default: {CONFIG_PATH.name} in the client directory)")
    parser.add_argument("--planner-config", type=Path, help="Opt in to the DeepSeek decision assistant using this public JSON configuration")
    parser.add_argument("--planner-scope", help="Stable game/account/save identifier; required with --planner-config")
    parser.add_argument("--model-api-url", metavar="URL",
                        help="Use a compatible model service for this run; overrides MODEL_API_URL and MODEL_BASE_URL")
    args = parser.parse_args(argv)
    if args.model_api_url is not None:
        from lumine2_client.model.client import normalize_endpoint

        try:
            args.model_api_url = normalize_endpoint(args.model_api_url)
        except ValueError as exc:
            parser.error(f"--model-api-url: {exc}")
    if args.process_name is not None:
        args.process_name = args.process_name.strip()
        if not args.process_name:
            parser.error("--process-name must not be empty")
    if args.instruction is not None and not args.instruction.strip():
        parser.error("--instruction must not be empty")
    if not 0 <= args.start_delay < float("inf"):
        parser.error("--start-delay must be finite and >= 0")
    if not 0 <= args.user_mouse_pause_ms < float("inf"):
        parser.error("--user-mouse-pause-ms must be finite and >= 0")
    if args.monitor_index < 1 or args.max_steps < 0:
        parser.error("--monitor-index must be >= 1 and --max-steps must be >= 0")
    if args.planner_config and not args.planner_scope:
        parser.error("--planner-config requires --planner-scope")
    args.frame_size = args.frame_size or os.environ.get("LUMINE_FRAME_SIZE") or DEFAULT_FRAME_SIZE
    try:
        parse_frame_size(args.frame_size)
    except ValueError as exc:
        parser.error(f"--frame-size: {exc}")
    return args


# prompts/games/<game>.txt holds everything up to the mode section and is shared by
# both modes; prompts/modes/<mode>[.en].txt supplies the mode-specific ending.
# Games whose name ends in "_en" (or "-en") use the English mode endings.
GAME_ROOT = PROMPT_ROOT / "games"
MODE_ROOT = PROMPT_ROOT / "modes"


def prompt_language(game):
    """Prompt language: "en" for games named "*_en" (or "*-en"), otherwise "zh"."""
    return "en" if game.endswith(("_en", "-en")) else "zh"


def list_games():
    """Prompt names in prompts/games/, which are also the game names in config.json."""
    return sorted((path.stem for path in GAME_ROOT.glob("*.txt")), key=str.casefold)


def select_game(args, games):
    """Resolve --game, or ask for it, before connecting to the model server."""
    if not games:
        raise ValueError(f"No game prompts found in {GAME_ROOT}")
    if args.game is None:
        print(f"Select a game prompt ({GAME_ROOT}):", flush=True)
        for index, game in enumerate(games, 1):
            print(f"  {index}. {game}")
        while True:
            try:
                choice = input("Enter a game number or full game name: ").strip()
            except EOFError as exc:
                raise ValueError("Cannot choose interactively; pass --game with a prompt name.") from exc
            if choice in games:
                args.game = choice
                break
            if choice.isdecimal() and 1 <= int(choice) <= len(games):
                args.game = games[int(choice) - 1]
                break
            print("Invalid choice; enter a number or full game name from the list.", flush=True)
    if args.game not in games:
        raise ValueError(f"No prompt for game {args.game!r}; omit --game to list and choose one.")
    return args.game


def load_prompt(game, mode):
    """Join the shared game prompt with the ending for the server-selected mode."""
    game_path = GAME_ROOT / f"{game}.txt"
    suffix = "" if prompt_language(game) == "zh" else f".{prompt_language(game)}"
    mode_path = MODE_ROOT / f"{mode}{suffix}.txt"
    body = game_path.read_text(encoding="utf-8-sig").rstrip()
    if not body:
        raise ValueError(f"Empty system prompt: {game_path}")
    ending = mode_path.read_text(encoding="utf-8-sig").strip()
    print(f"Using game prompt ({mode} mode): {game_path} + {mode_path.name}", flush=True)
    return body + "\n\n" + ending


def build_system_prompt(template, instruction, history_rounds=None):
    """Fill the runtime placeholders of a complete system prompt template."""
    if "<instruction>" not in template:
        raise ValueError("System prompt template is missing the <instruction> placeholder")
    if "<history_rounds>" in template:
        if history_rounds is None:
            raise ValueError("Template contains <history_rounds>, but the server did not report reasoning_history_rounds")
        template = template.replace("<history_rounds>", str(history_rounds))
    return template.replace("<instruction>", instruction)


def run_evaluation(run_loop, argv=None):
    args = parse_args(argv)
    if args.release_inputs:
        from lumine2_client.diagnostics import release_inputs
        release_inputs(args)
        return
    if args.probe:
        from lumine2_client.diagnostics import probe
        probe(args)
        return
    if args.backend == "qmp" and not args.target_ready:
        raise ValueError("Inspect the virtual console, focus the target window and pass --target-ready")
    if args.backend == "qmp" and args.process_name:
        raise ValueError("QMP has manual focus only; --process-name requires a native desktop backend")
    if args.backend == "windows" and sys.platform != "win32":
        raise ValueError("--backend windows requires a Windows desktop")
    if args.backend == "linux" and not sys.platform.startswith("linux"):
        raise ValueError("--backend linux requires a Linux desktop")
    games = list_games()
    select_game(args, games)
    apply_config(args, games)
    planner_config = None
    if args.planner_config:
        from lumine2_client.planner.config import PlannerConfig
        planner_config = PlannerConfig.load(args.planner_config)
        if not os.environ.get('DEEPSEEK_API_KEY') or len(os.environ.get('LUMINE_PLANNER_TOKEN', '')) < 24:
            raise ValueError('Dual-model mode requires DEEPSEEK_API_KEY and LUMINE_PLANNER_TOKEN (>=24 characters); nothing was started')
    print(f"Instruction: {args.instruction}", flush=True)
    print(f"Keys released at batch handoff: {', '.join(sorted(args.handoff_release_keys)) or '(none)'}", flush=True)
    from lumine2_client.model.client import make_model_client
    from lumine2_client.model.inference import set_target_frame_size
    resolved_size = set_target_frame_size(args.frame_size)
    crop_to_window = args.backend == "windows" and not args.no_crop_window
    print(f"Capture: {'game window crop' if crop_to_window else 'full monitor'}; model size: {resolved_size or 'auto (1920x1080 cap)'}", flush=True)
    save_path = args.execution_data_path or (
        Path(os.environ.get("LUMINE_LOG_ROOT", "execution_data")) /
        f"general_game_async_{datetime.now():%Y%m%d_%H%M%S_%f}.jsonl"
    )
    if args.execution_data_path is not None:
        print(f"Additional JSONL export (outside managed retention): {save_path.resolve()}", flush=True)
    print("Stop with Ctrl+C/SIGTERM" + (". Stop before manual control; QMP cannot detect focus changes." if args.backend == "qmp" else " or Ctrl+F12."), flush=True)
    recorder_root = Path(os.environ.get('LUMINE_LOG_ROOT', save_path.parent)) / 'flight'
    print(f"Flight recorder: {recorder_root.resolve()}", flush=True)
    try:
        with RuntimeLog(recorder_root) as runtime:
            args.runtime_log = runtime
            with StopController(desktop_hotkey=args.backend != "qmp") as stop, make_model_client(endpoint=args.model_api_url) as client, ExitStack() as services:
                client.force_action_only = planner_config is not None and planner_config.actor_mode=='instant'
                client.allow_self_thinking = not (planner_config is not None and planner_config.actor_mode=='external')
                client.require_external_thought = planner_config is not None and planner_config.actor_instruction_mode=='thought_prefix'
                runtime.emit('startup_phase', phase='model_config')
                server_config = stop.call(client.check_server_config, log_path=None)
                if planner_config is not None and planner_config.actor_mode in {'adaptive','external'} and not server_config['reasoning']:
                    raise RuntimeError('Adaptive planner actor requires a reasoning-enabled server')
                runtime.emit('server_config', config=server_config)
                prompt = load_prompt(args.game, client.mode)
                from lumine2_client.planner.learning import GOAL_MARKER
                if planner_config is not None: client.timeout = min(client.timeout, planner_config.actor_stall_timeout_seconds)
                system_prompt = build_system_prompt(
                    prompt, ((GOAL_MARKER + ('\n用户总目标：' + args.instruction if planner_config.decision_mode in {'stateful','workspace'} else ''))
                             if planner_config is not None else args.instruction), server_config.get("reasoning_history_rounds"))
                model = InterruptibleModel(client, stop)
                # Reset before the countdown so server setup cannot consume switch time.
                runtime.emit('startup_phase', phase='model_reset')
                model.reset()
                env_options = dict(obs_fps=OBS_FPS, action_fps=ACTION_FPS,
                                   monitor_index=args.monitor_index, stop_event=stop.event)
                game = None
                if args.backend == "linux":
                    from lumine2_client.env.game_env import GeneralGameEnv
                    # Consent/device setup must complete before the switch countdown.
                    game = GeneralGameEnv(process_name=args.process_name, crop_to_window=False, **env_options)
                if args.backend == "qmp":
                    print(f"Virtual console target manually confirmed; starting in {args.start_delay:g}s.", flush=True)
                elif args.process_name:
                    print(f"Model ready; focusing game process {args.process_name} in {args.start_delay:g}s.", flush=True)
                else:
                    print(f"Model ready; switch to the open game within {args.start_delay:g}s.", flush=True)
                try:
                    stop.wait(args.start_delay)
                except BaseException:
                    if game is not None:
                        game.close()
                    raise
                runtime.emit('startup_phase', phase='environment_init', backend=args.backend)
                if args.backend == "qmp":
                    from lumine2_client.env.qmp_env import QMPGameEnv
                    game = QMPGameEnv(qmp_socket=args.qmp_socket, frame_dir=args.frame_dir,
                                      guest_frame_dir=args.guest_frame_dir, target_ready=args.target_ready, diagnostics=runtime,
                                      **env_options)
                elif game is None:
                    from lumine2_client.env.game_env import GeneralGameEnv
                    game = GeneralGameEnv(process_name=args.process_name, crop_to_window=crop_to_window, **env_options)
                game.diagnostics = runtime
                try:
                    if planner_config is not None:
                        import hashlib
                        from lumine2_client.planner.harness import PlannerHarness
                        from lumine2_client.planner.provider import DeepSeekProvider
                        scope_dir = hashlib.sha256(args.planner_scope.encode()).hexdigest()[:16]
                        planner = PlannerHarness(planner_config, recorder_root.parent / 'planner' / scope_dir,
                                  scope=args.planner_scope, goal=args.instruction,
                                  provider=DeepSeekProvider(planner_config, os.environ['DEEPSEEK_API_KEY']),
                                  actor_session_id=runtime.session_id, api_token=os.environ['LUMINE_PLANNER_TOKEN'],
                                  actor_profile={'model': client.model, 'backend': args.backend,
                                                 'server': server_config, 'resolution': args.frame_size},
                                  actor_probe=client.probe_alive,
                                  fault_token=os.environ.get('LUMINE_EVENT_TOKEN'))
                        services.callback(planner.close)
                        args.planner = planner.start()
                        print(f'Planner interface on port {planner.http.server.server_port}; scope {args.planner_scope}.', flush=True)
                    with best_effort_output(args.execution_data_path) as fout:
                        run_loop(game, model, args, fout, system_prompt=system_prompt)
                finally:
                    primary = sys.exc_info()[1]
                    runtime.emit('cleanup_started', phase='environment_close')
                    try:
                        game.close()
                    except BaseException as exc:
                        runtime.emit('cleanup_failed', phase='environment_close', error=exception_details(exc))
                        if primary is None:
                            raise
                    else:
                        runtime.emit('cleanup_finished', phase='environment_close')
    except KeyboardInterrupt:
        print("Stopped. Input cleanup results are recorded in the flight recorder.", flush=True)
