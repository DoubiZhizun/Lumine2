# Upstream feature branch

This branch starts at `ff7a377` (server Dockerfile, bounded checkpoint streaming and InstantTensor), then merges the full official `9c0ab7e` snapshot. It provides the original native-client route alongside the preserved early server loaders. The separate `main` branch continues to host the later QMP, DeepSeek and OCR integration.

## Included upstream changes

| Area | Included features and fixes |
| --- | --- |
| NVIDIA / portable execution | Ada SM89 / RTX 40 support, GQA-packed paged-FP8 prefill, portable Triton/SDPA attention, causal-convolution fallback, FP8 backend probes and safe defaults |
| AMD | ROCm/RDNA3 support and setup, BF16/W8A16 fallback where FP8 matrix multiplication is unavailable, chunked large-weight FP8 quantization and related guards |
| Multi-GPU | TP2 mapped host SHM transport when CUDA P2P is unavailable, automatic transport selection, strict fencing defaults, ViT sharding/fallback fixes, SM120 unified graph guards and child-process cleanup |
| Native Windows server | Dependency/toolchain markers, PowerShell installation and launch scripts, isolated cache setup and lazy safetensors loading |
| Server diagnostics | Cached GPU name, UUID, logical index and available PCI identity in health/startup reports |
| Client endpoint | Per-run endpoint selection, consistent proxy mounts/authentication for sibling routes, normalization and refusal to follow redirects |
| Client control | Opt-in adaptive key continuity, Windows crop/frame-size and no-upscale behavior, opt-in physical mouse takeover |
| Linux desktop client | Experimental X11/Wayland capture, portal/PipeWire integration, uinput, focus tracking and recovery, pointer confinement and reviewed capture fixes |
| Packaging / maintenance | Explicit prompt subpackages, installation/launch checks, documentation and regression coverage |

BF16 KV cache support already existed at the common base `149cc3e`; it remains available. These changes do not add the later custom planner or game-progress guarantees.

## Embedding stays on the GPU

The optional CPU embedding offload and its graph follow-up (`6101ce8`, `f156315`) are reversed by `972cae3` before the merge. Complete upstream history is retained, but the final source has no CPU embedding implementation or setting. TP2 shared-memory communication remains: it is a separate transport feature, not embedding offload.

## Docker and loading policy

The root Dockerfile is unchanged from `ff7a377`, remains RTX 5090 / SM120 only, and explicitly uses `WEIGHT_LOAD_BACKEND=instanttensor`. Other supported platform paths use their upstream native installers.

For native installation, `WEIGHT_LOAD_BACKEND=auto` selects InstantTensor AIO on Linux CUDA and the upstream lazy safetensors path on native Windows/ROCm. The original bounded `streaming` path remains selectable. An explicitly selected backend never silently falls back after an error. All three paths keep the final embedding on the model device.

Validation results are recorded in [CHANGELOG.md](CHANGELOG.md). Hardware-specific GPU, Windows, ROCm and TP2 checks require their corresponding environments; a source merge alone does not establish hardware or gameplay performance.
