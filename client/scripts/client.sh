#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
command=${1:-help}
if [[ "$command" != logs ]]; then
  : "${LUMINE_DEPLOY_ENV:?Set LUMINE_DEPLOY_ENV to the private Compose path configuration}"
fi
compose=(docker compose --env-file "${LUMINE_DEPLOY_ENV:-}" -f "$here/compose.linux.yaml")
if (($#)); then shift; fi
case "$command" in
  build) "${compose[@]}" build "$@" ;;
  start) "${compose[@]}" run -d --no-deps --name lumine-client --service-ports client "$@" ;;
  start-planner)
    : "${LUMINE_PLANNER_CONFIG:?Set the private planner JSON path}"
    : "${LUMINE_PLANNER_SCOPE:?Set a stable game/account/save scope}"
    # Still requires explicit --target-ready from the operator. No VM management.
    compose+=(-f "$here/compose.planner.yaml")
    "${compose[@]}" run -d --no-deps --name lumine-client --service-ports client \
      --planner-config /run/planner/config.json --planner-scope "$LUMINE_PLANNER_SCOPE" "$@"
    ;;
  probe) "${compose[@]}" run --rm --no-deps client --probe "$@" ;;
  release) "${compose[@]}" run --rm --no-deps client --release-inputs "$@" ;;
  stop)
    # SIGTERM drains the action worker and releases inputs. Never touch QEMU.
    docker stop -t 30 lumine-client
    ;;
  remove)
    state=$(docker inspect --format '{{.State.Running}}' lumine-client)
    [[ "$state" == false ]] || { echo 'Stop the client first.' >&2; exit 1; }
    docker rm lumine-client
    ;;
  test) "${compose[@]}" run --rm --no-deps --entrypoint python client -m unittest discover -s tests -v ;;
  logs)
    # No VM/model/config mounts; works while the actual client is stopped.
    docker run --rm --network none --read-only --cap-drop ALL \
      --security-opt no-new-privileges --memory 256m --cpus 1 \
      --mount type=volume,source=lumine-client-logs,target=/logs \
      --entrypoint python lumine2-client:phase1 -m lumine2_client.runtime_log --table "${1:-summary}"
    ;;
  *) echo 'Usage: client.sh {build|start [client options]|start-planner [client options]|probe|release|stop|remove|test|logs [summary|events|actions|steps]}'; exit 2 ;;
esac
