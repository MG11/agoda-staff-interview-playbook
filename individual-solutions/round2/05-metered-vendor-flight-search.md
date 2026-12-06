# Flight Search with Metered Vendor APIs

> **Source:** [Hello Interview — Design a Flight Search System](https://www.hellointerview.com/community/questions/flight-search-system/cmqo58osk0wqc09adkzqvpiwr?company=Agoda) — browser-verified prompt associated with Agoda; each vendor API call has a cost, while supplier count and TTL were not stated.

## What was asked

Aggregate real-time flight prices from third-party vendors when every vendor API call costs money. Explain how to provide useful search results while controlling paid downstream calls.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#5-metered-flight-search); [original-source index](../../sources.md#round-2). Per-call cost is stated; supplier count, cache TTL, quotas, and traffic figures are not. Those values below are assumptions, not constraints imported from another flight-search question.

## Beginner guide: Arun's search spends real money

Arun searches Bangkok–Seoul. Calling vendor V9 costs the platform money even if Arun
does not buy. Calling every configured vendor on every click can cost more than the sale earns.
Some vendors cover this route well; others add no new comparable fare.

**Actors:** Arun/client, Search API, vendor planner, budget owner, connector workers,
metered vendors, and Product/Finance/Partner teams setting acceptable economics.
**Scope:** useful flight search under per-call costs and, if contracted, quotas.
**Excluded:** an airline inventory system, a complete payment system, and a mandated search TTL.
The source states paid calls, not a starting design, vendor count, daily cap, or algorithm.
The numbers, reserved-budget implementation, and vendor-selection policy below are practice assumptions.

**Simple goal:** spend only justified calls and leave capacity to revalidate real purchases.
Read the risks and architecture walkthrough; then the cost calculation, budget entities,
and lease rules. Treat "call fewer vendors" as a quality/cost trade-off, not a free optimization.

| Term | Meaning for Arun's search |
| --- | --- |
| Marginal value | What an extra vendor adds beyond offers already found |
| Look-to-book | Searches or paid looks per completed booking, with the denominator explicitly stated |
| Canonical key / coalescing | Complete query identity / sharing work for identical queries |
| Wave / deadline | Selected batch of vendor calls / latest useful completion time |
| Daily cap / token bucket | Hard billing-period allowance / short-term rate smoothing |
| Budget lease / reserve | Portion of a cap granted to a worker / allowance held before dispatch |
| Bulkhead / `429` | Isolated vendor capacity / rate-limit response |
| Contextual bandit | Learning selection policy with deliberately bounded exploration |

## 1. Clarifying questions

- Cost model: per call, per result, quota tier, or contractual daily cap?
- Must every vendor be queried, or is best-effort coverage acceptable?
- Search latency, freshness, and booking-conversion goals?
- Vendor route coverage and bulk/feed capabilities?
- How much exploration is allowed to discover better suppliers?

## 2. Functional requirements

- Search flights across paid/quota-limited vendors.
- Return useful cached/live results within deadline.
- Select vendors based on expected incremental value.
- Track cost/quota and preserve capacity for booking revalidation.
- Deduplicate/rank comparable offers and explain freshness/completeness.

## 3. Nonfunctional requirements

- Minimize vendor cost per successful booking.
- p95 useful result under two seconds.
- Never exceed contractual quota; a daily cap is a hard limit per vendor billing day.
- One slow vendor cannot delay or exhaust others.
- Planner decisions are measurable, versioned, and reversible.

## 4. Capacity estimation

Assume 5 million searches/day, 10× peak, 100 configured vendors:

```text
peak search ≈ 580 QPS
naive fan-out = 58,000 paid calls/sec
30% live-search miss × 12 selected vendors ≈ 2,088 calls/sec
```

The planner and cache produce an order-of-magnitude cost reduction.

Cost (illustrative assumptions): $0.001 fee per paid call and ~500:1 look-to-book, i.e., 500 searches per booking. Reported ratios are roughly 100–300:1 on airline sites and 1,000+:1 for OTAs (2019 IATA-commissioned study, as reported by secondary sources).

```text
paid calls/search = 30% × 12 = 3.6            (naive: 100)
daily paid calls ≈ 5M × 3.6 = 18M ≈ $18k/day  (naive: 500M ≈ $500k/day)
look-to-book (paid) = 500 × 3.6 = 1,800 calls/booking
cost/booking = look-to-book × fee = 1,800 × $0.001 ≈ $1.80  (naive: $50)
```

Cost per supplier call = fee plus any GDS/airline excessive-search (look-to-book) surcharge once a contracted ratio is exceeded; thresholds and fees are contract-specific, so model them per vendor in `call_cost` (a vendor called often but rarely booked accrues the worst ratio). Budget against cost/booking versus booking margin: Product with Finance owns the target; Partner/Supplier management owns contracts, fees, and caps.

## 5. Entities

```text
canonical_search, cached_snapshot, vendor_profile,
quota_counter, quota_lease, call_cost, vendor_task,
normalized_offer, planner_decision
```

Vendor profile contains market coverage, latency/error, competitiveness, cost, and remaining quota. `quota_counter(vendor_id, billing_day, cap, booking_reserve, leased, committed)` uses the date in the vendor's contractual timezone; `quota_lease(lease_id, vendor_id, billing_day, holder, amount, used, expires_at)`.

## 6. API

```http
POST /v1/flight-searches
GET /v1/flight-searches/{id}/results
```

Response includes age, selected/completed/failed vendor counts, and whether live work remains. Booking references a server-owned offer and revalidates.

## 7. Storage and indexes

- Redis/search index for hot aggregated snapshots.
- Durable normalized results by canonical key/time.
- Quota ledger: one strongly consistent atomic counter per `(vendor_id, billing_day)` with reserve → commit/release, reconciled against vendor-reported usage.
- Vendor metrics/time series for planner features.
- Index `(canonical_key, created_at DESC)` and `(vendor_id, billing_day)`.

## Explained issues: call cost changes the design

### A technically scalable fan-out can be economically invalid

**Meaning:** more workers do not make paid calls free.
**Example:** Arun's repeated search calls 100 vendors, most returning offers already found.
**Impact:** spend per booking exceeds margin while suppliers still enforce quotas.
**Fix:** cache/coalesce identical searches and select suppliers by expected incremental value,
coverage, competitiveness, cost, and latency; measure cost per completed booking.
**Trade-off:** a skipped vendor may have the best fare. Bounded exploration estimates that loss
without spending unlimited calls, and product copy must not promise exhaustive cheapest results.

### A rate limiter does not enforce a billing-day cap

**Meaning:** per-second smoothing and total contractual allowance answer different questions.
**Example:** V9 stays below its token-bucket rate all day but consumes its daily allowance by noon.
**Impact:** later searches or purchase revalidation are rejected or surcharged.
**Fix:** where a contract has a hard cap, grant leases from a strongly consistent
`(vendor_id, billing_day)` counter in the contractual timezone; retain a booking reserve.
**Trade-off:** accounting adds coordination and can conservatively strand unused budget;
do not impose daily-cap machinery if the actual contract only has a rate limit.

### A timeout may still be a billable call

**Meaning:** billing depends on the vendor's rules, not whether we received a response.
**Example:** V9 receives Arun's request but its reply is lost; retrying spends another call.
**Impact:** local "successful response" counts understate real spend.
**Fix:** commit usage once dispatched, release only unsent tasks, and reconcile with vendor usage.
**Trade-off:** conservative accounting can overcount ambiguous sends; undercounting risks cap violation.
Vendor-specific billing and excessive-search surcharges must remain explicit.

### Lease loss must not mint fresh allowance

**Meaning:** unreported or expired grants may already have been spent.
**Example:** a pod disappears after using half a lease but before reporting usage.
**Impact:** returning all its allowance could let replacement pods exceed the hard cap.
**Fix:** count an expired unreported lease as fully used until reconciled;
holders stop before expiry with clock-skew margin.
**Trade-off:** capacity may be unavailable temporarily; this is deliberate fail-closed behavior,
not an outage workaround that bypasses the central counter.

### Speculative search can starve a real purchase

**Meaning:** browsing consumes the same scarce vendor capacity used to verify a booking.
**Example:** background exploration exhausts V9 moments before Arun buys its fare.
**Impact:** a high-intent sale fails after the platform paid for low-value browsing.
**Fix:** reserve contractual budget and connector capacity for booking/reprice;
give interactive queries priority over background refresh.
**Trade-off:** search coverage declines earlier, but preserves the calls with greatest business value.

### Planner and cache failures can turn into paid-call storms

**Meaning:** a broken selection policy or empty cache must not disable admission.
**Example:** Redis restarts and all keys look missing; every pod fans out to all vendors.
**Impact:** immediate cost spikes and throttling across otherwise healthy suppliers.
**Fix:** durable age-checked result fallback, controlled cold-start admission, versioned
planner kill switch, and a deterministic budgeted fallback set.
**Trade-off:** initial results can be partial/stale within policy; cache recovery must not promise
full live coverage that the vendor budget cannot support.

## 8. Architecture

```mermaid
flowchart LR
    Client --> API[Search API]
    API --> Cache[(Cache / Search Index)]
    API --> Planner[Vendor Selection Planner]
    Planner --> Budget[Quota + Cost Budget]
    Planner --> Queue[(Priority Tasks)]
    Queue --> Connectors[Vendor Connector Pools]
    Connectors --> Vendors[Metered APIs]
    Connectors --> Normalize[Normalize / Deduplicate]
    Normalize --> Cache
    Normalize --> Durable[(Result Store)]
```

### Architecture walkthrough: plan, admit, then spend

This is a conceptual proposal, not a source-supplied deployment.
Solid arrows include request calls and background task/result processing.
The budget branch is mandatory admission for selected work, not a fire-and-forget metric.

| Component / arrow | Job in the search |
| --- | --- |
| Client → Search API | Validate/canonicalize Arun's context and return honest age/coverage |
| API → Cache/Search Index | Reuse matching results; index/cache is derived, not inventory truth |
| API → Vendor Selection Planner | Identify missing coverage and expected value of another call |
| Planner → Quota + Cost Budget | Reserve permitted daily/rate/cost capacity before dispatch |
| Planner → Priority Tasks | Persist selected work with vendor, priority, and usefulness deadline |
| Tasks → Vendor Connector Pools | Consume admitted work under vendor-specific concurrency limits |
| Connectors → Metered APIs | Send authenticated requests; this is where a billable effect may begin |
| Connectors → Normalize/Deduplicate | Interpret prices/terms and keep vendor provenance and failures |
| Normalize → Result Store | Preserve observations and search results for age-checked recovery |
| Normalize → Cache | Publish derived results for subsequent requests |

The budget counter/leases are truth for granted allowance; vendor statements are truth for
contractual billing and require reconciliation. Vendors own live fare/inventory.
Result storage knows what was observed, not whether it remains bookable.
Planner analytics and billing reconciliation are not drawn but operate from decisions and usage records.

**Happy path:**

1. Arun submits a query; API checks a complete canonical key and fresh coverage.
2. The planner estimates which additional vendors can improve this query.
3. Budget admission reserves allowance from valid leases and respects booking reserve.
4. Wave 1 tasks enter the priority queue with deadlines; expired unsent tasks are dropped.
5. Connectors send permitted calls in parallel, commit dispatched usage, and classify replies.
6. Normalized comparable results are durably saved and cached with actual observation times.
7. API returns useful partial coverage; wave 2 runs only if quality/time/budget justify it.
8. Unsent reserved work is released; sent/ambiguous work remains charged pending reconciliation.

**Refresh/cancellation:** popular keys refresh only within the same budget rules.
A closed browser connection does not refund a sent vendor call.
Cancel unsent low-value tasks, release reservations, and keep useful in-flight observations
only under explicit business/deadline policy. Booking revalidation has higher priority.

**Failure recovery:** queue redelivery must consult task send/usage state rather than blindly
charge and execute again. A lost budget service permits spending only valid held leases.
Expired unreported leases stay conservatively consumed; vendor `429` triggers backoff,
and usage reconciliation corrects drift without granting unverified extra allowance.
Cache loss reads durable results within freshness policy and budgets the remaining live misses.

**Sync versus async:** cache lookup and budget decision occur in the interactive path.
Vendor tasks may run asynchronously and publish results for session reads; GET does not
repeat every supplier call. The planner has no transaction with vendor billing.
Strong coordination is limited to granting daily allowances; per-call spending is local to leases.
The trade-off is non-exhaustive coverage and accounting complexity for controlled spend and preserved purchase capacity.

## 9. Components

- Planner scores expected marginal coverage/price/conversion against call cost/latency.
- Budget service reserves from the pod's lease on the vendor's daily counter before dispatch, commits once the call is sent (the vendor may count it even on timeout), and releases if the task is dropped unsent.
- Connector pools enforce per-vendor bulkheads and deadlines.
- Cache/coalescer reuses identical searches.
- Analytics evaluates whether each vendor actually adds value.

## 10. Search sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant P as Planner
    participant B as Budget
    participant V as Vendors
    C->>A: Search
    A-->>C: Fresh cached results if available
    A->>P: Need live coverage
    P->>B: Reserve vendor quotas/cost
    P->>V: Wave 1 parallel calls
    V-->>A: Results
    A-->>C: Useful partial result
    P->>V: Wave 2 only if quality/deadline justify
    P->>B: Commit sent calls, release unsent
```

## 11. Scaling and partitioning

- Partition search/cache by canonical key hash.
- Hard daily cap: atomic counter per `(vendor_id, billing_day)`, billing day in the vendor's contractual timezone. Regions/pods lease budget chunks (tens of seconds of their traffic) so the hot path stays local. A released lease returns its unused budget to the pool; a lease that expires unreported counts as fully used until reconciliation, and holders stop spending a clock-skew margin before expiry. Search leases never exceed `cap − booking_reserve`; booking/reprice may also draw on the reserve.
- A per-vendor token bucket only smooths per-second rate: it admits up to `B + r·T` calls over a window `T` and ignores the billing day, so it cannot enforce a daily cap. Add a per-vendor concurrency cap.
- Coalesce hot routes/dates.
- Separate interactive and background-refresh priorities.
- Use dedicated connector capacity for high-value/fragile vendors.

## 12. Caching and queues

- Canonical key includes every result-affecting dimension.
- Adaptive refresh: short TTL for near-term volatile flights; longer for stable future dates.
- Request coalescing and proactive refresh for popular keys.
- Deadline-aware queue drops work whose result cannot be used.
- Reserve a booking/reprice slice (`booking_reserve`) of each daily cap before speculative search.

## 13. Failures and bottlenecks

- Quota nearly exhausted: reduce exploration/low-value calls, serve age-labeled cache.
- Usage drift (vendor counts retries/timeouts differently): reconcile committed usage against vendor-reported usage, shrink the remaining budget, alert.
- Quota service unavailable: pods spend only leases already held; speculative search degrades to cache (fail closed).
- Vendor `429`: honor `Retry-After`; no cross-pod retry storm.
- Planner bug: versioned policy, kill switch, fallback deterministic supplier set.
- Cache loss: durable result fallback and controlled live-call admission.

## 14. Consistency and availability

- Search results are eventual/partial.
- The hard daily cap needs strong consistency only on the `(vendor_id, billing_day)` counter that grants leases; per-call reserve/commit is local to a lease.
- RPO/RTO: quota counters need RPO ≈ 0 (synchronous/quorum replication) or a conservative rebuild (granted leases counted as fully used, checked against vendor-reported usage); caches and results are rebuildable.
- Favor cached/partial availability over paid fan-out explosion.
- Booking correctness always revalidates authoritative vendor.

## 15. Trade-offs

Calling more vendors may improve price coverage but worsens cost/latency. Start with an explainable heuristic:

```text
coverage probability × probability of better offer × conversion value
- call cost - latency penalty
```

Evolve to contextual bandits only with exploration caps, offline evaluation, and guardrails.

## Testing/metrics

Test quota races across pods, billing-day rollover in the vendor's timezone, lease expiry/return, usage-reconciliation drift, identical-query coalescing, hot-key expiry, planner rollback, `429`, slow vendors, cache loss, and deadline wave stopping. Measure paid calls/search, cost/booking, quota utilization, vendor incremental coverage, best-price lift, cache hit, useful-result latency, and conversion.

## Follow-ups

**Why not all vendors?** Fan-out is economically invalid and often violates quota.  
**How preserve exploration?** Small bounded traffic share with explicit cost cap.  
**What capacity gets priority?** Booking revalidation, then high-value interactive search, then background refresh.

**Interviewer checkpoint:** After clarifying the cost model, pause: "Is each vendor limit a hard contractual daily cap with per-call fees, or only a rate limit? That decides between a reserved daily counter and simple per-second smoothing."

## Learning resources

Question evidence: [original prompt](https://www.hellointerview.com/community/questions/flight-search-system/cmqo58osk0wqc09adkzqvpiwr?company=Agoda)
and [specific audit](../../14-browser-source-audit.md#5-metered-flight-search).
**Technical learning, not evidence of this question's constraints:**

- [PostgreSQL explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html): understand atomic shared-budget updates and contention before distributing leases.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): learn limits of lease ownership; billing accounting additionally needs conservative spent-budget rules.
- [SRE: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): relate latency/coverage incidents to customer impact rather than just connector error counts.

## Spoken close

> I treat vendor calls as a constrained resource. Cache and coalescing remove redundant work, a versioned planner selects vendors in waves under hard quota reservations, and connector bulkheads protect every dependency. I measure marginal value and cost per booking, while authoritative booking still reprices.

