#!/usr/bin/env bash
# Run the suite in a container that can reach the service only over the network.
# Usage: runner/run.sh <handoff-dir> [--network lt-edge] [--target local-docker] [-- pytest args]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
[[ $# -ge 1 ]] || { echo "usage: $0 <handoff-dir> [--network N] [--target T] [-- pytest args]" >&2; exit 2; }
handoff="$(cd "$1" && pwd)"; shift
network=lt-edge; target=local-docker
while [[ $# -gt 0 ]]; do
  case "$1" in
    --network) network="$2"; shift 2 ;;
    --target) target="$2"; shift 2 ;;
    --) shift; break ;;
    *) break ;;
  esac
done
[[ -f "$handoff/handoff.env" ]] || { echo "no handoff.env in $handoff" >&2; exit 2; }

docker build --quiet --tag lt-blackbox-runner --file "$root/runner/Dockerfile" "$root" >/dev/null
mkdir -p "$root/reports"
env_args=(-e "LT_TARGET=$target")
[[ -n "${LT_ALLOW_DESTRUCTIVE:-}" ]] && env_args+=(-e "LT_ALLOW_DESTRUCTIVE=$LT_ALLOW_DESTRUCTIVE")

exec docker run --rm --network "$network" \
  -v "$handoff:/handoff:ro" -v "$root/reports:/suite/reports" \
  "${env_args[@]}" lt-blackbox-runner "$@"
