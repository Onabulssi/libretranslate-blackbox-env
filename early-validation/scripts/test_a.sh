#!/bin/bash
# Container A: default config (no API keys, no limits), 1 worker
source "$(dirname "$0")/lib.sh"
P=5001; U=http://localhost:$P
start lt-a $P LT_THREADS=1 || exit 1
J='Content-Type: application/json'

echo "## A. Default configuration (no keys, no limits)"
echo "Started with: \`docker run -p $P:5000 -e LT_THREADS=1 $IMG\`"
echo

echo "## A.1 Public / exempt endpoints"
run "GET /health" $U/health
run "GET /languages" $U/languages
run "GET /frontend/settings" $U/frontend/settings
run "GET /spec" $U/spec
run "GET /docs" $U/docs
run "GET /" $U/
run "GET /js/app.js" $U/js/app.js
run "GET /metrics (metrics disabled)" $U/metrics

echo "## A.2 POST /translate — happy paths"
run "JSON en->es" -X POST $U/translate -H "$J" -d '{"q":"Hello world!","source":"en","target":"es"}'
run "Form-encoded en->es" -X POST $U/translate -d 'q=Hello world!' -d source=en -d target=es
run "Auto-detect source" -X POST $U/translate -H "$J" -d '{"q":"Bonjour tout le monde","source":"auto","target":"en"}'
run "Batch + alternatives" -X POST $U/translate -H "$J" -d '{"q":["Hello","Good morning"],"source":"en","target":"es","alternatives":2}'
run "HTML format" -X POST $U/translate -H "$J" -d '{"q":"<p>Hello <b>world</b></p>","source":"en","target":"fr","format":"html"}'
run "Glossary" -X POST $U/translate -H "$J" -d '{"q":"The invoice is ready","source":"en","target":"es","glossary":{"invoice":"factura proforma"}}'
run "Emoji-only text (not translatable)" -X POST $U/translate -H "$J" -d '{"q":"😀👍","source":"auto","target":"es"}'
run "Pivot pair es->fr (via en)" -X POST $U/translate -H "$J" -d '{"q":"Hola mundo","source":"es","target":"fr"}'

echo "## A.3 POST /translate — validation errors"
run "Missing q" -X POST $U/translate -H "$J" -d '{"source":"en","target":"es"}'
run "Missing source" -X POST $U/translate -H "$J" -d '{"q":"Hi","target":"es"}'
run "Missing target" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en"}'
run "Unsupported source language" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"xx","target":"es"}'
run "Unsupported target language (not installed: de)" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"de"}'
run "Unsupported format" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"es","format":"xml"}'
run "JSON body is an array" -X POST $U/translate -H "$J" -d '["Hi"]'
run "Malformed JSON" -X POST $U/translate -H "$J" -d '{"q":"Hi",'
run "alternatives not a number (form)" -X POST $U/translate -d q=Hi -d source=en -d target=es -d alternatives=abc
run "alternatives not a number (JSON)" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"es","alternatives":"abc"}'
run "Invalid glossary (value not a string)" -X POST $U/translate -H "$J" -d '{"q":"Hi","source":"en","target":"es","glossary":{"Hi":1}}'
run "Invalid glossary (bad JSON string, form)" -X POST $U/translate -d q=Hi -d source=en -d target=es -d 'glossary={bad'
run "q is a number (JSON)" -X POST $U/translate -H "$J" -d '{"q":123,"source":"en","target":"es"}'
run "q list contains a number (JSON)" -X POST $U/translate -H "$J" -d '{"q":["Hi",5],"source":"en","target":"es"}'
run "q is an object (JSON)" -X POST $U/translate -H "$J" -d '{"q":{"a":1},"source":"en","target":"es"}'
run "Wrong Content-Type (text/plain)" -X POST $U/translate -H 'Content-Type: text/plain' -d '{"q":"Hi","source":"en","target":"es"}'

echo "## A.4 Routing / protocol"
run "GET /translate (wrong method)" $U/translate
run "Unknown route" $U/does-not-exist
run "CORS preflight OPTIONS /translate" -X OPTIONS $U/translate -H 'Origin: https://app.internal' -H 'Access-Control-Request-Method: POST'

echo "## A.5 POST /detect"
run "Detect" -X POST $U/detect -H "$J" -d '{"q":"Ceci est une phrase en français"}'
run "Detect missing q" -X POST $U/detect -H "$J" -d '{}'

echo "## A.6 POST /suggest"
run "Suggest (disabled by default)" -X POST $U/suggest -H "$J" -d '{"q":"Hi","s":"Hola","source":"en","target":"es"}'

echo "## A.7 File translation"
printf 'Hello world.\nThis is a test file.\n' > $TMP/sample.txt
printf 'x' > $TMP/sample.exe
run "translate_file .txt" -X POST $U/translate_file -F file=@$TMP/sample.txt -F source=en -F target=es
URL=$(sed -n 's/.*"translatedFileUrl":"\([^"]*\)".*/\1/p' $TMP/b)
FNAME=${URL##*/}
run "download_file (the URL returned above, no auth)" $U/download_file/$FNAME
run "download_file nonexistent" $U/download_file/does-not-exist.txt
run "download_file path traversal (encoded)" $U/download_file/..%2F..%2Fetc%2Fpasswd
run "translate_file unsupported extension" -X POST $U/translate_file -F file=@$TMP/sample.exe -F source=en -F target=es
run "translate_file missing file field" -X POST $U/translate_file -F source=en -F target=es
run "translate_file spoofed Host header -> URL in response" -X POST $U/translate_file -H 'Host: evil.example.com' -F file=@$TMP/sample.txt -F source=en -F target=es
run "translate_file auto source" -X POST $U/translate_file -F file=@$TMP/sample.txt -F source=auto -F target=fr

echo "## A.8 Request size"
head -c 2000000 /dev/zero | tr '\0' 'a' > $TMP/big.txt
printf '{"q":"%s","source":"en","target":"zz"}' "$(cat $TMP/big.txt)" > $TMP/big.json
run "2 MB JSON body (no MAX_CONTENT_LENGTH; target invalid so it fails fast after parsing)" -X POST $U/translate -H "$J" --data-binary @$TMP/big.json

docker logs lt-a 2>&1 | grep -i -E 'Traceback|Error' | sort | uniq -c | head -20 > $TMP/a_errors.txt
echo "<!-- container errors -->"; echo '```'; cat $TMP/a_errors.txt; echo '```'
docker rm -f lt-a >/dev/null
