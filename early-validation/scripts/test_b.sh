#!/bin/bash
# Container B: API keys + limits + cache + metrics, 1 worker (deterministic)
source "$(dirname "$0")/lib.sh"
P=5002; U=http://localhost:$P; J='Content-Type: application/json'
ENVS=(LT_THREADS=1 LT_API_KEYS=true LT_REQ_LIMIT=20 LT_CHAR_LIMIT=200 LT_BATCH_LIMIT=3 LT_ALTERNATIVES_LIMIT=2 LT_TRANSLATION_CACHE=all LT_METRICS=true LT_METRICS_AUTH_TOKEN=metrics-secret)
start lt-b $P "${ENVS[@]}" || exit 1

echo "## B. API keys + limits + cache + metrics (1 worker)"
echo "Started with: \`docker run -p $P:5000 $(printf -- '-e %s ' "${ENVS[@]}")$IMG\`"
echo
mk() { docker exec lt-b ltmanage keys add "$@" | tr -d '\r'; }
K_SMALL=$(mk 100 --char-limit 50)   # generous req limit, small char limit
K_BIG=$(mk 100 --char-limit 1000)   # char limit above global
K_RL=$(mk 3)                        # 3 req/min, for rate limit test
K_COST=$(mk 5)                      # 5 req/min, for batch cost test
echo "Keys created with \`ltmanage keys add <req_limit> [--char-limit N]\`:"
echo "- K_SMALL=$K_SMALL (100/min, 50 chars)"
echo "- K_BIG=$K_BIG (100/min, 1000 chars)"
echo "- K_RL=$K_RL (3/min)"
echo "- K_COST=$K_COST (5/min)"
echo
docker exec lt-b ltmanage keys | tr -d '\r' | sed 's/^/    /'
echo

T60=$(printf 'Hello world, this is a sentence that is over fifty chars.')
T300=$(printf 'The quick brown fox jumps over the lazy dog. %.0s' {1..7})

echo "## B.1 Authentication"
run "No API key (anonymous) -> still allowed" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"es"}'
run "Invalid API key" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"es","api_key":"not-a-real-key"}'
run "Valid key in JSON body" -X POST $U/translate -H "$J" -d "{\"q\":\"Hi\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_BIG\"}"
run "Invalid key in Authorization header -> header ignored, treated as anonymous" -X POST $U/translate -H "$J" -H 'Authorization: Bearer not-a-real-key' -d '{"q":"Hi","source":"en","target":"es"}'
run "Invalid key in X-API-Key header -> ignored" -X POST $U/translate -H "$J" -H 'X-API-Key: not-a-real-key' -d '{"q":"Hi","source":"en","target":"es"}'
run "Valid key in query string (form body) -> accepted (key ends up in URL/access logs)" -X POST "$U/translate?api_key=$K_BIG" -d q=Hi -d source=en -d target=es
run "Invalid key in query string with JSON body -> ignored (JSON only read from body)" -X POST "$U/translate?api_key=not-a-real-key" -H "$J" -d '{"q":"Hi","source":"en","target":"es"}'
run "Invalid key on /detect" -X POST $U/detect -H "$J" -d '{"q":"Hi","api_key":"nope"}'
run "Invalid key on /languages (exempt, no check)" "$U/languages?api_key=nope"

echo "## B.2 Character / batch / alternatives limits"
run "Anonymous, 60 chars (global limit 200)" -X POST $U/translate -H "$J" -d "{\"q\":\"$T60\",\"source\":\"en\",\"target\":\"es\"}"
run "K_SMALL, 60 chars (key limit 50 overrides global 200)" -X POST $U/translate -H "$J" -d "{\"q\":\"$T60\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_SMALL\"}"
run "Anonymous, 315 chars (over global 200)" -X POST $U/translate -H "$J" -d "{\"q\":\"$T300\",\"source\":\"en\",\"target\":\"es\"}"
run "K_BIG, 315 chars (key limit 1000 raises global)" -X POST $U/translate -H "$J" -d "{\"q\":\"$T300\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_BIG\"}"
run "Batch of 4 (batch limit 3)" -X POST $U/translate -H "$J" -d '{"q":["a","b","c","d"],"source":"en","target":"es"}'
run "Batch of 3 x 150 chars = 450 total (limit is per item, not total)" -X POST $U/translate -H "$J" -d "{\"q\":[\"${T300:0:150}\",\"${T300:0:150}\",\"${T300:0:150}\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_BIG\"}"
run "alternatives=3 (limit 2)" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"es","alternatives":3}'

echo "## B.3 Translation cache bypasses the char limit"
echo "The 315-char text was translated and cached for K_BIG above. Repeat it with keys/clients whose limit is lower:"
echo
run "K_SMALL (50 chars), same 315-char text -> served from cache" -X POST $U/translate -H "$J" -d "{\"q\":\"$T300\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_SMALL\"}"
run "Anonymous (200 chars), same 315-char text -> served from cache" -X POST $U/translate -H "$J" -d "{\"q\":\"$T300\",\"source\":\"en\",\"target\":\"es\"}"

echo "## B.4 Rate limit per key (K_RL = 3/min)"
echo '```'
for i in $(seq 1 6); do
  echo "request $i -> $(code -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_RL\"}")"
done
echo '```'
run "The 429 response in full (look for Retry-After / X-RateLimit headers)" -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_RL\"}"
echo "Full response headers of that 429:"; echo '```'; tr -d '\r' < $TMP/h; echo '```'; echo
run "Other key (K_BIG) is unaffected" -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_BIG\"}"

echo "## B.5 Batch cost (K_COST = 5/min, batch counts as len(q))"
echo '```'
for i in 1 2 3; do
  echo "batch of 3, request $i -> $(code -X POST $U/translate -H "$J" -d "{\"q\":[\"a\",\"b\",\"c\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_COST\"}")"
done
echo "single, request 4 -> $(code -X POST $U/translate -H "$J" -d "{\"q\":\"a\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_COST\"}")"
echo '```'
echo

echo "## B.6 Failed requests also consume quota"
K_FAIL=$(mk 3)
echo '```'
for i in 1 2 3; do echo "invalid request (missing q) $i -> $(code -X POST $U/translate -H "$J" -d "{\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_FAIL\"}")"; done
echo "valid request 4 -> $(code -X POST $U/translate -H "$J" -d "{\"q\":\"Hi\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_FAIL\"}")"
echo '```'
echo

echo "## B.7 Anonymous limit is per IP (LT_REQ_LIMIT=20) and shared by everyone behind the same IP"
echo "(waited 61s so the 1-minute moving window is empty, then sent 24 anonymous requests)"
sleep 61
echo '```'
for i in $(seq 1 24); do printf '%s ' "$(code -X POST $U/detect -H "$J" -d '{"q":"Hello"}')"; done; echo
echo '```'
echo

echo "## B.8 Revoking a key"
docker exec lt-b ltmanage keys remove $K_BIG >/dev/null
run "K_BIG right after removal (lookup cache is 30s)" -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_BIG\"}"
sleep 32
run "K_BIG 32s after removal" -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_BIG\"}"

echo "## B.9 Metrics"
run "GET /metrics without token" $U/metrics
run "GET /metrics with wrong token" $U/metrics -H 'Authorization: Bearer wrong'
curl -s $U/metrics -H 'Authorization: Bearer metrics-secret' > $TMP/metrics.txt
run "GET /metrics with token" $U/metrics -H 'Authorization: Bearer metrics-secret'
echo "Request-duration series (labels include raw api_key and IP):"
echo '```'
grep '^libretranslate_http_request_duration_seconds_count' $TMP/metrics.txt | head -12
echo '```'
echo

docker logs lt-b 2>&1 | grep -i -E 'Traceback|Error' | sort | uniq -c | head -20 > $TMP/b_errors.txt
echo "<!-- container errors -->"; echo '```'; cat $TMP/b_errors.txt; echo '```'
docker rm -f lt-b >/dev/null
