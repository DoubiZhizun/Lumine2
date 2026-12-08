# RTX 5090 / SM120 only. The build stage compiles architecture-specific CUDA
# dependencies once; the runtime stage does not ship nvcc or the CUDA SDK.
ARG CUDA_VERSION=13.3.0
ARG UBUNTU_VERSION=ubuntu22.04
ARG PROTOCOL_TEST_IMAGE=python:3.14-slim@sha256:32a61bfe58712831edfb4e913c8a13a7a1cc2919e7e12b1d9cecec936979ab53

# Fast protocol/serving-logic smoke without CUDA, torch, a GPU or model weights.
# docker build --target protocol-test -t lumine2-server:protocol-test .
FROM ${PROTOCOL_TEST_IMAGE} AS protocol-test
WORKDIR /app/server
COPY server/sash ./sash
COPY server/strip_ocr_weights.py ./
COPY server/tests/__init__.py server/tests/test_external_thought.py server/tests/test_thought_format.py server/tests/test_ocr_service.py server/tests/test_strip_ocr_weights.py ./tests/
ENV PYTHONDONTWRITEBYTECODE=1
RUN python -m unittest tests.test_external_thought tests.test_thought_format tests.test_ocr_service tests.test_strip_ocr_weights -v

FROM nvidia/cuda:${CUDA_VERSION}-devel-${UBUNTU_VERSION} AS builder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG PYTHON_VERSION=3.13
ARG UV_VERSION=0.13.12
ARG MAX_JOBS=2
# Optional build-only proxy, for example:
# --build-arg BUILD_PROXY=socks5h://host.docker.internal:1080
ARG BUILD_PROXY=""
ARG BUILD_NO_PROXY="localhost,127.0.0.1"

ENV DEBIAN_FRONTEND=noninteractive \
    CUDA_HOME=/usr/local/cuda \
    PATH=/opt/venv/bin:/usr/local/cuda/bin:${PATH} \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_MANAGED_PYTHON=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_NO_CACHE=1 \
    UV_CONCURRENT_DOWNLOADS=4 \
    CMAKE_BUILD_PARALLEL_LEVEL=${MAX_JOBS} \
    TORCH_CUDA_ARCH_LIST=12.0 \
    CUDAARCHS=120 \
    FLASH_ATTN_CUDA_ARCHS=120 \
    MAX_JOBS=${MAX_JOBS}

RUN if [ -n "${BUILD_PROXY}" ]; then \
        export HTTP_PROXY="${BUILD_PROXY}" \
               HTTPS_PROXY="${BUILD_PROXY}" \
               ALL_PROXY="${BUILD_PROXY}" \
               http_proxy="${BUILD_PROXY}" \
               https_proxy="${BUILD_PROXY}" \
               all_proxy="${BUILD_PROXY}" \
               NO_PROXY="${BUILD_NO_PROXY}" \
               no_proxy="${BUILD_NO_PROXY}"; \
    fi; \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        curl \
        git \
        libaio1 \
        pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Install a self-contained Python 3.13 because Ubuntu 22.04 does not ship it.
RUN if [ -n "${BUILD_PROXY}" ]; then \
        export HTTP_PROXY="${BUILD_PROXY}" \
               HTTPS_PROXY="${BUILD_PROXY}" \
               ALL_PROXY="${BUILD_PROXY}" \
               http_proxy="${BUILD_PROXY}" \
               https_proxy="${BUILD_PROXY}" \
               all_proxy="${BUILD_PROXY}" \
               NO_PROXY="${BUILD_NO_PROXY}" \
               no_proxy="${BUILD_NO_PROXY}"; \
    fi; \
    curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" \
        | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh \
    && uv python install "${PYTHON_VERSION}" \
    && uv venv --python "${PYTHON_VERSION}" --seed /opt/venv \
    && python -c 'import sys; assert sys.version_info[:2] == (3, 13), sys.version'

WORKDIR /app/server

COPY server/pyproject.toml server/README.md server/LICENSE ./
COPY server/sash ./sash
COPY server/install.sh server/start.sh ./

# Build flash-attn/causal-conv1d and the project against SM120 only.
RUN if [ -n "${BUILD_PROXY}" ]; then \
        export HTTP_PROXY="${BUILD_PROXY}" \
               HTTPS_PROXY="${BUILD_PROXY}" \
               ALL_PROXY="${BUILD_PROXY}" \
               http_proxy="${BUILD_PROXY}" \
               https_proxy="${BUILD_PROXY}" \
               all_proxy="${BUILD_PROXY}" \
               NO_PROXY="${BUILD_NO_PROXY}" \
               no_proxy="${BUILD_NO_PROXY}"; \
    fi; \
    uv pip install --python /opt/venv/bin/python \
        --upgrade pip setuptools wheel packaging ninja \
    && uv pip install --python /opt/venv/bin/python \
        torch==2.12.0 torchvision==0.27.0 \
        --index-url https://download.pytorch.org/whl/cu130 \
    && uv pip install --python /opt/venv/bin/python \
        --no-build-isolation -e . \
    && uv pip check --python /opt/venv/bin/python

RUN ATTENTION_BACKEND=fa2 python -m sash.check_install --imports-only

# The protocol extension must be present in the installed package. This check
# imports no GPU engine and does not load weights.
RUN python -c 'from sash.protocol.external_thought import PROTOCOL_VERSION, parse_external_thought; assert PROTOCOL_VERSION == "external_thought_v1"; assert parse_external_thought({"external_thought": {"id": "build", "text": "Follow the latest instruction"}}, reasoning=True, action_only=False)["id"] == "build"'
RUN python -c 'from sash.protocol.action_only import parse_allow_self_thinking; assert parse_allow_self_thinking({}) is True; assert parse_allow_self_thinking({"allow_self_thinking": False}) is False'

# phase_segmented_sort is loaded through torch.utils.cpp_extension. Compile it
# now so the runtime can load the cached .so without nvcc or a C++ toolchain.
RUN mkdir -p /opt/torch-extensions \
    && TORCH_EXTENSIONS_DIR=/opt/torch-extensions python -c \
        'from sash.kernels.phase_segmented_sort import prepare_segmented_sort; prepare_segmented_sort()'


# Optional CPU logic checks using the same installed server as the runtime.
# Tests are copied only into this target, never into builder/runtime.
FROM builder AS test
COPY server/tests ./tests
RUN env -u MODEL_PATH python -m unittest tests.test_external_thought tests.test_thought_format tests.test_server_endpoints tests.test_reasoning_cache -v


FROM nvidia/cuda:${CUDA_VERSION}-runtime-${UBUNTU_VERSION} AS runtime

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG APP_UID=10001
ARG APP_GID=10001
ARG WITH_OCR=0
ARG BUILD_PROXY=""
ARG BUILD_NO_PROXY="localhost,127.0.0.1"

ENV DEBIAN_FRONTEND=noninteractive

RUN if [ -n "${BUILD_PROXY}" ]; then \
        export HTTP_PROXY="${BUILD_PROXY}" \
               HTTPS_PROXY="${BUILD_PROXY}" \
               ALL_PROXY="${BUILD_PROXY}" \
               http_proxy="${BUILD_PROXY}" \
               https_proxy="${BUILD_PROXY}" \
               all_proxy="${BUILD_PROXY}" \
               NO_PROXY="${BUILD_NO_PROXY}" \
               no_proxy="${BUILD_NO_PROXY}"; \
    fi; \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        libgomp1 \
        libaio1 \
        libnuma1 \
        libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid "${APP_GID}" lumine \
    && useradd --uid "${APP_UID}" --gid lumine --create-home --shell /bin/bash lumine

ENV PATH=/opt/venv/bin:${PATH} \
    VIRTUAL_ENV=/opt/venv \
    CUDA_HOME=/usr/local/cuda \
    CC=/usr/bin/gcc \
    CXX=/usr/bin/g++ \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TORCH_CUDA_ARCH_LIST=12.0 \
    CUDAARCHS=120 \
    CUTE_DSL_ARCH=sm_120a \
    ATTENTION_BACKEND=fa2 \
    WEIGHT_LOAD_BACKEND=instanttensor \
    INSTANTTENSOR_CACHE_BUFFER=0 \
    TP_SIZE=1 \
    MODEL_PATH=/models/Lumine2 \
    XDG_CACHE_HOME=/app/.install-cache/xdg \
    HF_HOME=/app/.install-cache/huggingface \
    TORCH_EXTENSIONS_DIR=/opt/torch-extensions \
    TRITON_CACHE_DIR=/app/.install-cache/triton \
    CUDA_CACHE_PATH=/app/.install-cache/cuda \
    TMPDIR=/app/.install-cache/tmp

COPY --from=builder /opt/python /opt/python
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder --chown=lumine:lumine /opt/torch-extensions /opt/torch-extensions
COPY --from=builder --chown=lumine:lumine /app/server /app/server
COPY server/requirements-ocr.txt /app/server/requirements-ocr.txt
COPY server/requirements-ocr-gpu.txt /app/server/requirements-ocr-gpu.txt
COPY server/strip_ocr_weights.py /app/server/strip_ocr_weights.py
COPY --chown=lumine:lumine server/start_ocr.py /app/server/start_ocr.py

# Optional OCR environments stay separate from the actor's CUDA/PyTorch.
# Invoke /opt/ocr-venv/bin/python -m sash.ocr_service on container loopback.
RUN if [[ "${WITH_OCR}" == 1 || "${WITH_OCR}" == gpu ]]; then \
        /opt/venv/bin/python -m venv /opt/ocr-venv \
        && /opt/ocr-venv/bin/python -m pip install --no-cache-dir -r /app/server/requirements-ocr.txt \
        && /opt/ocr-venv/bin/python /app/server/strip_ocr_weights.py \
        && /opt/ocr-venv/bin/python -m pip check; \
    fi \
    && if [[ "${WITH_OCR}" == gpu ]]; then \
        /opt/venv/bin/python -m venv /opt/ocr-gpu-venv \
        && /opt/ocr-gpu-venv/bin/python -m pip install --no-cache-dir -r /app/server/requirements-ocr-gpu.txt \
        && /opt/ocr-gpu-venv/bin/python /app/server/strip_ocr_weights.py \
        && /opt/ocr-gpu-venv/bin/python -m pip check; \
    fi

RUN sed -i 's/\r$//' /app/server/start.sh /app/server/install.sh \
    && chmod +x /app/server/start.sh \
    && mkdir -p \
        /app/.install-cache/xdg \
        /app/.install-cache/huggingface \
        /app/.install-cache/triton \
        /app/.install-cache/cuda \
        /app/.install-cache/tmp \
        /models \
    && chown -R lumine:lumine /app /models

USER lumine
WORKDIR /app/server

STOPSIGNAL SIGTERM
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=20m --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5)"

ENTRYPOINT ["/bin/bash", "/app/server/start.sh"]
CMD ["--idle-reset-secs", "3600"]
