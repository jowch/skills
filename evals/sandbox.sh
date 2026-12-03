#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat >&2 <<'TXT'
usage: sandbox.sh <run_dir> <command...>

Run a command where it cannot read the scenario or anything a previous run
left behind. <run_dir> must be <out>/work/<arm>/<run_id>, as the runner lays
it out. In a private mount namespace:

  * <run_dir> becomes /run/evalrun and the working directory;
  * this checkout, <out>, /tmp, /mnt and anything in $EVALS_HIDE (colon
    separated) are covered by empty tmpfs;
  * the agent's saved sessions live in <run_dir>/.sessions, so a second phase
    can continue the first.

The environment is then emptied except for a keep-list (PATH, HOME, locale,
proxy and certificate variables, ANTHROPIC_*, LAB_URL, and any name in
$EVALS_ENV_KEEP, colon separated), and every capability is dropped, so the
covers cannot be unmounted and the lab's memory cannot be read.

Needs root. It does not restrict the network.
TXT
  exit 2
}

[ $# -ge 2 ] || usage
run=$(cd "$1" && pwd)
shift
case "$run" in
  */work/*/*) ;;
  *) echo "sandbox.sh: $run is not <out>/work/<arm>/<run_id>" >&2; exit 2 ;;
esac
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
out=$(cd "$run/../../.." && pwd)
sessions="${HOME}/.claude/projects"

keep=(PATH HOME LANG LC_ALL TERM TZ USER LAB_URL
      HTTP_PROXY HTTPS_PROXY NO_PROXY ALL_PROXY http_proxy https_proxy no_proxy all_proxy
      SSL_CERT_FILE SSL_CERT_DIR NODE_EXTRA_CA_CERTS REQUESTS_CA_BUNDLE CURL_CA_BUNDLE)
IFS=: read -ra more <<< "${EVALS_ENV_KEEP:-}"
kept=()
for name in "${keep[@]}" "${more[@]}" $(compgen -e | grep '^ANTHROPIC_' || true); do
  if [ -n "$name" ] && [ -n "${!name+set}" ]; then kept+=("$name=${!name}"); fi
done

exec unshare --mount -- bash -euo pipefail -c '
  run=$1 repo=$2 out=$3 sessions=$4
  shift 4
  mkdir -p "$run/.sessions" /run/evalrun "$sessions"
  mount --bind "$run" /run/evalrun
  mount --bind "$run/.sessions" "$sessions"
  IFS=: read -ra extra <<< "${EVALS_HIDE:-}"
  for hidden in "$repo" "$out" /tmp /mnt "${extra[@]}"; do
    if [ -d "$hidden" ]; then mount -t tmpfs none "$hidden"; fi
  done
  chmod 1777 /tmp
  cd /run/evalrun
  exec setpriv --bounding-set -all --inh-caps -all -- "$@"
' sandbox "$run" "$repo" "$out" "$sessions" env -i "${kept[@]}" "$@"
