#!/bin/bash
source "$(dirname "$0")/lib.sh"
P=5002; U=http://localhost:$P; J='Content-Type: application/json'
start lt-b $P LT_THREADS=1 LT_API_KEYS=true LT_REQ_LIMIT=20 >/dev/null || exit 1
mk() { docker exec lt-b ltmanage keys add "$@" 2>/dev/null | tr -d '\r'; }
K5=$(mk 5); K5b=$(mk 5)
echo "## B.5c Batch cost overflow (key limit 5/min, no cache, batch limit off)"
echo "Key K5: 10 consecutive batches of 10 distinct texts (cost 10 each > limit 5):"
echo '```'
for i in $(seq 1 10); do printf '%s ' "$(code -X POST $U/translate -H "$J" -d "{\"q\":[\"a$i\",\"b$i\",\"c$i\",\"d$i\",\"e$i\",\"f$i\",\"g$i\",\"h$i\",\"i$i\",\"j$i\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K5\"}")"; done; echo
echo "then 6 single requests with the same key:"
for i in $(seq 1 6); do printf '%s ' "$(code -X POST $U/translate -H "$J" -d "{\"q\":\"single $i\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K5\"}")"; done; echo
echo '```'
echo "Key K5b: 4 singles (count=4), then batches of 3:"
echo '```'
for i in 1 2 3 4; do printf '%s ' "$(code -X POST $U/translate -H "$J" -d "{\"q\":\"x $i\",\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K5b\"}")"; done
printf '| '
for i in 1 2 3 4 5; do printf '%s ' "$(code -X POST $U/translate -H "$J" -d "{\"q\":[\"p$i\",\"q$i\",\"r$i\"],\"source\":\"en\",\"target\":\"es\",\"api_key\":\"$K5b\"}")"; done; echo
echo '```'
docker rm -f lt-b >/dev/null
