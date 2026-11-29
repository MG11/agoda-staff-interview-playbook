# Flight Search with Metered Vendor APIs

> **Source:** [Hello Interview — Design a Flight Search System](https://www.hellointerview.com/community/questions/flight-search-system/cmqo58osk0wqc09adkzqvpiwr?company=Agoda) — browser-verified prompt associated with Agoda; each vendor API call has a cost, while supplier count and TTL were not stated.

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
- Never exceed contractual quota.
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

## 5. Entities

```text
canonical_search, cached_snapshot, vendor_profile,
quota_allocation, call_cost, vendor_task,
normalized_offer, planner_decision
```

Vendor profile contains market coverage, latency/error, competitiveness, cost, and remaining quota.

## 6. API

```http
POST /v1/flight-searches
GET /v1/flight-searches/{id}/results
```

Response includes age, selected/completed/failed vendor counts, and whether live work remains. Booking references a server-owned offer and revalidates.

## 7. Storage and indexes

- Redis/search index for hot aggregated snapshots.
- Durable normalized results by canonical key/time.
- Quota/cost ledger strongly consistent enough to prevent overspend.
- Vendor metrics/time series for planner features.
- Index `(canonical_key, created_at DESC)` and `(vendor_id, quota_period)`.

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

## 9. Components

- Planner scores expected marginal coverage/price/conversion against call cost/latency.
- Budget service reserves tokens before dispatch.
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
```

## 11. Scaling and partitioning

- Partition search/cache by canonical key hash.
- Partition quota by vendor and period; allocate token slices to connector regions/pods with bounded overshoot.
- Coalesce hot routes/dates.
- Separate interactive and background-refresh priorities.
- Use dedicated connector capacity for high-value/fragile vendors.

## 12. Caching and queues

- Canonical key includes every result-affecting dimension.
- Adaptive refresh: short TTL for near-term volatile flights; longer for stable future dates.
- Request coalescing and proactive refresh for popular keys.
- Deadline-aware queue drops work whose result cannot be used.
- Reserve quota for booking/reprice calls before speculative search.

## 13. Failures and bottlenecks

- Quota nearly exhausted: reduce exploration/low-value calls, serve age-labeled cache.
- Distributed counters drift: centrally allocate bounded slices/reconcile.
- Vendor `429`: honor `Retry-After`; no cross-pod retry storm.
- Planner bug: versioned policy, kill switch, fallback deterministic supplier set.
- Cache loss: durable result fallback and controlled live-call admission.

## 14. Consistency and availability

- Search results are eventual/partial.
- Quota enforcement requires bounded strong coordination or preallocated hard limits.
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

Test quota races across pods, identical-query coalescing, hot-key expiry, planner rollback, `429`, slow vendors, cache loss, and deadline wave stopping. Measure paid calls/search, cost/booking, quota utilization, vendor incremental coverage, best-price lift, cache hit, useful-result latency, and conversion.

## Follow-ups

**Why not all vendors?** Fan-out is economically invalid and often violates quota.  
**How preserve exploration?** Small bounded traffic share with explicit cost cap.  
**What capacity gets priority?** Booking revalidation, then high-value interactive search, then background refresh.

## Spoken close

> I treat vendor calls as a constrained resource. Cache and coalescing remove redundant work, a versioned planner selects vendors in waves under hard quota reservations, and connector bulkheads protect every dependency. I measure marginal value and cost per booking, while authoritative booking still reprices.

