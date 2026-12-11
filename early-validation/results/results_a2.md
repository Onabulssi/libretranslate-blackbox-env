### Detect (UTF-8 body from file)
```
$ curl -X POST http://localhost:5001/detect -H 'Content-Type: application/json' --data-binary @tmp/detect.json
-> HTTP 200  (0.176135s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: [{"confidence":100.0,"language":"fr"}] 
```

### Emoji-only text (UTF-8 body from file)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' --data-binary @tmp/emoji.json
-> HTTP 200  (0.019691s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"detectedLanguage":{"confidence":0.0,"language":"en"},"translatedText":"😀👍"} 
```

### Accented text es->en (UTF-8 body from file)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' --data-binary @tmp/accents.json
-> HTTP 200  (0.968315s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"Coffee with milk, please"} 
```

### CORS preflight with headers requested
```
$ curl -X OPTIONS http://localhost:5001/translate -H 'Origin: https://app.internal' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: Content-Type, X-API-Key'
-> HTTP 200  (0.009424s)
   Content-Type: text/html; charset=utf-8
   Allow: OPTIONS, POST
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: 
```

Full preflight headers:
```
HTTP/1.1 200 OK
Server: gunicorn
Date: Fri, 11 Dec 2026 09:15:51 GMT
Connection: close
Content-Type: text/html; charset=utf-8
Allow: OPTIONS, POST
Access-Control-Allow-Origin: *
Access-Control-Allow-Headers: Authorization, Content-Type
Access-Control-Expose-Headers: Authorization
Access-Control-Allow-Methods: GET, POST
Access-Control-Allow-Credentials: true
Access-Control-Max-Age: 1728000
Content-Length: 0

```
