## B.5c Batch cost overflow (key limit 5/min, no cache, batch limit off)
Key K5: 10 consecutive batches of 10 distinct texts (cost 10 each > limit 5):
```
200 200 200 200 200 200 200 200 200 200 
then 6 single requests with the same key:
200 200 200 200 200 429 
```
Key K5b: 4 singles (count=4), then batches of 3:
```
200 200 200 200 | 200 200 200 200 200 
```
