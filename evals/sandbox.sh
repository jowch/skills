#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat >&2 <<'TXT'
usage: sandbox.sh <run_dir> <command...>

Run a command where it cannot read the scenario. In a private mount namespace:
the run directory becomes /run/evalrun and the working directory; this
checkout, the sweep's output directory and anything in $EVALS_HIDE (colon
separated) are covered by empty tmpfs; the agent's saved sessions are kept in
<run_dir>/.sessions so a second phase can continue the first. Every capability
is then dropped, so the covers cannot be unmounted and the lab's memory cannot
be read. Needs root. It does not restrict the network.
TXT
  exit 2
}

[ $# -ge 2 ] || usage
run=$(cd "$1" && pwd)
shift
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
out=$(cd "$run/../../.." && pwd)
sessions="${HOME}/.claude/projects"

exec unshare --mount -- bash -euo pipefail -c '
  run=$1 repo=$2 out=$3 sessions=$4
  shift 4
  mkdir -p "$run/.sessions" /run/evalrun "$sessions"
  mount --bind "$run" /run/evalrun
  mount --bind "$run/.sessions" "$sessions"
  IFS=: read -ra extra <<< "${EVALS_HIDE:-}"
  for hidden in "$repo" "$out" "${extra[@]}"; do
    if [ -d "$hidden" ]; then mount -t tmpfs none "$hidden"; fi
  done
  cd /run/evalrun
  exec setpriv --bounding-set -all --inh-caps -all -- "$@"
' sandbox "$run" "$repo" "$out" "$sessions" "$@"
