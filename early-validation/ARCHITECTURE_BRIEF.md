# Architecture brief: LibreTranslate as an internal multi-tenant translation gateway on Kubernetes

**Status:** v1.1. Section 10 adds every test run so far and its results. All 12 open decisions were settled on 2026-12-11 by accepting the draft defaults (section 7). One input is still missing and blocks sizing: Q5, traffic and SLOs. Section 9 lists what the defaults commit us to.
**Date:** 2026-12-11
**Inputs:**
- static review of `main@343d953`
- live curl validation ([API_VALIDATION.md](API_VALIDATION.md), findings F1–F18)
- library source inspected inside the image (Flask-Limiter 2.6.3, argostranslate)
- black-box HTTPS suite, Phase 0 ([../blackbox-tests/](../blackbox-tests/)): 22/22 passed
- testability probes of `create_app()` and the CI model-cache proposal ([ci/](ci/))

**Scenario:** LibreTranslate runs on Kubernetes as **N replicas** (pods) behind a load balancer and ingress. Each pod runs gunicorn with **W worker processes** (`LT_THREADS`, default 4). The service is shared by several internal tenants.

Evidence tags: **[V-xx]** = confirmed live (section of API_VALIDATION.md). **[C]** = from the code, file:line given. **[L]** = from library source inside the image.

---

## 1. Summary

LibreTranslate was designed as **one public server that protects itself**. Its policy state (rate limits, bans, key cache, cache, secrets, uploaded files) lives in memory or on local disk by default. Even its Redis options don't cover everything (API keys, files and models stay local). Once you run **N × W processes**, almost every safeguard either stops working or multiplies:
- limits are enforced at up to N×W times the configured value;
- bans and key revocations reach some processes and not others;
- file downloads fail when the load balancer sends them to a different pod;
- each pod runs its own copy of the "single primary" background jobs.

On top of that, the live tests found enforcement bugs that hold **even on a single process**:
- batch cost bypasses the limit (F1);
- cache hits bypass the character limit (F2);
- anonymous access works with keys enabled (F4);
- a key service outage becomes 403 (F6).

**Recommendation (adopted, see decision D11):** treat LibreTranslate as a **stateless internal translation worker pool**, and move all tenant policy (identity, quotas, limits, fairness, audit, error contract) into a **gateway layer in front of it**. Turn off LibreTranslate's own keys, limits, flood protection, secrets and web UI in production. This avoids maintaining an AGPL fork just to fix F1, F2, F4 and F6, and it gives one place to enforce policy consistently across replicas.

---

## 2. State inventory: where state lives and how it behaves across N pods × W workers

| State | Default location | Behaviour with N×W processes | Failure mode | Evidence |
|---|---|---|---|---|
| Rate-limit counters | `LT_REQ_LIMIT_STORAGE=memory://`, **per worker** | Effective limit ≈ limit × W × N, and depends on which worker the load balancer happens to pick | Tenants get far more than their quota; capacity planning based on limits is meaningless | [V-D] 5/min let 20 of 40 through with W=4; [C] app.py:283 |
| Flood/ban counters | `LT_SHARED_STORAGE=memory://`, set up in the gunicorn master before workers fork → **a copy per worker** | A ban only exists in the worker that recorded it | Inconsistent bans; with Redis, bans become global **per IP**, so one tenant behind the shared proxy IP gets everyone banned | [V-C.3]; [C] gunicorn_conf.py, flood.py |
| Translation cache | shared storage (memory per worker, or Redis) | Per-worker cache in memory; in Redis it's shared by all tenants, with no model version in the key | Skips char limits and cost [V-B.3, B.5b]; serves stale output after a model upgrade (7-day TTL); data shared between tenants | [C] cache.py:25 |
| API key database | SQLite `db/api_keys.db` **on each pod's filesystem** | `ltmanage keys add` on one pod is invisible to the others; SQLite on a shared RWX volume risks lock contention and corruption | Key accepted on pod A, rejected on pod B | [C] api_keys.py:30 |
| Key lookup cache | per worker: 30 s (local DB), 600 s (remote) | Revocation and creation apply at different moments in each worker | A revoked key keeps working for 30 s, or **10 min** with the remote DB; new keys are rejected for 30 s | [V-B.8b/c]; [C] api_keys.py:14,90 |
| Background jobs (`forgive_banned` every 10 min, `rotate_secrets` every 30 min) | APScheduler in **every pod's** gunicorn master | N pods each run the "primary" job. `--secondary` exists but one Deployment can't make only one pod primary | Bans are forgiven N× faster; secrets rotate N× per period, so web UI clients fail | [C] scheduler.py:16-20 |
| Uploaded and translated files | `/tmp/libretranslate-files-translate` **on each pod**, cleaned every 30 min | Download URL is served by whichever pod the load balancer picks | **The download is a 500 on every other pod** (missing file → FileNotFoundError); files are lost on pod restart; ephemeral-storage evictions | [V-A.7] missing file → 500; [C] app.py:72,1079 |
| Language models | in the image, or **downloaded at boot** into `~/.local` | Each pod (and each worker, if fewer than 2 packages are installed) downloads independently; `LT_UPDATE_MODELS` lets pods drift to different versions | Slow cold starts; outbound internet needed at boot; replicas give different translations | [C] init.py:7-20 |
| Models in memory | loaded on first use, **per worker process** | Memory ≈ W × loaded model pairs per pod; reloaded on every worker recycle (`--max-requests 250`, no jitter) | OOMKills; latency spikes on first use and after recycles | [C] entrypoint.sh:57; [V-A.2] first call 0.15 s vs 0.01 s |
| Prometheus metrics | multiprocess folder per pod | Aggregates within a pod only; scraping through the load balancer shows a random pod; raw keys and IPs as labels | Misleading dashboards; leaked keys; label cardinality blow-up | [V-B.9] |
| Secrets for the web UI | shared storage | Per worker in memory; rotated by N pods | Web UI breaks | [C] secret.py |

---

## 3. Risk register: failure modes to investigate, and safeguards

Likelihood (L) and impact (I) are H/M/L for the multi-replica internal gateway scenario.

### 3.1 Shared state

| ID | Failure mode | L/I | How to investigate before production | Safeguard |
|---|---|---|---|---|
| S1 | Policy state in memory per worker (limits, bans, cache) | H/H | Deploy 3 pods × 4 workers in kind/k3d; repeat test suite D through the ingress | Externalize every counter to Redis, or better, enforce it in the gateway (section 5); never run more than one worker or pod with `memory://` |
| S2 | Redis becomes a single point of failure. **Flask-Limiter has `SWALLOW_ERRORS=False` and no in-memory fallback**, so a Redis outage turns every limited request into a 500. `storage.setup()` pings Redis at boot, so pods crash-loop while Redis is down | H/H | Kill Redis under load; restart pods while Redis is down; measure the error rate and recovery | Highly available Redis (Sentinel, cluster, or managed); an explicit **fail-open or fail-closed** decision (section 8, Q4); timeouts and circuit breaker in the gateway; separate Redis for counters vs cache |
| S3 | Rate-limit counters get **evicted**. The cache (gzip blobs, 7-day TTL, unbounded) shares Redis with the counters; `allkeys-lru` would evict counters and reset quotas | M/H | Fill the cache past `maxmemory`; check counter keys survive | Separate Redis instances, or `noeviction` plus a size cap for counters; cap the cache or put it elsewhere |
| S4 | Files stored per pod (download goes to a different pod) | H/M | 3 pods: translate a file, then fetch the URL 10 times | v1: **turn off file translation**, or use sticky sessions for `/download_file`. Target: async jobs in object storage, scoped to the tenant, with signed short-lived URLs |
| S5 | Background jobs duplicated across pods | H/M | Run 3 pods with Redis and watch `secret_*` and `banned` change over time | Turn off flood protection and secrets (the gateway owns abuse control), or run the jobs as one CronJob or a separate `--secondary=false` single-replica Deployment |
| S6 | Shared cache between tenants with no model version in the key | M/M | Upgrade a model with the cache on; compare outputs | Turn off the LibreTranslate cache in production; if caching is needed, do it in the gateway with `tenant + model_version + params` in the key, subject to the data-handling decision (Q8) |

### 3.2 API keys and authentication

| ID | Failure mode | L/I | How to investigate | Safeguard |
|---|---|---|---|---|
| K1 | Anonymous access when keys are on | H/H | [V-B.1] confirmed | Gateway rejects requests without credentials with 401; pods reachable only from the gateway (NetworkPolicy) |
| K2 | Key database differs per pod (SQLite on local disk) | H/H | Add a key on pod A; call through the load balancer 20 times | Never use SQLite in multi-pod setups; one central identity source (IdP or key service) that the gateway reads |
| K3 | Key service outage looks like "Invalid API key" (403); a slow service blocks workers for up to 60 s | M/H | [V-C.2] confirmed for refused connections; test the slow/blackhole case | Gateway: short timeouts, 503 + `Retry-After` on dependency failure, cache last-known-good keys with a bounded lifetime |
| K4 | Revocation lag of 30 s per worker, 10 min with the remote DB | H/M | [V-B.8b] confirmed | Decide the revocation SLA (Q2); short-lived tokens (JWT, a few minutes) or push-based invalidation |
| K5 | Key in body or query string ends up in access logs, ingress logs and APM | H/M | grep ingress and gunicorn logs after test traffic | Header-only credentials (`Authorization`), stripped by the gateway before forwarding; log scrubbing |
| K6 | Raw keys as Prometheus labels; the sample k8s.yaml stores the key in a **ConfigMap** under `TRANSLATE_KEY` (an env var LibreTranslate never reads) | H/M | [V-B.9] confirmed; read k8s.yaml | Metrics labelled by **tenant id**, not key; Secrets in a secret store (External Secrets/Vault); delete the unused env var |
| K7 | Keys stored in plain text (SQLite) with no owner, scope, expiry or audit | H/M | Code review | Hashed keys with tenant, scopes, expiry and created-by fields; audit log of usage and admin actions |

### 3.3 Rate-limit enforcement

| ID | Failure mode | L/I | How to investigate | Safeguard |
|---|---|---|---|---|
| R1 | **Batch cost overflow is never charged.** Pre-check at cost 1, then an all-or-nothing deduction after the request [L] | H/H | [V-B.5c] confirmed: 100 texts on a 5/min key | Charge **before** running, atomically (Redis Lua token bucket), using the real cost (characters × items), with a refund or reconciliation on failure |
| R2 | Cache hits skip the char limit and cost 1 | H/M | [V-B.3, B.5b] confirmed | Gateway charges the same whether or not the result is cached (or a deliberate discount), checked before any cache lookup |
| R3 | Limits counted per worker and per pod | H/H | [V-D] confirmed | One central limiter (gateway + Redis); load-test through the real load balancer with N≥3 |
| R4 | Per-IP keying and bans behind a load balancer: every client looks like the ingress IP; with `--trust-forwarded-for`, the **first** `X-Forwarded-For` value is used, and the client controls it, so it can be spoofed to dodge limits or get another IP banned [C app.py:253] | H/H | Send a fake `X-Forwarded-For` through the ingress; watch limiter keys and bans | Never key on IP for tenants; key on the authenticated tenant; if IP is needed, take the right-most trusted hop and set the ingress to overwrite XFF |
| R5 | Requests limited, but not characters or concurrency. One tenant can send max-size batches or long files and hold every worker | H/H | Concurrency soak test: tenant A floods batches while tenant B measures p95 | Per-tenant **concurrency** caps, **characters per minute/day**, max body size, batch × char product limit, fair queueing |
| R6 | No `Retry-After` or rate-limit headers; failed requests use up quota | H/M | [V-B.4, B.6] confirmed | Standard headers (`RateLimit-*`, `Retry-After`); decide whether 4xx requests count (Q3) |
| R7 | 429s trigger client retry storms with no backoff guidance | M/M | Chaos test with a naive client | `Retry-After` + documented client SDK backoff with jitter; gateway-level shedding |

### 3.4 Model initialization and lifecycle

| ID | Failure mode | L/I | How to investigate | Safeguard |
|---|---|---|---|---|
| M1 | Models downloaded at boot from the public Argos index. Without outbound internet, or if the index is rate-limited, the failure is **swallowed** ("normal if you're offline"); the app then hits `languages[0]` on an empty list and crash-loops [C init.py:15, app.py:220] | H/H | Start a pod with egress blocked and no baked models | **Bake pinned models into the image** (`with_models=true`, explicit `models=`); no egress needed at runtime; `LT_UPDATE_MODELS=false` |
| M2 | Model version drift between replicas (`LT_UPDATE_MODELS`, different image builds, `:latest`) | M/H | Compare `/languages` and output for a fixed text across pods | Immutable image tags by digest; model manifest (pair, version, checksum) exposed on an info endpoint; translation cache key includes the model version |
| M3 | Readiness reports ready before the models work. `/health` only returns `{"status":"ok"}`, and `healthcheck.py` **passes while booting** (`/tmp/booting.flag`) | H/M | Watch probe status versus first-translate latency during rollout | Startup probe (long), readiness = a **real warm-up translation** for each configured pair (or a custom `/ready`), liveness = a cheap `/health` |
| M4 | Models load lazily **per worker**; the first request per worker per pair is slow; `--max-requests 250` with no jitter recycles all workers in lockstep and reloads models | H/M | Measure p99 over a 30-min soak; correlate with worker recycles | Warm all pairs at worker start (`post_fork` hook); `--max-requests-jitter`; or a higher limit if there's no memory leak |
| M5 | Memory ≈ W × the models in use. The sample manifest gives **1 Gi** for 17 languages; OOMKill under mixed language traffic | H/H | Profile RSS per worker across all pairs; mixed-language load test | Size W and memory from measurements; fewer languages per pool (pools per language group, routed by the gateway); memory request = limit |
| M6 | Large image with all models means slow pulls on new nodes, so autoscaling lags | M/M | Time a pull on a fresh node | Language-group images; pre-pulled images or node image caching; keep a warm minimum of replicas |

### 3.5 Request routing

| ID | Failure mode | L/I | How to investigate | Safeguard |
|---|---|---|---|---|
| T1 | Timeouts don't match: gunicorn `--timeout 2400`, ingress-nginx defaults to 60 s, cloud load balancers often idle out at 60 s. The client gets a 504 while the pod keeps working; the client retries, so the work is duplicated and possibly charged twice | H/H | Translate a large file or batch through the full chain; record each hop's timeout | One deadline from end to end (client < gateway < ingress < gunicorn), sync requests capped (e.g. 30 s); long work goes async; idempotency keys |
| T2 | Round-robin over sync workers: long requests pile up on one pod while others sit idle; queueing in the kernel backlog is invisible | H/M | Mixed long/short load test with per-pod in-flight metrics | Least-request load balancing; per-pod concurrency = W, with a gateway queue (or 503) instead of the socket backlog; `--backlog` tuned |
| T3 | `/download_file` lands on a different pod (S4) | H/M | See S4 | See S4 |
| T4 | Download URLs built from the `Host` header and the request scheme: spoofable host [V-A.7], and **`http://` behind TLS-terminating ingress** (no ProxyFix) | H/M | Check `translatedFileUrl` through the ingress | Gateway builds public URLs; `ProxyFix` with a trusted hop count; `Host` allow-list at the ingress |
| T5 | Rolling updates and scale-down cut off requests in flight: default grace period 30 s, no preStop, long requests | H/M | `kubectl rollout restart` under load; count 5xx | preStop sleep (so the load balancer deregisters first), `terminationGracePeriodSeconds` ≥ max sync deadline, gunicorn `--graceful-timeout`, PodDisruptionBudget, maxUnavailable=0 |
| T6 | Per-pod endpoints scraped through the load balancer (`/metrics`) | H/L | Scrape the Service twice and compare | ServiceMonitor scraping each pod; `/metrics` not exposed through the ingress |
| T7 | Pods reachable directly, bypassing the gateway | M/H | Port-forward or call a pod from another namespace | NetworkPolicy so only gateway pods can reach LibreTranslate; no Ingress for LibreTranslate itself |

### 3.6 Resource contention

| ID | Failure mode | L/I | How to investigate | Safeguard |
|---|---|---|---|---|
| C1 | CPU throttling: the sample gives a 500m limit to W=4 workers. CFS throttling inflates latency without showing as "high CPU" | H/H | Measure `container_cpu_cfs_throttled_periods_total` under load | CPU request = W cores (`OMP_NUM_THREADS=1` is forced, so one core per worker), no CPU limit or limit = request; W set to the CPU request |
| C2 | Noisy neighbours: one tenant's big batch, PDF or auto-detect traffic takes every worker in a pod; there's no isolation between tenants | H/H | Two-tenant soak test (see R5) | Gateway: per-tenant concurrency and character budgets, priority classes, optional dedicated pools for critical tenants |
| C3 | Autoscaler on CPU reacts late: new pods need image pull + model load + warm-up; scale-down kills work in flight | H/M | Step-load test; measure the time until a new pod is serving | Scale on in-flight requests or queue depth (KEDA/custom metrics); `minReplicas` sized for the baseline; scale-down stabilization window |
| C4 | Ephemeral storage: uploads and outputs in the container filesystem; a 5 MB+ PDF can expand a lot; eviction kills the pod | M/M | Upload many files at once; watch `ephemeral-storage` | Turn off files (v1) or use object storage; `ephemeral-storage` requests and limits; emptyDir with `sizeLimit` |
| C5 | Unbounded request bodies (no `MAX_CONTENT_LENGTH`) [V-A.8]; only the ingress `proxy-body-size` protects the pods | M/M | Send 50 MB to the gateway and to a pod directly | Size limits at the gateway and the ingress, plus `MAX_CONTENT_LENGTH` in the app if it's patched |
| C6 | Shared Redis hot spot (limiter + cache + bans) under burst traffic | M/M | Redis latency and CPU during load test | Separate Redis roles; pipelined Lua; set the limiter to fail fast |
| C7 | Node co-location: replicas on the same node or zone are lost together | M/H | Drain a node; check how many replicas remain | `topologySpreadConstraints` across nodes and zones; anti-affinity; PodDisruptionBudget |

### 3.7 Cross-cutting

| ID | Risk | Safeguard |
|---|---|---|
| X1 | **Error contract:** 500s on bad input types [V-A.3], HTML 404/405/401, "key required" returned as 400, raw exception text in `translate_file` 500s | Gateway validates against a schema and maps errors to one JSON envelope `{code, message, request_id}` |
| X2 | **CORS:** `*` together with credentials [V-A.4] | No browser access in v1, or a CORS allow-list at the gateway |
| X3 | **Observability:** no request id, no tenant dimension, no structured logs | Gateway emits per-tenant RED metrics, usage events (characters, pair, model version), traces, a propagated `X-Request-Id` |
| X4 | **Licence:** AGPL-3.0, so patches to LibreTranslate served over a network carry source obligations | Prefer an unmodified upstream image plus our own gateway; get legal review before forking |
| X5 | **Web UI, Swagger, `/suggest`** expose surface area that isn't needed | `LT_DISABLE_WEB_UI=true`, `LT_HIDE_API=true`, suggestions off; don't route these paths at the gateway |

---

## 4. Pre-production investigation plan (experiments)

Run on a kind/k3d cluster with the production-like topology: **3 replicas × 4 workers, ingress-nginx, Redis, the gateway (once chosen)**. Each experiment has a pass criterion.

| # | Experiment | Covers | Pass criterion |
|---|---|---|---|
| E1 | Re-run the API_VALIDATION suites through the ingress with N=3 | S1, R3, K2, T3 | Limits within ±10 % of the configured value; no key or file inconsistency |
| E2 | Kill Redis for 60 s under 50 RPS; restart pods while Redis is down | S2 | Behaviour matches the fail-open/closed decision; no crash-loop; recovery in under 30 s |
| E3 | Fill Redis to `maxmemory` with cache entries | S3 | No rate-limit counter evicted |
| E4 | Batch and cache bypass attempts (B.5c, B.3) against the gateway | R1, R2 | Charged cost equals real cost |
| E5 | Spoofed `X-Forwarded-For` via the ingress | R4 | No effect on limits or bans |
| E6 | Two-tenant noisy-neighbour soak (A: max batches; B: steady small requests) | R5, C2 | B's p95 within its SLO; A throttled |
| E7 | Rolling restart and node drain under load | T5, C7 | 0 failed requests within the deadline |
| E8 | Large request through the full chain | T1 | A clear timeout error at the gateway; no orphaned pod work; no double charge |
| E9 | Cold start with egress blocked; time from scale-up to serving | M1, M3, M6, C3 | Pod Ready only after warm-up; time-to-serve under the target (Q12) |
| E10 | 30-minute mixed-language soak; per-worker RSS and p99 | M4, M5 | No OOMKill; no p99 spikes from worker recycles beyond the target |
| E11 | Key revocation through the load balancer | K4 | Revoked within the agreed SLA on all pods |
| E12 | CPU throttling profile with request = limit = W | C1 | Throttled periods under 5 % at target load |

---

## 5. Target architecture

```
             internal backend services (no browsers, D2)
                              │  Authorization: Bearer <JWT|key>
                              ▼
                   Internal LB / Ingress  (TLS, body-size cap, XFF overwrite)
                              │
                              ▼
   ┌───────────────── Translation Gateway (stateless, N≥2) ─────────────────┐
   │ authN → tenant resolve → schema validation → quota/concurrency charge  │
   │ (Redis Lua, before execution) → route to pool → error envelope,        │
   │ Retry-After, request-id, usage events, per-tenant metrics, audit       │
   └───────────────┬───────────────────────────────┬───────────────────────┘
                   │ (NetworkPolicy: gateway only) │ (later, not v1: D7)
                   ▼                               ▼
   LibreTranslate worker pool(s)            other engines
   • pinned image digest, models baked in
   • keys / limits / flood / cache / UI OFF
   • readiness = warm-up translation
   • HPA on in-flight, PDB, topology spread
                   │
   Redis (HA): quotas & concurrency only (noeviction, D5/D9)
   (v2, not v1: object storage + queue for async file jobs, D6)
```

**Why a gateway rather than patching LibreTranslate:**
- F1, F2, F4, F6, R4 and K5 can all be fixed in one place we own.
- LibreTranslate stays an unmodified upstream image, which avoids the AGPL fork question.
- It's the natural place to add other engines later, if that's on the roadmap.

**Gateway build options to choose from** (not yet decided; this is the next design decision):
- (a) an off-the-shelf API gateway (Kong, APISIX or Envoy plus a rate-limit service) with custom plugins for character-based cost;
- (b) a thin custom service (e.g. FastAPI or Go) of a few hundred lines.

---

## 6. Safeguards checklist

**Must have before production**
- [ ] All tenant policy enforced centrally (gateway + HA Redis); LibreTranslate `LT_API_KEYS`, `LT_REQ_LIMIT*`, flood and secret settings **off** in pods
- [ ] Header-based credentials; 401 for anonymous; keys hashed; revocation SLA met
- [ ] Cost charged before execution, atomically, by characters × items; cache hits charged
- [ ] Per-tenant concurrency cap and max body, batch and character sizes
- [ ] Explicit fail-open or fail-closed behaviour when Redis or the identity provider is down; returns 503 + `Retry-After`, never 403 or 500
- [ ] NetworkPolicy: only the gateway can reach LibreTranslate pods
- [ ] Pinned image digest with models baked in; no runtime model download; model manifest exposed
- [ ] Startup, readiness (warm-up) and liveness probes; preStop + graceful termination; PodDisruptionBudget; topology spread
- [ ] CPU request = workers, memory sized from measured per-worker RSS; no CPU throttling
- [ ] One end-to-end timeout budget; idempotency keys
- [ ] File translation off (`LT_DISABLE_FILES_TRANSLATION=true`; file paths not routed), per D6
- [ ] LibreTranslate translation cache off; no text in logs, traces or metrics (D8, D9)
- [ ] HA Redis in place; gateway returns 503 + `Retry-After` when Redis or the key store is down (D5, P2, P3)
- [ ] Shadow-mode quota period completed and quota values set from observed usage (P1)
- [ ] Web UI, Swagger, `/suggest` and `/metrics` not reachable through the ingress; metrics without keys or IPs
- [ ] Experiments E1–E12 passed

**Should have**
- [ ] Async file jobs (queue + object storage + signed URLs)
- [ ] Language-group pools routed by the gateway
- [ ] Autoscaling on in-flight requests or queue depth; warm minimum of replicas
- [ ] Per-tenant usage reporting and budgets; audit log
- [ ] Cache with tenant and model version in the key (if data policy allows)

---

## 7. Decisions (defaults accepted on 2026-12-11)

These were the draft defaults and are now the working decisions. Each is an assumption to confirm with the owner shown before go-live; changing one reopens the sections listed.

| # | Decision | Confirm with | Reopens |
|---|---|---|---|
| D1 | **Tenants are internal teams**, fewer than 50 at launch; **fair share**, no dedicated pools in v1 | Platform / product owner | 3.6 C2, 5 |
| D2 | **Callers are backend services only.** No browsers, web UI, Swagger or CORS | Client teams | 3.7 X2, X5 |
| D3 | **Static API keys in the `Authorization` header**, issued by the gateway team, stored hashed, with expiry; **revocation applies within 60 s or less** | Security | 3.2 |
| D4 | **Quotas limit characters per minute plus concurrent requests per tenant**, enforced as **hard** limits. Cache hits count (moot under D9); requests rejected for bad input don't | Product owner | 3.3 |
| D5 | **Fail closed.** If Redis or the key store is down, the gateway returns **503 + `Retry-After`**, never unmetered traffic | Service owner + security | 3.1 S2, 3.2 K3 |
| D6 | **No file translation in v1.** `LT_DISABLE_FILES_TRANSLATION=true`, and `/translate_file` and `/download_file` aren't routed | Client teams | 3.1 S4, 3.5 T3/T4, 3.6 C4 |
| D7 | **Argos (LibreTranslate) is the only engine in v1.** The gateway's API and code are engine-agnostic so other providers can be added later | Product owner | 5 |
| D8 | **No caching, logging or tracing of source or translated text.** Logs and metrics are metadata only (tenant, pair, character count, latency, status, model version, request id) | Data protection | 3.1 S6, 3.7 X3 |
| D9 | **LibreTranslate's translation cache is off**, and the gateway has no translation cache in v1 (follows from D8) | — | 3.1 S6, 3.3 R2 |
| D10 | **5–10 language pairs**, models **pinned** in the image, upgraded **quarterly** through a new image digest | Product owner | 3.4 |
| D11 | **LibreTranslate stays an unmodified upstream image.** No fork; every fix goes in the gateway or the deployment | Legal / engineering lead | 5, 3.7 X4 |
| D12 | **Managed Kubernetes (AKS or EKS) with ingress-nginx and managed HA Redis, CPU only.** At least 3 replicas, a new pod serving within 3 minutes, no scale-to-zero | Platform team | 3.5, 3.6 |
| — | **Traffic and SLOs (Q5): no data yet.** Sizing, worker counts, autoscaling thresholds and quota values stay **TBD** until measured (section 9, P1) | Tenants + service owner | 3.6, 4, 6 |

## 8. Questions asked (the grill)

All answered by accepting the default (see section 7), except Q5, which has no data yet.

| # | Question | What it changes | Answer |
|---|---|---|---|
| Q1 | What exactly is a tenant (team, product, end customer)? How many at launch and in 12 months? Do any need hard isolation (dedicated pool), or is a fair share enough? | Pools, quotas, noisy-neighbour design (C2, R5) | Teams; fewer than 50; fair share |
| Q2 | How do callers authenticate: company IdP (OIDC client credentials or mTLS through a mesh) or static keys? Who issues, rotates and revokes, and **how fast must revocation apply**? | K2–K7, gateway build | Header keys; 60 s or less |
| Q3 | What do quotas limit (requests, characters, cost) and over what windows? Hard rejection or soft alerts? Do failed requests and cache hits count? | R1, R2, R5, R6 | Characters/min + concurrency; hard; failures don't count, cache hits do |
| Q4 | When Redis or the IdP is down: **fail open** (serve unmetered) or **fail closed** (503)? Who signs off on that? | S2, K3 | Fail closed |
| Q5 | Traffic profile and SLOs: peak RPS, typical and maximum characters per request, batch size; p95 latency target for sync text; availability target | Sizing, timeouts (T1), autoscaling (C3) | **Still open.** No data; see P1 |
| Q6 | Is file translation in v1? If yes, maximum size and formats, and is async acceptable to callers? | S4, T1, C4 | Not in v1 |
| Q7 | Argos only, or LLM or other providers behind the same API later? | Whether LibreTranslate *is* the gateway or one backend (section 5) | Argos only for now, gateway kept engine-agnostic |
| Q8 | Data handling: can source text be cached, logged or traced? Any confidential or regulated content? Retention? Is a cache shared between tenants acceptable? | S6, X3, cache design | No caching or logging of text |
| Q9 | Which languages and pairs at launch? Do you need reproducible output (pinned model versions)? Upgrade cadence and who approves model changes? | M1, M2, M5, M6 | 5–10 pairs, pinned, quarterly |
| Q10 | Are we allowed to fork and patch LibreTranslate (AGPL), or must it remain an unmodified upstream black box? | Fix in LibreTranslate vs in the gateway | Unmodified |
| Q11 | Platform: which Kubernetes (EKS, AKS, GKE, on-prem), which load balancer and its idle timeout, ingress controller, service mesh? Managed HA Redis available? GPU nodes? | T1, T5, S2, sizing | AKS/EKS, ingress-nginx, managed Redis, CPU only |
| Q12 | Capacity and cost: maximum replicas and budget; acceptable time-to-serve for a new pod; is scale-to-zero allowed? | C3, M6 | 3 replicas minimum; under 3 min; no scale-to-zero |

---

## 9. What the decisions commit us to (pushback)

Accepting the defaults is a reasonable start, but several of them carry obligations or pull against each other. Each item has an owner action.

| # | Tension | Why it matters | Resolution adopted in this brief |
|---|---|---|---|
| P1 | **Hard quotas (D4) with no traffic data (Q5)** | Any quota value we pick now is a guess. Too low rejects legitimate tenants on day one; too high protects nothing | Run the gateway in **shadow mode for 2 weeks**: count and report per-tenant usage, log would-be rejections, reject nothing. Then set quotas from the observed p99 plus headroom and switch to hard. Concurrency caps (which protect the pods) are enforced from day one |
| P2 | **Fail closed (D5) makes Redis part of the critical path** | Gateway availability can be no better than Redis availability. A single-node Redis means every Redis blip is a full outage | Managed **HA Redis** (replica + automatic failover) is a go-live requirement, with its SLO at least the gateway's. Redis used **only** for quotas and concurrency (no cache under D9), `noeviction`. Gateway uses short Redis timeouts (≤50 ms) and returns 503 + `Retry-After` |
| P3 | **Fail closed on the key store vs 60 s revocation (D3)** | Calling the key store on every request makes it a second single point of failure; caching keys delays revocation | Gateway caches **successful** key lookups for **≤30 s** and doesn't cache failures. A key store outage is survivable for up to 30 s for active keys, then fails closed. Revocation takes effect within 30 s (inside the 60 s target) |
| P4 | **Static keys (D3) at fewer than 50 tenants** | Fine to start, but keys leak and need rotation without downtime | Each tenant can hold **two active keys** for overlap during rotation; mandatory expiry (e.g. 180 days); keys shown once and stored hashed; admin actions audited. Moving to IdP tokens later only changes the gateway |
| P5 | **No text logging (D8) vs supportability** | Without text, translation-quality complaints can't be reproduced from logs | Logs carry the request id, pair, character count and model version. Tenants reproduce issues by resending with that context; any text capture needs an explicit, time-limited data-protection exception |
| P6 | **5–10 pinned pairs (D10) on Argos** | Pairs that don't include English pivot through English: two model runs, roughly double the latency and lower quality (seen live: es→fr 0.65 s vs 0.15 s direct). Every pair adds memory in every worker | Choose the pair list deliberately; measure pivot latency and quality; size memory per worker from measurement; split into language-group pools if one pool grows too large |
| P7 | **Unmodified upstream (D11) vs the must-haves** | Several fixes would normally be code changes | All achievable without forking: schema validation, body limits, error envelope and quota charging in the gateway; readiness warm-up as an **exec probe** script inside the pod that translates one sentence per pair; LibreTranslate's own keys, limits, flood protection, cache, files and UI turned off by env vars |
| P8 | **Engine-agnostic gateway (D7) vs LibreTranslate-shaped clients** | If the gateway simply mirrors LibreTranslate's API and error strings, adding a second engine later breaks clients | Gateway exposes its own v1 contract: LibreTranslate-compatible request fields (`q`, `source`, `target`, `format`, `alternatives`, `glossary`), header auth, its own error envelope `{code, message, request_id}`, and engine and model version in the response metadata |
| P9 | **Quarterly model upgrades (D10)** | New models change output for every tenant at once | Upgrades ship as a new image digest, canaried on one pool or replica first, with output diffs on a fixed test set, and announced to tenants with the model version visible in responses |
| P10 | **Platform assumed, not verified (D12)** | Load balancer idle timeouts, ingress defaults and Redis offerings differ between AKS and EKS and drive T1 and S2 | Platform team confirms the cluster, LB idle timeout and Redis tier before experiments E2, E7 and E8 |

### Remaining open item

- **Q5, traffic and SLOs.** Needed to finish: replicas, workers per pod, CPU and memory requests, the autoscaling metric and thresholds, the sync deadline and the quota values. Two inputs close it:
  1. **A capacity benchmark:** throughput and latency per worker for each chosen pair and request size, on the target node type.
  2. **Expected demand from each launch tenant:** peak RPS and characters per request.

  Shadow mode (P1) then validates both against real traffic.

### Effect on the risk register

| Risk | Effect of the decisions |
|---|---|
| S4, T3, T4, C4 (files) | **Avoided in v1** by D6; reopen if file translation is added |
| S6, R2 (translation cache) | **Avoided** by D8 and D9 |
| X2, X5 (CORS, web UI, Swagger) | **Avoided** by D2: UI off, API docs hidden, no CORS |
| S2, K3 (Redis and key store outages) | **Defined:** fail closed with 503, requires HA Redis (P2, P3) |
| K2–K7 (keys) | **Owned by the gateway:** header keys, hashed, expiring, ≤30 s cache |
| R1, R3, R4, R5 (limits) | **Owned by the gateway:** atomic pre-charge in Redis by characters, concurrency caps, keyed by tenant, never by IP |
| M1–M6 (models) | **Pinned in the image** (D10); probes and sizing still to implement and measure |
| C1, C3 (CPU, autoscaling) | **Blocked on Q5** for numbers; design is set (CPU request = workers, scale on in-flight requests) |

---

## 10. Tests run so far, and their results

Everything below ran on 2026-12-11 against local Docker containers built from `main@343d953`, with only en, es and fr models. None of it ran on Kubernetes: that is experiments E1–E12. Raw output is kept as it was printed, with only dependency warnings removed.

### 10.1 What exists

| Suite | What it checks | How it talks to LibreTranslate | Where |
|---|---|---|---|
| **A**: defaults | Every route, status code and error shape with the default config | curl over plain HTTP, one container | [scripts/test_a.sh](scripts/test_a.sh), [results_a.md](results/results_a.md), [results_a2.md](results/results_a2.md) (UTF-8 re-run) |
| **B**: keys and limits | API keys, per-key limits, char and batch limits, cache, revocation, metrics | curl, `LT_API_KEYS=true`, keys made with `ltmanage` | [test_b.sh](scripts/test_b.sh), [test_b2.sh](scripts/test_b2.sh), [test_b3.sh](scripts/test_b3.sh), [results_b.md](results/results_b.md), [results_b2.md](results/results_b2.md), [results_b3.md](results/results_b3.md) |
| **C**: lockdown modes | `require_api_key_origin`, an unreachable remote key service, flood bans | curl | [test_cd.sh](scripts/test_cd.sh), [results_cd.md](results/results_cd.md) |
| **D**: workers | Rate limits with 4 gunicorn workers and `memory://` | curl, 40 parallel requests | [test_cd.sh](scripts/test_cd.sh), [results_cd.md](results/results_cd.md) |
| **Black-box Phase 0** | Transport: HTTPS only, certificate checks, TLS ≥ 1.2, CORS, JSON content types, the suite's own config guards | pytest from a container that can reach only the Caddy proxy, with a private CA and handed-over keys | [../blackbox-tests/](../blackbox-tests/) (`tests/test_00_transport.py`), plan in its PLAN.md |
| **create_app probes** | Whether the app can be built more than once in one process, as tests need | Python inside the image | Section 10.4 |
| **CI cache check** | Whether models mounted read-only and offline are enough to translate | `docker run --network none` | Section 10.5, [ci/README.md](ci/README.md) |

Findings F1–F18 and the full status-code matrix are in [API_VALIDATION.md](API_VALIDATION.md). Reproduce suites A–D with `bash scripts/test_a.sh` (and so on) once the image `libretranslate-local:test` is built with the en and es models. The scripts use ports 5001–5004.

### 10.2 Results of suites A–D

| Area | Result | Finding | Risk |
|---|---|---|---|
| Health, languages, settings, spec | 200 | | |
| Unknown route, `GET /translate`, metrics without a token | 404, 405 and 401, **as HTML** | F16 | X3 |
| Bad input types (`alternatives:"abc"`, `q:123`, `q:{}`, `q:["Hi",5]`) and a missing download | **500** with a traceback | F10 | X3 |
| 2 MB JSON body | Accepted | F14 | C5 |
| CORS | `*` together with credentials true | F17 | X2 |
| Anonymous request while keys are on | 200 | F4 | K1 |
| `Authorization` and `X-API-Key` headers | Ignored; treated as anonymous | F8 | K5 |
| Key limited to 3/min | 200 200 200 429 429 429, with no `Retry-After` | F11 | R6 |
| Key limited to 5/min, 10 batches of 10 texts | **All 200, and 5 single requests still left** | F1 | R1 |
| 315 characters on a 50-character key, after another key cached it | 200 | F2 | R2 |
| Failed (400) requests | Count against the quota | F12 | R6 |
| Revoked key | Works for up to 30 s | F15 | K4 |
| `/metrics` | Raw API keys and client IPs as labels | F9 | X4 |
| Remote key service down | **403 "Invalid API key"**, not 5xx | F6 | K3 |
| Flood ban | Blocks valid keys from the same IP too | F5 | R4 |
| 4 workers, limit 5/min | **20 of 40** let through (4×) | F3 | S1, R3 |
| Download URL | Built from the client's `Host` header; no auth | F7 | T3, X1 |

### 10.3 Results of the black-box suite, Phase 0

22 tests, 22 passed, 0 skipped, in under 1.2 s. It ran twice, once from each copy of the suite (`libretranslate-blackbox-tests` and `blackbox_env/blackbox-tests`), with the same result. The setup it runs against is the one the gateway design assumes: LibreTranslate on an internal network, Redis for counters, Caddy as the only thing with a published port.

| Test | Checks | Result |
|---|---|---|
| T0-01 (7 cases) | The suite refuses `http://`, `ftp://`, bare hosts and broken target files | Pass |
| T0-02 (2) | `/health` over HTTPS on the open and the keyed instance | Pass |
| T0-03 | A certificate from another CA is rejected | Pass |
| T0-04 | Plain HTTP on the HTTPS port is not served | Pass |
| T0-05 (3) | TLS 1.2 or newer is negotiated; TLS 1.0 and 1.1 are refused | Pass |
| T0-06 (2) | CORS preflight and the header on a real response | Pass |
| T0-07 (6) | `application/json` on `/health`, `/languages` and `/frontend/settings` | Pass |

Phase 0 checks only the transport. Phases 1–3 (contract, input validation, limits and flood) are planned in the suite's PLAN.md and will turn findings F1–F18 into repeatable checks against any target, including the gateway once it exists.

*Update 2026-12-15:* findings F1–F18 are now automated in `tests/test_05_findings.py` (known defects as strict xfail), Phase 0 has 23 tests, and CI runs the suite against LibreTranslate `v1.11.0` (pinned by digest) under gunicorn with 4 workers per instance. Every finding still reproduces on 1.11.0. Current status: [PLAN.md](../blackbox-tests/PLAN.md). The run is written up in [../blackbox-tests/execution-logs/2026-12-11-local-run.md](../blackbox-tests/execution-logs/2026-12-11-local-run.md); the JUnit report itself is not committed (`reports/` is ignored).

### 10.4 Testability probes of `create_app()`

| Probe | Result | Why it matters |
|---|---|---|
| Build the app 3 times in one process | One more thread each time (3 → 4 → 5): the scheduler is never stopped | Tests leak threads; the app can't be torn down |
| Build with flood protection, then without | The second app still has `active=True, threshold=2` | Module-level state leaks between tests |
| Build twice with `--metrics` | `ValueError: Duplicated timeseries in CollectorRegistry` | Can't test metrics more than once per process |
| Build with no models and no network | 14.9 s of download retries, then `IndexError` | Start-up failures are slow and unclear; same as risk M1 |

This is the evidence for the testability refactor proposal (a separate doc).

### 10.5 CI model cache check

- Upstream CI does **not** have the 5-minute delay: in the PR run checked, jobs took 50–70 s, pytest took 13 s, and the "with some models" Docker build took 4 s because it never installs models.
- Models installed once and **mounted read-only** into a container with **no network** were enough: "Hello world. How are you?" translated to French in about 2 s, with sentence splitting.
- So a cache of `~/.local/share/argos-translate` (and `~/.cache/minisbd`) is enough to skip downloads. The GitHub Actions version is in [ci/](ci/). It passes YAML parsing, but it has not run, and it isn't adapted to our internal CI yet.

### 10.6 What the tests have not covered

- Anything on Kubernetes, more than one pod, or through an ingress (E1–E12).
- Redis outages and evictions (E2, E3).
- Load, latency, memory per worker and model loading under traffic (E6, E10, Q5).
- The gateway itself: it isn't built yet. Suites A–D and the black-box phases are meant to be re-run against it (E1, E4).

