# Branch changelog

## 2026-12-08 — Upstream features without CPU embedding offload

- Created `codex/upstream-features-no-embed-offload` from `ff7a377922ff1f8510bcc21fb90b88a098ffe0e5`, the early server Dockerfile / bounded streaming / InstantTensor commit. Merged official `9c0ab7e` through `972cae3`, which reverses the optional CPU embedding implementation and its graph follow-up before merging. Full upstream ancestry is retained; the final embedding remains on the GPU.
- Included the official server, native client, platform, TP2 and packaging updates listed in [UPSTREAM_FEATURES.md](UPSTREAM_FEATURES.md). Preserved the original root Dockerfile byte for byte: RTX 5090 / SM120, CUDA 13.3, explicit InstantTensor AIO. Later custom QMP, DeepSeek and OCR integration remains on `main`.
- Kept the original InstantTensor and bounded streaming assembly paths. Added the official lazy safetensors loader unchanged apart from its name and backend log. Native auto selection uses InstantTensor on Linux CUDA and lazy safetensors on Windows/ROCm; explicit backend failures never trigger a fallback. InstantTensor is a Linux-only dependency.
- Added backend selection, dispatch/cleanup and failure tests. Updated the existing mocked installation fixture to advertise its simulated libaio dependency and verify early failure when it is missing.

Validation:

- Server: **250 tests, 187 passed / 63 skipped**, in an isolated, network-disabled CPU-only container (Python 3.14, CPU PyTorch 2.12, Transformers 5.14.1, Triton 3.7). Skips require GPU or native platform facilities. The test UID lacks a passwd entry, so `TORCHINDUCTOR_CACHE_DIR=/tmp/torchinductor` and `TRITON_CACHE_DIR=/tmp/triton` are explicit; PyTorch Dynamo and `AutoProcessor` are imported before unittest discovery. The earlier import failures and missing libaio fixture were diagnosed before this final passing run.
- Client: **119 tests, 95 passed / 24 skipped**, using the existing client test image with this branch mounted read-only. Skips require Windows timing/PowerShell, GStreamer, portal or Xvfb facilities.
- Static comparison: all official kernel files and client implementation files match the filtered upstream snapshot; original InstantTensor/streaming assembly helper bodies match `ff7a377`; the official lazy loader matches its upstream body. No CPU embedding implementation or setting remains. Root Dockerfile matches `ff7a377` exactly.
- Full CUDA image build, real 5090 model loading, native Windows/ROCm/SM89 and dual-GPU execution were **not** tested for this branch. No deployment or gameplay improvement is claimed. CPU test image and raw logs are local development artifacts, not production dependencies.

Rollback: use `ff7a377` for the original Docker/InstantTensor tree. This branch does not replace or merge into the running `main` line; switching it requires an explicit checkout/build/deploy.
