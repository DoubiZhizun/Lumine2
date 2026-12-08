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
docker run --rm --gpus all --stop-timeout 45 \
  -p 127.0.0.1:8000:8000 -p 127.0.0.1:8001:8001 \
  -v /path/to/Lumine2:/models/Lumine2:ro \
  -v /path/to/ocr:/models/ocr/PP-OCRv6-medium \
  -v lumine2-cache:/app/.install-cache \
  lumine2-server:5090
```

The default image starts the model server (8000) and GPU OCR (8001) together, with no CPU fallback. `/path/to/ocr` may be an empty directory writable by container UID/GID 10001:10001; RapidOCR downloads its models on first use and reuses them thereafter, using its normal downloader/cache behavior. Alternatively copy `PP-OCRv6_det_medium.onnx` and `PP-OCRv6_rec_medium.onnx`; a populated directory can be mounted `:ro`. The character dictionary is embedded, so no other OCR weights or separate dictionary are required. Examples bind host loopback; select a trusted binding for remote access.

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

## GPU OCR in the server image (2026-12-08)

A plain `docker build -t lumine2-server:5090 .` now includes an isolated CUDA 13 OCR environment, with pinned RapidOCR 3.10.1 and ONNX Runtime GPU 1.32.0. It does not install a second CPU OCR environment. `WITH_OCR=gpu` is the default; `--build-arg WITH_OCR=0` builds the legacy server-only image. `OCR_ENABLED=0` disables OCR at runtime when explicitly needed.

**Weights are external data, never image contents.** The build does not start OCR or download its weights. It removes the default ONNX files bundled inside the RapidOCR wheel in the same installation layer, and `.dockerignore` excludes ONNX and checkpoint files. The default external directory is `/models/ocr/PP-OCRv6-medium`; copy exactly:

```text
PP-OCRv6_det_medium.onnx
PP-OCRv6_rec_medium.onnx
```

An empty writable directory is also supported. RapidOCR uses its original model downloader and cache handling to populate this external directory; later launches reuse the files. A populated directory may be mounted read-only. The recognizer embeds its character dictionary; classification is disabled, so no third weight file or separate dictionary is needed.

The container entrypoint starts the normal `start.sh` server, waits for its health, then starts GPU OCR and warms it. Docker health requires both services. SIGTERM/SIGINT stop and reap both child processes; an unexpected service exit stops its peer and fails the container. Use `--stop-timeout 45` to allow the default 30-second graceful cleanup. Native `bash start.sh` installs retain their server-only behavior.

| Setting | Default | Purpose |
| --- | --- | --- |
| OCR_ENABLED | gpu | Set 0 only for an explicit server-only launch |
| OCR_MODEL_DIR | /models/ocr/PP-OCRv6-medium | External directory; writable on first download, optionally read-only once populated |
| OCR_PYTHON | /opt/ocr-gpu-venv/bin/python | Isolated GPU environment |
| OCR_HOST / OCR_PORT | 0.0.0.0 / 8001 | Container listener, published only as requested by Docker |
| OCR_DATA_DIR | /app/.install-cache/ocr-gpu | Writable CUDA cache, separate from weights |
| SERVER_STARTUP_TIMEOUT / OCR_STARTUP_TIMEOUT | 1200 / 120 seconds | Bounded startup waits |
| CONTAINER_STOP_TIMEOUT | 30 seconds | Grace period before terminating remaining children |

GPU mode verifies CUDA is the primary provider for detection and recognition. OCR admits one request at a time and at most one start per second. Before detection and each recognition crop it waits briefly for the actor to be idle; when its budget is exhausted, it returns 429 and the client continues with later frames. It never sends a frame to CPU. The arena limits and admission checks reduce contention; they are not hard GPU isolation.

For non-Docker development, `start_ocr.py` still owns its explicit PID/data directory. It is not needed to launch either service in the packaged image. OCR has no authentication, like the model server: publish only on a trusted network or use host-loopback bindings and SSH forwarding.

The model server reports `thinking_schedule=native_only_v1`: external prefills still create SASH episodes, while only native actor thoughts reset the forced-thinking interval. This serving change requires a normal container restart after a development source update.
