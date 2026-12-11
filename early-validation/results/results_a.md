<!-- lt-a up after 3s -->
## A. Default configuration (no keys, no limits)
Started with: `docker run -p 5001:5000 -e LT_THREADS=1 libretranslate-local:test`

## A.1 Public / exempt endpoints
### GET /health
```
$ curl http://localhost:5001/health
-> HTTP 200  (0.014689s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"status":"ok"} 
```

### GET /languages
```
$ curl http://localhost:5001/languages
-> HTTP 200  (0.051479s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: [{"code":"en","name":"English","targets":["en","es","fr"]},{"code":"fr","name":"French","targets":["en","es","fr"]},{"code":"es","name":"Spanish","targets":["en","es","fr"]}] 
```

### GET /frontend/settings
```
$ curl http://localhost:5001/frontend/settings
-> HTTP 200  (0.014819s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"apiKeys":false,"charLimit":-1,"filesTranslation":true,"frontendTimeout":500,"keyRequired":false,"language":{"source":{"code":"auto","name":"Auto Detect"},"target":{"code":"fr","name":"French"}},"suggestions":false,"supportedFilesFormat":[".txt",".odt",".odp",".docx",".pptx",".epub",".html",".srt",".pdf"]} 
```

### GET /spec
```
$ curl http://localhost:5001/spec
-> HTTP 200  (0.017531s)
   Content-Type: application/json
   body: {"basePath":"/","definitions":{"detections":{"items":{"properties":{"confidence":{"description":"Confidence value","example":100,"format":"float","maximum":100,"minimum":0,"type":"number"},"language":{"description":"Language code","example":"en","type":"string"}},"type":"object"},"type":"array"},"error-response":{"properties":{"error":{"description":"Error message","type":"string"}},"type":"object"},"error-slow-down":{"properties":{"error":{"description":"Reason for slow down","type":"string"}},
   ...(truncated, 8608 bytes)
```

### GET /docs
```
$ curl http://localhost:5001/docs
-> HTTP 308  (0.030246s)
   Content-Type: text/html; charset=utf-8
   Location: http://localhost:5001/docs/
   body: <!doctype html> <html lang=en> <title>Redirecting...</title> <h1>Redirecting...</h1> <p>You should be redirected automatically to the target URL: <a href="http://localhost:5001/docs/">http://localhost:5001/docs/</a>. If not, click the link. 
```

### GET /
```
$ curl http://localhost:5001/
-> HTTP 200  (0.034831s)
   Content-Type: text/html; charset=utf-8
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: <!DOCTYPE html> <html lang="None"> <head> 	<meta charset="UTF-8"> 	<meta name="viewport" content="width=device-width, initial-scale=1.0"> 	 	  	<link rel="shortcut icon" href="/static/favicon.ico">  	<link rel="preload" href="/static/icon.svg" as="image" /> 	<link rel="preload" href="/static/js/vue@2.js" as="script"> 	<link rel="preload" href="/static/js/materialize.min.js" as="script"> 	<link rel="preload" href="/static/js/prism.min.js" as="script"> 	<link rel="preload" href="js/app.js?v=1.10.0
   ...(truncated, 15695 bytes)
```

### GET /js/app.js
```
$ curl http://localhost:5001/js/app.js
-> HTTP 200  (0.038601s)
   Content-Type: application/javascript; charset=utf-8
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: // @license magnet:?xt=urn:btih:0b31508aeb0634b347b8270c7bee4d411b5d4109&dn=agpl-3.0.txt AGPL-3.0 // API host/endpoint var BaseUrl = window.location.protocol + "//" + window.location.host + "" ; var htmlRegex = /<(.*)>.*?|<(.*)\/>/; document.addEventListener('DOMContentLoaded', function(){     var sidenavElems = document.querySelectorAll('.sidenav');     var sidenavInstances = M.Sidenav.init(sidenavElems);      var app = new Vue({         el: '#app',         delimiters: ['[[',']]'],         data
   ...(truncated, 26365 bytes)
```

### GET /metrics (metrics disabled)
```
$ curl http://localhost:5001/metrics
-> HTTP 404  (0.010846s)
   Content-Type: text/html; charset=utf-8
   body: <!doctype html> <html lang=en> <title>404 Not Found</title> <h1>Not Found</h1> <p>The requested URL was not found on the server. If you entered the URL manually please check your spelling and try again.</p> 
```

## A.2 POST /translate — happy paths
### JSON en->es
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hello world!","source":"en","target":"es"}'
-> HTTP 200  (0.152409s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"¡Hola mundo!"} 
```

### Form-encoded en->es
```
$ curl -X POST http://localhost:5001/translate -d 'q=Hello world!' -d source=en -d target=es
-> HTTP 200  (0.009784s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"¡Hola mundo!"} 
```

### Auto-detect source
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Bonjour tout le monde","source":"auto","target":"en"}'
-> HTTP 200  (0.257361s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"detectedLanguage":{"confidence":100.0,"language":"fr"},"translatedText":"Hello, everybody"} 
```

### Batch + alternatives
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":["Hello","Good morning"],"source":"en","target":"es","alternatives":2}'
-> HTTP 200  (0.129305s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"alternatives":[["¿Hola"],["- Buenos días"]],"translatedText":["Hola","Buenos días"]} 
```

### HTML format
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"<p>Hello <b>world</b></p>","source":"en","target":"fr","format":"html"}'
-> HTTP 200  (0.151083s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"<p>Bonjour. <b>mondial</b></p>"} 
```

### Glossary
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"The invoice is ready","source":"en","target":"es","glossary":{"invoice":"factura proforma"}}'
-> HTTP 200  (0.101379s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"La factura proforma está lista"} 
```

### Emoji-only text (not translatable)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"😀👍","source":"auto","target":"es"}'
-> HTTP 200  (0.483330s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"detectedLanguage":{"confidence":0.0,"language":"en"},"translatedText":"??"} 
```

### Pivot pair es->fr (via en)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hola mundo","source":"es","target":"fr"}'
-> HTTP 200  (0.653320s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedText":"Bonjour monde"} 
```

## A.3 POST /translate — validation errors
### Missing q
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"source":"en","target":"es"}'
-> HTTP 400  (0.023862s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: missing q parameter"} 
```

### Missing source
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi","target":"es"}'
-> HTTP 400  (0.014033s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: missing source parameter"} 
```

### Missing target
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en"}'
-> HTTP 400  (0.016565s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: missing target parameter"} 
```

### Unsupported source language
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"xx","target":"es"}'
-> HTTP 400  (0.020712s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"xx is not supported"} 
```

### Unsupported target language (not installed: de)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"de"}'
-> HTTP 400  (0.014752s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"de is not supported"} 
```

### Unsupported format
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es","format":"xml"}'
-> HTTP 400  (0.026962s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"xml format is not supported"} 
```

### JSON body is an array
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '["Hi"]'
-> HTTP 400  (0.018104s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid JSON format"} 
```

### Malformed JSON
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi",'
-> HTTP 400  (0.019214s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The browser (or proxy) sent a request that this server could not understand."} 
```

### alternatives not a number (form)
```
$ curl -X POST http://localhost:5001/translate -d q=Hi -d source=en -d target=es -d alternatives=abc
-> HTTP 400  (0.019803s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: alternatives parameter is not a number"} 
```

### alternatives not a number (JSON)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es","alternatives":"abc"}'
-> HTTP 500  (0.015003s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The server encountered an internal error and was unable to complete your request. Either the server is overloaded or there is an error in the application."} 
```

### Invalid glossary (value not a string)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":"Hi","source":"en","target":"es","glossary":{"Hi":1}}'
-> HTTP 400  (0.016053s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: glossary must be an object with at most 200 words up to 200 characters each"} 
```

### Invalid glossary (bad JSON string, form)
```
$ curl -X POST http://localhost:5001/translate -d q=Hi -d source=en -d target=es -d 'glossary={bad'
-> HTTP 400  (0.024916s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: glossary must be an object with at most 200 words up to 200 characters each"} 
```

### q is a number (JSON)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":123,"source":"en","target":"es"}'
-> HTTP 500  (0.015916s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The server encountered an internal error and was unable to complete your request. Either the server is overloaded or there is an error in the application."} 
```

### q list contains a number (JSON)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":["Hi",5],"source":"en","target":"es"}'
-> HTTP 500  (0.031547s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The server encountered an internal error and was unable to complete your request. Either the server is overloaded or there is an error in the application."} 
```

### q is an object (JSON)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' -d '{"q":{"a":1},"source":"en","target":"es"}'
-> HTTP 500  (0.020842s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The server encountered an internal error and was unable to complete your request. Either the server is overloaded or there is an error in the application."} 
```

### Wrong Content-Type (text/plain)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: text/plain' -d '{"q":"Hi","source":"en","target":"es"}'
-> HTTP 400  (0.018371s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: missing q parameter"} 
```

## A.4 Routing / protocol
### GET /translate (wrong method)
```
$ curl http://localhost:5001/translate
-> HTTP 405  (0.013589s)
   Content-Type: text/html; charset=utf-8
   Allow: OPTIONS, POST
   body: <!doctype html> <html lang=en> <title>405 Method Not Allowed</title> <h1>Method Not Allowed</h1> <p>The method is not allowed for the requested URL.</p> 
```

### Unknown route
```
$ curl http://localhost:5001/does-not-exist
-> HTTP 404  (0.013335s)
   Content-Type: text/html; charset=utf-8
   body: <!doctype html> <html lang=en> <title>404 Not Found</title> <h1>Not Found</h1> <p>The requested URL was not found on the server. If you entered the URL manually please check your spelling and try again.</p> 
```

### CORS preflight OPTIONS /translate
```
$ curl -X OPTIONS http://localhost:5001/translate -H 'Origin: https://app.internal' -H 'Access-Control-Request-Method: POST'
-> HTTP 200  (0.030466s)
   Content-Type: text/html; charset=utf-8
   Allow: OPTIONS, POST
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: 
```

## A.5 POST /detect
### Detect
```
$ curl -X POST http://localhost:5001/detect -H 'Content-Type: application/json' -d '{"q":"Ceci est une phrase en français"}'
-> HTTP 400  (0.014813s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The browser (or proxy) sent a request that this server could not understand."} 
```

### Detect missing q
```
$ curl -X POST http://localhost:5001/detect -H 'Content-Type: application/json' -d '{}'
-> HTTP 400  (0.034234s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: missing q parameter"} 
```

## A.6 POST /suggest
### Suggest (disabled by default)
```
$ curl -X POST http://localhost:5001/suggest -H 'Content-Type: application/json' -d '{"q":"Hi","s":"Hola","source":"en","target":"es"}'
-> HTTP 403  (0.027872s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Suggestions are disabled on this server."} 
```

## A.7 File translation
### translate_file .txt
```
$ curl -X POST http://localhost:5001/translate_file -F file=@tmp/sample.txt -F source=en -F target=es
-> HTTP 200  (0.060105s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedFileUrl":"http://localhost:5001/download_file/10b16862-c8cc-4575-8233-e1b4b620306c.sample_es.txt"} 
```

### download_file (the URL returned above, no auth)
```
$ curl http://localhost:5001/download_file/10b16862-c8cc-4575-8233-e1b4b620306c.sample_es.txt
-> HTTP 200  (0.033469s)
   Content-Disposition: attachment; filename=sample_es.txt
   Content-Type: text/plain; charset=utf-8
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: Hola mundo. Este es un archivo de prueba. 
```

### download_file nonexistent
```
$ curl http://localhost:5001/download_file/does-not-exist.txt
-> HTTP 500  (0.021103s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The server encountered an internal error and was unable to complete your request. Either the server is overloaded or there is an error in the application."} 
```

### download_file path traversal (encoded)
```
$ curl http://localhost:5001/download_file/..%2F..%2Fetc%2Fpasswd
-> HTTP 404  (0.020993s)
   Content-Type: text/html; charset=utf-8
   body: <!doctype html> <html lang=en> <title>404 Not Found</title> <h1>Not Found</h1> <p>The requested URL was not found on the server. If you entered the URL manually please check your spelling and try again.</p> 
```

### translate_file unsupported extension
```
$ curl -X POST http://localhost:5001/translate_file -F file=@tmp/sample.exe -F source=en -F target=es
-> HTTP 400  (0.036074s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: file format not supported"} 
```

### translate_file missing file field
```
$ curl -X POST http://localhost:5001/translate_file -F source=en -F target=es
-> HTTP 400  (0.031745s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"The browser (or proxy) sent a request that this server could not understand."} 
```

### translate_file spoofed Host header -> URL in response
```
$ curl -X POST http://localhost:5001/translate_file -H 'Host: evil.example.com' -F file=@tmp/sample.txt -F source=en -F target=es
-> HTTP 200  (0.016501s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedFileUrl":"http://evil.example.com/download_file/fe8b2aee-ec10-425e-a0f3-384914fdf5b1.sample_es.txt"} 
```

### translate_file auto source
```
$ curl -X POST http://localhost:5001/translate_file -F file=@tmp/sample.txt -F source=auto -F target=fr
-> HTTP 200  (0.118817s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"translatedFileUrl":"http://localhost:5001/download_file/ce5a115b-9030-4fa0-9e1d-572aa7d3f186.sample_fr.txt"} 
```

## A.8 Request size
### 2 MB JSON body (no MAX_CONTENT_LENGTH; target invalid so it fails fast after parsing)
```
$ curl -X POST http://localhost:5001/translate -H 'Content-Type: application/json' --data-binary @tmp/big.json
-> HTTP 400  (0.082372s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"zz is not supported"} 
```

<!-- container errors -->
```
      1 AttributeError: 'dict' object has no attribute 'split'
      1 AttributeError: 'int' object has no attribute 'split'
      1 FileNotFoundError: [Errno 2] No such file or directory: '/tmp/libretranslate-files-translate/does-not-exist.txt'
      5 Traceback (most recent call last):
      1 TypeError: 'int' object is not iterable
      1 ValueError: invalid literal for int() with base 10: 'abc'
      1 [2026-12-11 09:14:58,406] ERROR in app: Exception on /translate [POST]
      1 [2026-12-11 09:15:01,389] ERROR in app: Exception on /translate [POST]
      1 [2026-12-11 09:15:02,312] ERROR in app: Exception on /translate [POST]
      1 [2026-12-11 09:15:03,019] ERROR in app: Exception on /translate [POST]
      1 [2026-12-11 09:15:12,625] ERROR in app: Exception on /download_file/does-not-exist.txt [GET]
```
