#!/bin/bash
# Container C: key required (under_attack) + remote key DB unreachable + flood ban, 1 worker
# Container D: 4 workers, in-memory limiter storage
source "$(dirname "$0")/lib.sh"
J='Content-Type: application/json'

P=5003; U=http://localhost:$P
ENVS=(LT_THREADS=1 LT_API_KEYS=true LT_UNDER_ATTACK=true LT_API_KEYS_REMOTE=http://127.0.0.1:9/check LT_REQ_LIMIT=2 LT_REQ_FLOOD_THRESHOLD=2)
start lt-c $P "${ENVS[@]}" || exit 1
echo "## C. Key required + remote key DB down + flood ban (1 worker)"
echo "Started with: \`docker run -p $P:5000 $(printf -- '-e %s ' "${ENVS[@]}")$IMG\`"
echo
echo "## C.1 Key required"
run "No API key while a key is required" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"es"}'
echo "## C.2 Remote key service unreachable"
run "Any key while the remote key DB is down -> reported as invalid key" -X POST $U/detect -H "$J" -d '{"q":"Hi","api_key":"some-real-looking-key"}'
echo "## C.3 Flood ban (LT_REQ_FLOOD_THRESHOLD=2, LT_REQ_LIMIT=2/min, keyed by IP)"
echo "(waited 61s for an empty window, then sent 8 anonymous requests)"
sleep 61
echo '```'
for i in $(seq 1 8); do
  c=$(curl -s -o $TMP/b -w '%{http_code}' -X POST $U/detect -H "$J" -d '{"q":"Hello"}')
  echo "request $i -> $c  $(head -c 120 $TMP/b)"
done
echo '```'
echo
run "Banned IP, request carrying an API key" -X POST $U/detect -H "$J" -d '{"q":"Hello","api_key":"any-key"}'
run "Banned IP, exempt endpoint /languages" $U/languages
run "Banned IP, /translate_file (has access_check)" -X POST $U/translate_file -F file=@$TMP/sample.txt -F source=en -F target=es
docker logs lt-c 2>&1 | grep -i -E 'Traceback|Error|Cannot authenticate' | sort | uniq -c | head -20 > $TMP/c_errors.txt
echo "<!-- container log lines -->"; echo '```'; cat $TMP/c_errors.txt; echo '```'
docker rm -f lt-c >/dev/null

P=5004; U=http://localhost:$P
ENVS=(LT_THREADS=4 LT_REQ_LIMIT=5)
start lt-d $P "${ENVS[@]}" || exit 1
echo "## D. Limiter storage with 4 gunicorn workers (default memory://)"
echo "Started with: \`docker run -p $P:5000 $(printf -- '-e %s ' "${ENVS[@]}")$IMG\`"
echo
echo "Configured limit: 5 requests/minute per IP. Sent 40 anonymous /detect requests within a few seconds:"
echo '```'
codes=""
for i in $(seq 1 40); do codes+="$(code -X POST $U/detect -H "$J" -d '{"q":"Hello"}') "; done
echo "$codes"
echo "200s: $(grep -o 200 <<<"$codes" | wc -l)   429s: $(grep -o 429 <<<"$codes" | wc -l)"
echo '```'
echo
docker rm -f lt-d >/dev/null
