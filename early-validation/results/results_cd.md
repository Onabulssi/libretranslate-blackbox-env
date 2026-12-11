<!-- lt-c up after 3s -->
## C. Key required + remote key DB down + flood ban (1 worker)
Started with: `docker run -p 5003:5000 -e LT_THREADS=1 -e LT_API_KEYS=true -e LT_UNDER_ATTACK=true -e LT_API_KEYS_REMOTE=http://127.0.0.1:9/check -e LT_REQ_LIMIT=2 -e LT_REQ_FLOOD_THRESHOLD=2 libretranslate-local:test`

## C.1 Key required
### No API key while a key is required
```
$ curl -X POST http://localhost:5003/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es"}'
-> HTTP 400  (0.020236s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Please contact the server operator to get an API key"} 
```

## C.2 Remote key service unreachable
### Any key while the remote key DB is down -> reported as invalid key
```
$ curl -X POST http://localhost:5003/detect -H 'Content-Type: application/json' -d '{"q":"Hi","api_key":"some-real-looking-key"}'
-> HTTP 403  (0.020826s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid API key"} 
```

## C.3 Flood ban (LT_REQ_FLOOD_THRESHOLD=2, LT_REQ_LIMIT=2/min, keyed by IP)
(waited 61s for an empty window, then sent 8 anonymous requests)
```
request 1 -> 400  {"error":"Please contact the server operator to get an API key"}
request 2 -> 400  {"error":"Please contact the server operator to get an API key"}
request 3 -> 429  {"error":"Slowdown: 2 per 1 minute"}
request 4 -> 429  {"error":"Slowdown: 2 per 1 minute"}
request 5 -> 429  {"error":"Slowdown: 2 per 1 minute"}
request 6 -> 429  {"error":"Slowdown: 2 per 1 minute"}
request 7 -> 429  {"error":"Slowdown: 2 per 1 minute"}
request 8 -> 429  {"error":"Slowdown: 2 per 1 minute"}
```

### Banned IP, request carrying an API key
```
$ curl -X POST http://localhost:5003/detect -H 'Content-Type: application/json' -d '{"q":"Hello","api_key":"any-key"}'
-> HTTP 403  (0.014267s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Too many request limits violations"} 
```

### Banned IP, exempt endpoint /languages
```
$ curl http://localhost:5003/languages
-> HTTP 200  (0.013697s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: [{"code":"en","name":"English","targets":["en","es","fr"]},{"code":"fr","name":"French","targets":["en","es","fr"]},{"code":"es","name":"Spanish","targets":["en","es","fr"]}] 
```

### Banned IP, /translate_file (has access_check)
```
$ curl -X POST http://localhost:5003/translate_file -F file=@tmp/sample.txt -F source=en -F target=es
-> HTTP 403  (0.016122s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Too many request limits violations"} 
```

<!-- container log lines -->
```
```
<!-- lt-d up after 3s -->
## D. Limiter storage with 4 gunicorn workers (default memory://)
Started with: `docker run -p 5004:5000 -e LT_THREADS=4 -e LT_REQ_LIMIT=5 libretranslate-local:test`

Configured limit: 5 requests/minute per IP. Sent 40 anonymous /detect requests within a few seconds:
```
200 200 200 200 200 200 200 200 200 200 200 200 200 200 429 200 429 429 200 429 429 200 429 429 200 200 429 429 200 429 429 429 429 429 429 429 429 429 429 429 
200s: 20   429s: 20
```

