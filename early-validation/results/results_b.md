<!-- lt-b up after 3s -->
## B. API keys + limits + cache + metrics (1 worker)
Started with: `docker run -p 5002:5000 -e LT_THREADS=1 -e LT_API_KEYS=true -e LT_REQ_LIMIT=20 -e LT_CHAR_LIMIT=200 -e LT_BATCH_LIMIT=3 -e LT_ALTERNATIVES_LIMIT=2 -e LT_TRANSLATION_CACHE=all -e LT_METRICS=true -e LT_METRICS_AUTH_TOKEN=metrics-secret libretranslate-local:test`

Keys created with `ltmanage keys add <req_limit> [--char-limit N]`:
- K_SMALL=<K_SMALL redacted> (100/min, 50 chars)
- K_BIG=<K_BIG redacted> (100/min, 1000 chars)
- K_RL=<K_RL redacted> (3/min)
- K_COST=<K_COST redacted> (5/min)

    <K_SMALL redacted>: 100
    <K_BIG redacted>: 100
    <K_RL redacted>: 3
    <K_COST redacted>: 5

## B.1 Authentication
### No API key (anonymous) -> still allowed
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es"}'
-> HTTP 200  (0.164035s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"Hola"} 
```

### Invalid API key
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es","api_key":"not-a-real-key"}'
-> HTTP 403  (0.021841s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid API key"} 
```

### Valid key in JSON body
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es","api_key":"<K_BIG redacted>"}'
-> HTTP 200  (0.014407s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "Hola"}
```

### Invalid key in Authorization header -> header ignored, treated as anonymous
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -H 'Authorization: Bearer not-a-real-key' -d '{"q":"Hi","source":"en","target":"es"}'
-> HTTP 200  (0.028111s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "Hola"}
```

### Invalid key in X-API-Key header -> ignored
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -H 'X-API-Key: not-a-real-key' -d '{"q":"Hi","source":"en","target":"es"}'
-> HTTP 200  (0.014722s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "Hola"}
```

### Valid key in query string (form body) -> accepted (key ends up in URL/access logs)
```
$ curl -X POST 'http://localhost:5002/translate?api_key=<K_BIG redacted>' -d q=Hi -d source=en -d target=es
-> HTTP 200  (0.015903s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "Hola"}
```

### Invalid key in query string with JSON body -> ignored (JSON only read from body)
```
$ curl -X POST 'http://localhost:5002/translate?api_key=not-a-real-key' -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es"}'
-> HTTP 200  (0.018264s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "Hola"}
```

### Invalid key on /detect
```
$ curl -X POST http://localhost:5002/detect -H 'Content-Type: application/json' -d '{"q":"Hi","api_key":"nope"}'
-> HTTP 403  (0.019347s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid API key"} 
```

### Invalid key on /languages (exempt, no check)
```
$ curl 'http://localhost:5002/languages?api_key=nope'
-> HTTP 200  (0.014322s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: [{"code":"en","name":"English","targets":["en","es","fr"]},{"code":"fr","name":"French","targets":["en","es","fr"]},{"code":"es","name":"Spanish","targets":["en","es","fr"]}] 
```

## B.2 Character / batch / alternatives limits
### Anonymous, 60 chars (global limit 200)
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"Hello world, this is a sentence that is over fifty chars.","source":"en","target":"es"}'
-> HTTP 200  (0.076777s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"Hola mundo, esta es una frase que es más de cincuenta chars."} 
```

### K_SMALL, 60 chars (key limit 50 overrides global 200)
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"Hello world, this is a sentence that is over fifty chars.","source":"en","target":"es","api_key":"<K_SMALL redacted>"}'
-> HTTP 200  (0.021667s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "Hola mundo, esta es una frase que es m\u00e1s de cincuenta chars."}
```

### Anonymous, 315 chars (over global 200)
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. ","source":"en","target":"es"}'
-> HTTP 400  (0.016767s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: request (315) exceeds text limit (200)"} 
```

### K_BIG, 315 chars (key limit 1000 raises global)
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. ","source":"en","target":"es","api_key":"<K_BIG redacted>"}'
-> HTTP 200  (0.300584s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso."} 
```

### Batch of 4 (batch limit 3)
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":["a","b","c","d"],"source":"en","target":"es"}'
-> HTTP 400  (0.015381s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: request (4) exceeds text limit (3)"} 
```

### Batch of 3 x 150 chars = 450 total (limit is per item, not total)
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":["The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown","The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown","The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown"],"source":"en","target":"es","api_key":"<K_BIG redacted>"}'
-> HTTP 200  (0.178190s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":["El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El marrón rápido","El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro perezoso. El marrón rápido","El zorro marrón rápido salta sobre el perro perezoso. El zorro marrón rápido salta sobre el perro 
   ...(truncated, 588 bytes)
```

### alternatives=3 (limit 2)
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es","alternatives":3}'
-> HTTP 400  (0.025700s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: alternatives parameter must be <= 2"} 
```

## B.3 Translation cache bypasses the char limit
The 315-char text was translated and cached for K_BIG above. Repeat it with keys/clients whose limit is lower:

### K_SMALL (50 chars), same 315-char text -> served from cache
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. ","source":"en","target":"es","api_key":"<K_SMALL redacted>"}'
-> HTTP 200  (0.015597s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso."}
```

### Anonymous (200 chars), same 315-char text -> served from cache
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog. ","source":"en","target":"es"}'
-> HTTP 200  (0.036937s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText": "El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso. El zorro marr\u00f3n r\u00e1pido salta sobre el perro perezoso."}
```

## B.4 Rate limit per key (K_RL = 3/min)
```
request 1 -> 200
request 2 -> 200
request 3 -> 200
request 4 -> 429
request 5 -> 429
request 6 -> 429
```
### The 429 response in full (look for Retry-After / X-RateLimit headers)
```
$ curl -X POST http://localhost:5002/detect -H 'Content-Type: application/json' -d '{"q":"Hello","api_key":"<K_RL redacted>"}'
-> HTTP 429  (0.015130s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Slowdown: 3 per 1 minute"} 
```

Full response headers of that 429:
```
HTTP/1.1 429 TOO MANY REQUESTS
Server: gunicorn
Date: Fri, 11 Dec 2026 09:16:33 GMT
Connection: close
Content-Type: application/json
Content-Length: 37
Access-Control-Allow-Origin: *
Access-Control-Allow-Headers: Authorization, Content-Type
Access-Control-Expose-Headers: Authorization
Access-Control-Allow-Methods: GET, POST
Access-Control-Allow-Credentials: true
Access-Control-Max-Age: 1728000

```

### Other key (K_BIG) is unaffected
```
$ curl -X POST http://localhost:5002/detect -H 'Content-Type: application/json' -d '{"q":"Hello","api_key":"<K_BIG redacted>"}'
-> HTTP 200  (0.026980s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: [{"confidence":90.0,"language":"en"}] 
```

## B.5 Batch cost (K_COST = 5/min, batch counts as len(q))
```
batch of 3, request 1 -> 200
batch of 3, request 2 -> 200
batch of 3, request 3 -> 200
single, request 4 -> 429
```

## B.6 Failed requests also consume quota
```
invalid request (missing q) 1 -> 400
invalid request (missing q) 2 -> 400
invalid request (missing q) 3 -> 400
valid request 4 -> 429
```

## B.7 Anonymous limit is per IP (LT_REQ_LIMIT=20) and shared by everyone behind the same IP
(waited 61s so the 1-minute moving window is empty, then sent 24 anonymous requests)
```
200 200 200 200 200 200 200 200 200 200 200 200 200 200 200 200 200 200 200 200 429 429 429 429 
```

## B.8 Revoking a key
### K_BIG right after removal (lookup cache is 30s)
```
$ curl -X POST http://localhost:5002/detect -H 'Content-Type: application/json' -d '{"q":"Hello","api_key":"<K_BIG redacted>"}'
-> HTTP 403  (0.013372s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid API key"} 
```

### K_BIG 32s after removal
```
$ curl -X POST http://localhost:5002/detect -H 'Content-Type: application/json' -d '{"q":"Hello","api_key":"<K_BIG redacted>"}'
-> HTTP 403  (0.010755s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid API key"} 
```

## B.9 Metrics
### GET /metrics without token
```
$ curl http://localhost:5002/metrics
-> HTTP 401  (0.013415s)
   Content-Type: text/html; charset=utf-8
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: <!doctype html> <html lang=en> <title>401 Unauthorized</title> <h1>Unauthorized</h1> <p>Unauthorized</p> 
```

### GET /metrics with wrong token
```
$ curl http://localhost:5002/metrics -H 'Authorization: Bearer wrong'
-> HTTP 401  (0.022304s)
   Content-Type: text/html; charset=utf-8
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: <!doctype html> <html lang=en> <title>401 Unauthorized</title> <h1>Unauthorized</h1> <p>Unauthorized</p> 
```

### GET /metrics with token
```
$ curl http://localhost:5002/metrics -H 'Authorization: Bearer metrics-secret'
-> HTTP 200  (0.014618s)
   Content-Type: text/plain; version=0.0.4; charset=utf-8; charset=utf-8
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: # HELP libretranslate_http_request_duration_seconds Multiprocess metric # TYPE libretranslate_http_request_duration_seconds summary libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/translate",request_ip="127.0.0.1",status="200"} 0.0 libretranslate_http_request_duration_seconds_sum{api_key="",endpoint="/translate",request_ip="127.0.0.1",status="200"} 0.0 libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/translate",request_ip="::ffff:172.17.0.1",statu
   ...(truncated, 5400 bytes)
```

Request-duration series (labels include raw api_key and IP):
```
libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/translate",request_ip="127.0.0.1",status="200"} 0.0
libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/translate",request_ip="::ffff:172.17.0.1",status="200"} 6.0
libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/translate",request_ip="::ffff:172.17.0.1",status="403"} 1.0
libretranslate_http_request_duration_seconds_count{api_key="<K_BIG redacted>",endpoint="/translate",request_ip="::ffff:172.17.0.1",status="200"} 4.0
libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/detect",request_ip="::ffff:172.17.0.1",status="403"} 3.0
libretranslate_http_request_duration_seconds_count{api_key="<K_SMALL redacted>",endpoint="/translate",request_ip="::ffff:172.17.0.1",status="200"} 2.0
libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/translate",request_ip="::ffff:172.17.0.1",status="400"} 3.0
libretranslate_http_request_duration_seconds_count{api_key="<K_RL redacted>",endpoint="/detect",request_ip="::ffff:172.17.0.1",status="200"} 3.0
libretranslate_http_request_duration_seconds_count{api_key="<K_BIG redacted>",endpoint="/detect",request_ip="::ffff:172.17.0.1",status="200"} 1.0
libretranslate_http_request_duration_seconds_count{api_key="<K_COST redacted>",endpoint="/translate",request_ip="::ffff:172.17.0.1",status="200"} 3.0
libretranslate_http_request_duration_seconds_count{api_key="5a5881c5-7204-4bba-948f-a343ac11b350",endpoint="/translate",request_ip="::ffff:172.17.0.1",status="400"} 3.0
libretranslate_http_request_duration_seconds_count{api_key="",endpoint="/detect",request_ip="::ffff:172.17.0.1",status="200"} 20.0
```

<!-- container errors -->
```
```
