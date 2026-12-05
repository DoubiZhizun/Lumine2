#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
: "${LUMINE_DEPLOY_ENV:?Set LUMINE_DEPLOY_ENV to the private Compose path configuration}"
compose=(docker compose --env-file "$LUMINE_DEPLOY_ENV" -f "$here/compose.linux.yaml")
command=${1:-help}
if (($#)); then shift; fi
case "$command" in
  build) "${compose[@]}" build "$@" ;;
  start) "${compose[@]}" run -d --no-deps --name lumine-client --service-ports client "$@" ;;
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
  *) echo 'Usage: client.sh {build|start [client options]|probe|release|stop|remove|test}'; exit 2 ;;
esac
