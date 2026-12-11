## B.2b Per-key char limit (fresh text, no cache)
### K_SMALL (50 chars), new 66-char text
```
$ curl -X POST http://localhost:5002/translate -H 'Content-Type: application/json' -d '{"q":"My cat sleeps on the warm windowsill every single sunny afternoon.","source":"en","target":"es","api_key":"23cc226a-eb34-4d02-ad20-47fe9e6e89d4"}'
-> HTTP 400  (0.013691s)
   Content-Type: application/json
   Access-Control-Allow-Origin: *
   Access-Control-Allow-Credentials: true
   body: {"error":"Invalid request: request (66) exceeds text limit (50)"} 
```

## B.5b Batch cost with distinct texts (K_COST = 5/min)
```
batch of 3 (#1) -> 200
batch of 3 (#2) -> 200
batch of 3 (#3) -> 200
```
Same thing with a cached batch (key K_COST2 = 5/min), first warm the cache with another key:
```
cached batch of 3 (#1) -> 200
cached batch of 3 (#2) -> 200
cached batch of 3 (#3) -> 200
cached batch of 3 (#4) -> 200
cached batch of 3 (#5) -> 200
cached batch of 3 (#6) -> 429
```

## B.8b Revocation vs. 30s key lookup cache
```
use K_REV            -> 200
removed K_REV, t=0s  -> 200
t=31s                -> 403
```

## B.8c Newly created key vs. negative lookup cache
```
use unknown key K_NEG        -> 403
created K_NEG, t=0s          -> 403
t=31s                        -> 200
```
