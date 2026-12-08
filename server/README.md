<h1 align="center">Lumine2 Server</h1>
<p align="center">Lumine 2 real-time inference engine · SASH context management</p>
<p align="center"><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a></p>
<p align="center"><a href="../README.md">Overview</a> · <a href="#quick-start">Quick start</a> · <a href="docs/INSTALL.md">Installation</a> · <a href="docs/CONFIGURATION.md">Configuration</a> · <a href="../client/README.md">Client</a></p>

Real-time inference and an OpenAI-compatible API for Lumine 2, built on Qwen3.5-9B. **Sliding-And-Sawtooth Hybrid (SASH) inference** maintains episodic and recent history for long-running gameplay.

<a id="deployment"></a>

**Requirements:** Linux / WSL2 · Python 3.13 · CUDA 13.0 / 13.3 · NVIDIA RTX 5090 (SM120) / H100 (SM90); other GPUs are not guaranteed.

<details>
<summary>Deployment: local WSL2 or a separate Linux server</summary>

### Why Does Server Use a Linux Environment?

Server accelerates inference with PyTorch / CUDA, FlashAttention, Triton and custom CUDA extensions. Its current installation workflow targets Linux. Upstream support guides this choice: [Triton's supported platforms](https://github.com/triton-lang/triton#compatibility) list Linux, and [FlashAttention's installation requirements](https://github.com/Dao-AILab/flash-attention#installation-and-features) specify Linux while noting that Windows compilation needs more testing. We therefore recommend a Linux environment for Server and its optimized kernels; native Windows server execution has not been validated.

### One Windows PC: WSL2 Recommended

On an **RTX 5090 Windows laptop or desktop**, the game and Client run directly on Windows, while Server runs in WSL2. [WSL2 (Windows Subsystem for Linux)](https://learn.microsoft.com/en-us/windows/wsl/about) runs a real Linux kernel in a lightweight virtual machine. Installing a distribution such as Ubuntu gives you a Linux terminal on that same Windows PC, without another computer or switching between operating systems.

Server accesses the PC's NVIDIA GPU through [CUDA on WSL](https://docs.nvidia.com/cuda/wsl-user-guide/index.html): install the GPU driver on Windows, and the Linux CUDA Toolkit and server Python environment inside WSL2. Client uses its own Windows Python environment and connects to Server at `http://localhost:8000`.

WSL2 is recommended for compatibility with Linux inference dependencies and access to optimized GPU kernels. Actual performance still depends on the GPU, available VRAM and game workload. On one PC, the game and model share GPU resources; size the context according to the [environment and VRAM notes](docs/INSTALL.md#step-1).

### Windows Client + Linux Server: No WSL2 Needed

If you have a separate Linux GPU host, install and run Server directly on it. The Windows PC runs only the game and Client, connecting through the server's address. **Neither machine needs WSL2 for this setup.** Run the installation guide's Linux commands directly in the server's terminal.

| Deployment | Where Server runs | Client connection URL |
|---|---|---|
| One Windows laptop or desktop | Linux environment in local WSL2 | `http://localhost:8000` |
| Windows PC + Linux GPU host | Linux server; no WSL2 | `http://<server-address>:8000` |

### Docker on RTX 5090

The repository root contains an SM120-only Docker image for CUDA 13.3. Build from the repository root, then mount the checkpoint rather than baking it into the image:

```bash
docker build --platform linux/amd64 -t lumine2-server:5090 .
docker run --rm --gpus all -p 8000:8000 \
  -v /path/to/Lumine2:/models/Lumine2:ro \
  -v lumine2-cache:/app/.install-cache \
  lumine2-server:5090
```

The service always listens on port `8000` inside the container. To expose a different host port, change only the first side of `-p`, for example `-p 18000:8000`. The cache volume preserves compiled kernels across container recreation. See [Docker installation](docs/INSTALL.md#docker).

Follow the [server installation guide](docs/INSTALL.md) for setup commands.

</details>

<table align="center" width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <tr>
    <td width="33%" align="center" valign="top"><p align="center"><sub>01</sub><br><a href="#step-1"><strong>Install&nbsp;Server</strong></a><br><sub>Environment&nbsp;&amp;&nbsp;model</sub></p></td>
    <td width="34%" align="center" valign="top"><p align="center"><sub>02</sub><br><a href="#step-2"><strong>Start&nbsp;Server</strong></a><br><sub>Loading&nbsp;&amp;&nbsp;warmup</sub></p></td>
    <td width="33%" align="center" valign="top"><p align="center"><sub>03</sub><br><a href="#step-3"><strong>Check&nbsp;Server</strong></a><br><sub>Health&nbsp;endpoint</sub></p></td>
  </tr>
</table>

<a id="quick-start"></a>

## 1. Quick Start

<a id="step-1"></a>

### 1.1 Install Server

In the local **WSL2 Ubuntu terminal**, enter the checkout’s `server/` directory and run:

```bash
bash install.sh --model-path /path/to/model
```

Replace the model path with your checkpoint directory, or omit `--model-path` to be prompted. The [model download link](docs/INSTALL.md#step-3) is still pending. Installer stages are **GPU and build tools → CUDA Toolkit → Python and server dependencies → verify and save**, with bilingual progress messages.

Continue after `Server installation complete` appears.

<a id="step-2"></a>

### 1.2 Start Server

In the same terminal, run the following command. It loads the model path saved during installation:

```bash
bash start.sh --idle-reset-secs 3600
```

Wait for `Uvicorn running on ...:8000` and keep this terminal open.

<details>
<summary>Notes: sampling, Reasoning and Instant modes</summary>

Set sampling, mode and window options with startup flags. The examples use defaults; omit any flags you do not need to change. Restart Server to apply changes. Explicit flags override the corresponding environment variables.

- Thought sampling (temperature / top-p): `--reasoning-temperature 1.0`, `--reasoning-top-p 0.95`.
- Action sampling (temperature / top-p): `--action-temperature 1.0`, `--action-top-p 0.99`.

These are the defaults; you can try adjusting temperature and top-p yourself for better results in a particular game.

**Reasoning (default)** allows thinking before acting. `--force-thinking-steps 120` forces a thought on turn 120 if the preceding 119 turns had none. Set it to `-1` to disable periodic forcing; the model can still choose to think.

```bash
bash start.sh --reasoning \
  --reasoning-temperature 1.0 --reasoning-top-p 0.95 \
  --action-temperature 1.0 --action-top-p 0.99 \
  --action-window-frames 120 --reasoning-history-rounds 15 \
  --force-thinking-steps 120 --idle-reset-secs 3600
```

**Instant**: `--no-reasoning` generates actions only; `--action-window-frames 135` retains the latest 135 frames, including the current one.

```bash
bash start.sh --no-reasoning \
  --action-temperature 1.0 --action-top-p 0.99 \
  --action-window-frames 135 --idle-reset-secs 3600
```

The action window limits history frames. Use **Client’s `--max-steps`** for the total test length in either mode. See the [configuration appendix](docs/CONFIGURATION.md#startup-examples) for details.

</details>

<a id="step-3"></a>

### 1.3 Check Server

Open another WSL2 terminal and run:

```bash
curl --fail http://localhost:8000/health
```

**Ready when:** the response contains `"status": "ok"` and `"engine": "sash"`. Follow the [project quick start](../README.md#play) to run Client with Python on Windows and connect to this service.

For later sessions, start Server at **1.2**, then run Client. Press **Ctrl+C** to stop Server. A separate Linux host uses the same installer with its own paths; see [installation](docs/INSTALL.md) for environment setup, storage locations and manual steps.

<a id="architecture"></a>

## 2. Architecture

SASH maintains two timescales of context: **episodic history** holds observation–reasoning–action episodes spanning minutes, while **recent history** holds consecutive observation–action pairs. New reasoning triggers a sawtooth reset of recent history; episodic history is retained in a sliding window.

<table align="center" width="100%" style="display: table; width: 100%; table-layout: fixed;">
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/figures/history_sliding_a_v9.pdf"><img src="docs/figures/history_sliding_a_v9.png" width="100%" alt="Two-level context: protected reasoning episodes above recent observation/action frames, with promotion and sawtooth resets."></a>
      <p align="center"><strong>(a)&nbsp;SASH&nbsp;context&nbsp;window</strong><br><sub>Episodic&nbsp;history&nbsp;+&nbsp;recent&nbsp;history</sub></p>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/figures/history_sliding_b_v9.pdf"><img src="docs/figures/history_sliding_b_v9.png" width="100%" alt="Timeline showing recent frames accumulating, a new thought becoming an episode, and the oldest episode sliding out."></a>
      <p align="center"><strong>(b)&nbsp;History&nbsp;updates</strong><br><sub>Accumulate&nbsp;→&nbsp;reason&nbsp;→&nbsp;compact</sub></p>
    </td>
  </tr>
</table>

<p align="center"><sub>O = observation · R = reasoning · A = action · E = reasoning episode. Click either figure to open its original PDF.</sub></p>

Defaults retain up to **15 reasoning episodes** and **120 recent frames** (24 seconds at 5 Hz). See [architecture and implementation](docs/ARCHITECTURE.md) for complete update rules, action-only mode and kernels.

Checkpoint weights default to InstantTensor 0.2.3 with its unbuffered `Backend.AIO` direct-I/O path. Tensors are consumed in file order from a reusable GPU ring while each source tensor is quantized and assembled before the next view is yielded; no complete BF16 model is staged in host or device memory. `WEIGHT_LOAD_BACKEND=streaming` retains the mmap-backed bounded reader as an explicit comparison or rollback path.

<a id="using-the-server"></a>
<a id="command-line-flags-python--m-sashserver"></a>

## 3. Find the Details

| Your task | Documentation |
|---|---|
| Install, prepare weights, start and verify | [Installation](docs/INSTALL.md) |
| Set up storage locations and check VRAM requirements | [Paths and storage](docs/INSTALL.md#storage) · [Environment and VRAM](docs/INSTALL.md#step-1) |
| Understand SASH, attention kernels and two-GPU execution | [Architecture and implementation](docs/ARCHITECTURE.md) |
| Tune modes, context and startup options | [Configuration](docs/CONFIGURATION.md) · [Command-line arguments](docs/CONFIGURATION.md#command-line) |
| Integrate your own client | [API requests, action parsing and session rules](docs/API.md) |
| Verify GPU kernels, warmup and regression tests | [Developer checks](docs/INSTALL.md#step-5) |

Use [Lumine2 Client](../client/README.md) for game interaction. For a custom integration, send the system prompt and current frame to `POST /v1/chat/completions`; Server maintains history and KV cache.

## 4. Source Map

<details>
<summary>Expand directories and module responsibilities</summary>

```text
server/
├── install.sh           Environment and dependency setup
├── start.sh             Model loading and server startup
├── sash/
│   ├── server.py        HTTP endpoints and sessions
│   ├── engine.py        Inference engine and model execution
│   ├── checkpoint_reader.py  Bounded safetensors indexing and prefetch
│   ├── instant_checkpoint.py Unbuffered InstantTensor AIO/O_DIRECT adapter
│   ├── config.py        Settings and defaults
│   ├── check_install.py Dependency, kernel and warmup checks
│   ├── assets/          Prompts and MTP draft vocabularies
│   ├── protocol/        Action protocol and episodic history
│   ├── kernels/         GPU kernels and two-GPU parallelism
│   └── diagnostics/     Inference diagnostics
├── tests/               Unit, GPU and server tests
└── docs/                Installation, configuration, architecture and API
```

See the full [source map](docs/ARCHITECTURE.md#source-map) and [execution stack](docs/ARCHITECTURE.md#execution) for module responsibilities and execution details.

</details>

## 5. Acknowledgments

Thanks to [FlashInfer](https://github.com/flashinfer-ai/flashinfer) and [NVIDIA CUTLASS / CuTeDSL](https://github.com/NVIDIA/cutlass) for the SM120 FP8 TMA FMHA implementation used here. Vendored locations and attribution are included at the end of [LICENSE](LICENSE).

## 6. License

Original Lumine 2 code and documentation are licensed under the [Apache License 2.0](../LICENSE).

## Optional isolated OCR service (2026-12-08)

OCR runs as a separate non-root process on loopback, with its own Python environment and request slot. `requirements-ocr.txt` pins the CPU environment; `requirements-ocr-gpu.txt` pins CUDA 13 ONNX Runtime without Torch. Never install these into the actor's environment. `WITH_OCR=1` builds the CPU environment; `WITH_OCR=gpu` builds both independent environments for rollback. Default `WITH_OCR=0` leaves OCR out.

**Weights are external data, never image contents.** The build does not run OCR or separately download weights, and explicitly removes the three default ONNX files bundled in the RapidOCR wheel in the same installation layer. Mount prepared weights at `/models/ocr/PP-OCRv6-small` or `/models/ocr/PP-OCRv6-medium`; each contains the matching `PP-OCRv6_det_<size>.onnx` and `PP-OCRv6_rec_<size>.onnx`. A populated read-only model mount works; provisioning/downloads require a separate writable directory. `--model-dir` overrides the external path for temporary development. Model URLs/hashes are fixed by RapidOCR 3.10.1's official manifest and checked when loading.

```bash
# CPU fallback, default listener 127.0.0.1:8001
/opt/venv/bin/python start_ocr.py --python /opt/ocr-venv/bin/python \
  --data-dir /app/.install-cache/ocr-cpu --device cpu
# GPU candidate: test a separate loopback port before taking over 8001
/opt/venv/bin/python start_ocr.py --python /opt/ocr-gpu-venv/bin/python \
  --data-dir /app/.install-cache/ocr-gpu --device cuda --model-size medium --port 8002
```

The helper supports `--model-dir`, `--port`, `--cpu-fallback-port`, `--threads`, `--startup-timeout` and `--stop`. Stop validates the owned PID; starting an existing PID with different settings fails explicitly. GPU launch reuses the image's CUDA/cuDNN libraries via the child environment only, without importing Torch or changing actor packages. Logs, PID and CUDA compilation cache stay under `--data-dir`; model weights do not default there. After container restart the service must be started manually.

GPU mode verifies both detection/recognition sessions have CUDA as their primary provider and disables silent runtime fallback. It uses PP-OCRv6 medium, at most 1280-pixel detection long edge, one recognition crop per batch, two ONNX compute threads, a 1 GiB arena per model session, heuristic cuDNN selection and restricted workspace. Recognition pads background to seven bounded widths (320–4096), preserving text pixels; those shapes and the 1280×720 detector are warmed before readiness. The arena limits are **not** limits on total VRAM or compute, and single-GPU scheduling is not hard isolation. Before detection and each recognition crop, a best-effort health gate waits for the actor to be idle. If the actor remains busy or its health is unavailable, the frame is deferred with 429. Health checks and CUDA launches are not atomic, so this is admission control rather than preemption. Benchmark actor tail latency before switching defaults; keep CPU available for rollback.

GPU requests are limited to one concurrent request and a one-second start interval (up to 50ms early arrival is delayed off-GPU); excess requests receive 429 without queueing. With `--cpu-fallback-port`, a deferred frame is sent to the separate CPU endpoint (800ms socket timeout), preserving frame identity. Keep CPU on 8003 and GPU on the existing 8001 client interface; this fallback yields recognition quality for actor priority on those frames. GPU runtime errors other than admission deferral remain explicit errors. CPU defaults to one slot without a rate interval and four ONNX compute threads. These thread settings are not total process-thread or CPU-core limits. `/v1/ocr` accepts bounded base64 images/frame identity and returns text/confidence/normalized boxes. There is no URL fetch or arbitrary file input. Access logs exclude screenshots and text. Use SSH forwarding; no new Docker/LAN port mapping is needed.

The model server reports `thinking_schedule=native_only_v1`: external prefills still create SASH episodes, while only native actor thoughts reset the forced-thinking interval. This serving change requires a normal container restart after a development source update.
