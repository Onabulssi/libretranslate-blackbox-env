#!/bin/bash
# Shared helpers for the LibreTranslate endpoint validation run.
S="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMG=libretranslate-local:test
TMP=$S/tmp; mkdir -p $TMP

# Pretty-print a curl command for the report (single-quote args with spaces/specials)
fmt_cmd() {
  local out="curl"
  for a in "$@"; do
    if [[ "$a" =~ [[:space:]\"\{\}\&\?\*\<\>\|\;\$\'\(\)] ]]; then
      out+=" '${a//\'/\'\\\'\'}'"
    else
      out+=" $a"
    fi
  done
  echo "$out"
}

# run <label> <curl args...> : prints label, command, status, key headers, body (truncated)
run() {
  local label="$1"; shift
  echo "### $label"
  echo '```'
  echo "\$ $(fmt_cmd "$@")"
  local meta
  meta=$(curl -s -D $TMP/h -o $TMP/b -w '%{http_code} %{time_total}' "$@")
  echo "-> HTTP ${meta% *}  (${meta#* }s)"
  grep -i -E '^(content-type|retry-after|x-ratelimit|ratelimit|location|access-control-allow-origin|access-control-allow-credentials|content-disposition|allow):' $TMP/h | tr -d '\r' | sed 's/^/   /'
  echo "   body: $(head -c 500 $TMP/b | tr '\n' ' ' | tr -d '\r')"
  [[ $(stat -c %s $TMP/b) -gt 500 ]] && echo "   ...(truncated, $(stat -c %s $TMP/b) bytes)"
  echo '```'
  echo
}

# code <curl args...> : just the status code
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

# start <name> <port> <env...>
start() {
  local name=$1 port=$2; shift 2
  docker rm -f $name >/dev/null 2>&1
  local envs=()
  for e in "$@"; do envs+=(-e "$e"); done
  docker run -d --name $name -p $port:5000 "${envs[@]}" $IMG >/dev/null
  for i in $(seq 1 120); do
    [[ $(code -m 2 http://localhost:$port/health) == 200 ]] && { echo "<!-- $name up after ${i}s -->"; return 0; }
    sleep 1
  done
  echo "!! $name failed to start"; docker logs $name | tail -30; return 1
}
