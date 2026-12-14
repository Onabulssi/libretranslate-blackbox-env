#!/bin/bash
source "$(dirname "$0")/lib.sh"
P=5002; U=http://localhost:$P; J='Content-Type: application/json'
ENVS=(LT_THREADS=1 LT_API_KEYS=true LT_REQ_LIMIT=20 LT_CHAR_LIMIT=200 LT_BATCH_LIMIT=3 LT_TRANSLATION_CACHE=all)
start lt-b $P "${ENVS[@]}" >/dev/null || exit 1
mk() { docker exec lt-b ltmanage keys add "$@" 2>/dev/null | tr -d '\r'; }
K_SMALL=$(mk 100 --char-limit 50); K_COST=$(mk 5); K_REV=$(mk 100); K_NEG=1111aaaa-0000-0000-0000-000000000001

echo "## B.2b Per-key char limit (fresh text, no cache)"
run "K_SMALL (50 chars), new 66-char text" -X POST $U/translate -H "$J" -d "{\"q\":\"My cat sleeps on the warm windowsill every single sunny afternoon.\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_SMALL\"}"

echo "## B.5b Batch cost with distinct texts (K_COST = 5/min)"
echo '```'
echo "batch of 3 (#1) -> $(code -X POST $U/translate -H "$J" -d "{\"q\":[\"one\",\"two\",\"three\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_COST\"}")"
echo "batch of 3 (#2) -> $(code -X POST $U/translate -H "$J" -d "{\"q\":[\"four\",\"five\",\"six\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_COST\"}")"
echo "batch of 3 (#3) -> $(code -X POST $U/translate -H "$J" -d "{\"q\":[\"seven\",\"eight\",\"nine\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_COST\"}")"
echo '```'
echo "Same thing with a cached batch (key K_COST2 = 5/min), first warm the cache with another key:"
K_COST2=$(mk 5); K_WARM=$(mk 100)
code -X POST $U/translate -H "$J" -d "{\"q\":[\"red\",\"green\",\"blue\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_WARM\"}" >/dev/null
echo '```'
for i in 1 2 3 4 5 6; do echo "cached batch of 3 (#$i) -> $(code -X POST $U/translate -H "$J" -d "{\"q\":[\"red\",\"green\",\"blue\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K_COST2\"}")"; done
echo '```'
echo

echo "## B.8b Revocation vs. 30s key lookup cache"
echo '```'
echo "use K_REV            -> $(code -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_REV\"}")"
docker exec lt-b ltmanage keys remove $K_REV >/dev/null 2>&1
echo "removed K_REV, t=0s  -> $(code -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_REV\"}")"
sleep 31
echo "t=31s                -> $(code -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_REV\"}")"
echo '```'
echo
echo "## B.8c Newly created key vs. negative lookup cache"
echo '```'
echo "use unknown key K_NEG        -> $(code -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_NEG\"}")"
mk 100 --key $K_NEG >/dev/null
echo "created K_NEG, t=0s          -> $(code -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_NEG\"}")"
sleep 31
echo "t=31s                        -> $(code -X POST $U/detect -H "$J" -d "{\"q\":\"Hello\",\"api_key\":\"$K_NEG\"}")"
echo '```'
docker rm -f lt-b >/dev/null
