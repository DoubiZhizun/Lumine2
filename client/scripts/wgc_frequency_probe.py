#!/usr/bin/env python3
"""Standalone Windows WGC delivery benchmark; no screenshots or input events.

Default mode reproduces the client's BGR conversion and latest-frame copy.
The light mode still includes the capture library's native GPU readback.
Only numeric timings and display/software metadata are written to JSON.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import statistics
import sys
import threading
import time


def summary(values):
    values = sorted(values)
    if not values:
        return {"count": 0}
    def percentile(p):
        position = (len(values) - 1) * p
        index = int(position)
        return values[index] + (values[min(index + 1, len(values) - 1)] - values[index]) * (position - index)
    return {"count": len(values), "mean": statistics.mean(values),
            "p50": statistics.median(values), "p95": percentile(.95),
            "p99": percentile(.99), "max": max(values)}


def frequency(timestamps, start_ns, end_ns):
    stamps = [value for value in timestamps if start_ns <= value < end_ns]
    duration = max(0, end_ns - start_ns) / 1e9
    gaps = [(b - a) / 1e6 for a, b in zip(stamps, stamps[1:])]
    counts = [0] * math.ceil(duration)
    for value in stamps:
        counts[min(int((value - start_ns) / 1e9), len(counts) - 1)] += 1
    return {"frames": len(stamps), "window_fps": len(stamps) / duration if duration else 0,
            "interarrival_fps": ((len(stamps) - 1) * 1e9 / (stamps[-1] - stamps[0])
                                 if len(stamps) > 1 and stamps[-1] > stamps[0] else None),
            "gap_ms": summary(gaps), "frames_by_second": counts,
            "last_bucket_seconds": duration - math.floor(duration) if duration % 1 else 1}


def display_info(win32api, win32con):
    outputs = []
    for handle, _, bounds in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(handle)
        device = info["Device"]
        item = {"device": device, "bounds": list(bounds),
                "primary": bool(info["Flags"] & 1)}
        try:
            mode = win32api.EnumDisplaySettings(device, win32con.ENUM_CURRENT_SETTINGS)
            item.update(width=mode.PelsWidth, height=mode.PelsHeight,
                        refresh_hz_reported=mode.DisplayFrequency)
        except Exception as exc:
            item["mode_error"] = str(exc)
        outputs.append(item)
    return outputs


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seconds", type=float, default=30, help="Measured duration, 1..300 seconds")
    p.add_argument("--delay", type=float, default=8, help="Seconds to switch to the game before capture")
    p.add_argument("--warmup", type=float, default=3, help="Warmup after capture starts, excluded from results")
    p.add_argument("--monitor", type=int, default=1, help="windows-capture monitor index, starting at 1")
    p.add_argument("--mode", choices=("client", "light"), default="client",
                   help="client: BGR + latest cache copy; light: callback only after native readback")
    p.add_argument("--min-interval-ms", type=int, default=None,
                   help="Optional WGC minimum update interval; omitted preserves Windows default")
    p.add_argument("--label", default="", help="Your game FPS/vsync/refresh settings, e.g. game60-vsync-off")
    p.add_argument("--output", type=Path, help="New JSON path; existing files are never overwritten")
    return p


def run(args):
    if sys.platform != "win32":
        raise RuntimeError("Run this script in the interactive Windows desktop, not WSL/Linux.")
    import ctypes
    import win32api
    import win32con
    import win32gui
    import win32process
    from windows_capture import WindowsCapture

    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    output = args.output or Path(__file__).resolve().with_name(
        "wgc-result-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    output = output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    started_utc = datetime.now(timezone.utc).isoformat()
    displays = display_info(win32api, win32con)
    options = {"cursor_capture": True, "monitor_index": args.monitor}
    if args.min_interval_ms is not None:
        options["minimum_update_interval"] = args.min_interval_ms
    capture = WindowsCapture(**options)
    lock = threading.Lock()
    closed = threading.Event()
    latest = None
    frame_id = 0
    rows = []
    errors = []
    shapes = Counter()
    foreground = Counter()
    window = None
    first_frame_ns = None
    control = None
    read_ms = []
    measured_start = measured_end = None
    status = "completed"

    @capture.event
    def on_frame_arrived(frame, internal_control):
        nonlocal latest, frame_id, first_frame_ns
        arrived = time.perf_counter_ns()
        interval = window
        if first_frame_ns is None:
            first_frame_ns = arrived
        try:
            if args.mode == "client":
                # Match GeneralGameEnv._store_frame: copy outside the lock,
                # then atomically replace the newest frame. Never save pixels.
                snapshot = frame.convert_to_bgr().frame_buffer.copy()
                with lock:
                    latest = snapshot
                    frame_id += 1
            ready = time.perf_counter_ns()
            if interval is not None and interval[0] <= arrived < interval[1]:
                rows.append((arrived, ready))
                shapes[(int(frame.width), int(frame.height))] += 1
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
            internal_control.stop()

    @capture.event
    def on_closed():
        closed.set()

    print(f"Mode={args.mode}; monitor={args.monitor}; interval={args.min_interval_ms!r} ms")
    print("Switch to the game now; keep it foreground and keep its picture updating.")
    print(f"Delay {args.delay:g}s, warmup {args.warmup:g}s, measurement {args.seconds:g}s.", flush=True)
    capture_started = None
    try:
        time.sleep(args.delay)
        capture_started = time.perf_counter_ns()
        control = capture.start_free_threaded()
        warmup_end = time.perf_counter() + args.warmup
        while time.perf_counter() < warmup_end:
            if errors or closed.is_set() or control.is_finished():
                raise RuntimeError("Capture ended during warmup: " + "; ".join(errors))
            time.sleep(.01)
        measured_start = time.perf_counter_ns()
        measured_end = measured_start + round(args.seconds * 1e9)
        window = (measured_start, measured_end)
        next_read = measured_start
        next_report = measured_start + 1_000_000_000
        reported_count = 0
        last_report = measured_start
        while time.perf_counter_ns() < measured_end:
            now = time.perf_counter_ns()
            if errors or closed.is_set() or control.is_finished():
                raise RuntimeError("Capture ended early: " + "; ".join(errors))
            if now >= next_read:
                next_read = now + 200_000_000
                hwnd = win32gui.GetForegroundWindow()
                pid = win32process.GetWindowThreadProcessId(hwnd)[1] if hwnd else 0
                foreground[pid] += 1
                if args.mode == "client":
                    began = time.perf_counter_ns()
                    with lock:
                        observation = latest.copy() if latest is not None else None
                    read_ms.append((time.perf_counter_ns() - began) / 1e6)
                    del observation
            if now >= next_report:
                count = len(rows)
                rate = (count - reported_count) * 1e9 / (now - last_report)
                print(f"{(now-measured_start)/1e9:5.1f}s  callbacks/s={rate:7.2f}", flush=True)
                reported_count, last_report = count, now
                next_report = now + 1_000_000_000
            time.sleep(.005)
    except KeyboardInterrupt:
        status = "interrupted"
        if measured_start is not None:
            measured_end = min(measured_end, time.perf_counter_ns())
    except Exception as exc:
        status = "error"
        errors.append(f"{type(exc).__name__}: {exc}")
        if measured_start is not None:
            measured_end = min(measured_end, time.perf_counter_ns())
    finally:
        window = None
        if control is not None:
            try:
                control.stop()
            except Exception as exc:
                errors.append(f"Capture shutdown: {type(exc).__name__}: {exc}")
                status = "error"
        latest = None

    start = measured_start or 0
    end = measured_end or start
    measured_rows = [(a, b) for a, b in rows if start <= a < end]
    if not measured_rows and status == "completed":
        errors.append("No frames arrived; check the selected monitor and keep the scene updating.")
        status = "error"
    result = {
        "status": status, "errors": errors, "label": args.label,
        "started_utc": started_utc, "python": platform.python_version(),
        "windows": platform.platform(),
        "windows_capture": importlib.metadata.version("windows-capture"),
        "numpy": importlib.metadata.version("numpy"),
        "mode": args.mode, "monitor_index": args.monitor,
        "minimum_update_interval_ms": args.min_interval_ms,
        "cursor_capture": True, "reported_displays": displays,
        "frame_sizes": [{"width": w, "height": h, "frames": n} for (w, h), n in shapes.items()],
        "duration_seconds": (end - start) / 1e9,
        "callback_delivery": frequency([a for a, _ in measured_rows], start, end),
        "callback_to_bgr_cache_ms": summary([(b-a)/1e6 for a, b in measured_rows]) if args.mode == "client" else None,
        "cache_ready_delivery": frequency([b for _, b in measured_rows], start, end) if args.mode == "client" else None,
        "cache_read_ms_at_5hz": summary(read_ms) if args.mode == "client" else None,
        "foreground_pid_samples": dict(foreground),
        "startup_first_callback_ms": ((first_frame_ns - capture_started) / 1e6
                                      if first_frame_ns is not None and capture_started is not None else None),
        "notes": ["Counts WGC Python callback deliveries, not guaranteed distinct game frames.",
                  "Native GPU readback occurs before this Python callback, including in light mode.",
                  "No screenshots, input injection, model calls or source-timestamp latency estimates.",
                  "Frequency alone does not measure input-to-visible-image latency.",
                  "Reported display enumeration is metadata, not a guarantee of library monitor-index ordering."]}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    delivery = result["callback_delivery"]
    gaps = delivery["gap_ms"]
    print(f"\nStatus: {status}; WGC callbacks: {delivery['frames']}; rate: {delivery['window_fps']:.2f}/s")
    if gaps["count"]:
        print(f"Callback gaps ms: p50={gaps['p50']:.3f}, p95={gaps['p95']:.3f}, max={gaps['max']:.3f}")
    if args.mode == "client" and measured_rows:
        cost = result["callback_to_bgr_cache_ms"]
        print(f"BGR/cache cost ms: p50={cost['p50']:.3f}, p95={cost['p95']:.3f}")
    print(f"Numeric report: {output}")
    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    return 0 if status == "completed" else (130 if status == "interrupted" else 1)


def main():
    p = parser()
    args = p.parse_args()
    if not math.isfinite(args.seconds) or not 1 <= args.seconds <= 300:
        p.error("--seconds must be between 1 and 300")
    if any(not math.isfinite(v) or not 0 <= v <= 120 for v in [args.delay, args.warmup]):
        p.error("--delay and --warmup must be between 0 and 120")
    if args.monitor < 1 or (args.min_interval_ms is not None and args.min_interval_ms < 0):
        p.error("--monitor must be >=1 and --min-interval-ms must be >=0")
    try:
        return run(args)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
