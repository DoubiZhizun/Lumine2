# Dedicated client/ build context; root Dockerfile remains the SM120 server.
ARG UBUNTU_IMAGE=ubuntu:24.04@sha256:9a04f13b3f80ef056361e30868593b1cfd2279fe19e4081cb93a90bf56819d6a
FROM ${UBUNTU_IMAGE}
ARG BUILD_PROXY=""
ARG DEBIAN_FRONTEND=noninteractive
RUN if [ -n "$BUILD_PROXY" ]; then export http_proxy="$BUILD_PROXY" https_proxy="$BUILD_PROXY"; fi; \
    apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/venv \
    && groupadd -g 10001 lumine && useradd -u 10001 -g 10001 -m lumine
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LUMINE_BACKEND=qmp
WORKDIR /app/client
COPY --chown=10001:10001 requirements-linux.lock ./
RUN if [ -n "$BUILD_PROXY" ]; then export http_proxy="$BUILD_PROXY" https_proxy="$BUILD_PROXY"; fi; \
    pip install --no-cache-dir -r requirements-linux.lock
COPY --chown=10001:10001 pyproject.toml README.md LICENSE config.json planner.example.json install.ps1 install.sh run.py ./
COPY --chown=10001:10001 lumine2_client ./lumine2_client
COPY --chown=10001:10001 prompts ./prompts
COPY --chown=10001:10001 tests ./tests
RUN pip install --no-deps --no-build-isolation . && pip check \
    && mkdir -p /logs && chown 10001:10001 /logs && chmod 700 /logs
COPY --chown=10001:10001 --chmod=755 scripts/throughput_probe.py scripts/analyze_throughput.py scripts/qmp_cost_probe.py ./scripts/
USER 10001:10001
STOPSIGNAL SIGTERM
ENTRYPOINT ["python", "-m", "lumine2_client"]
CMD ["--help"]
