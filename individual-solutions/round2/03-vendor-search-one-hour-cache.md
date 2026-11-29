# Improve a Vendor Search Service with One-Hour Results

> **Source:** [LeetCode — Agoda Staff Backend Interview Experience, one-day fast track](https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h) — browser-verified Staff platform/code-review report, posted September 26, 2026.

## 1. Clarifying questions

- Is one hour a hard maximum age, a normal TTL, or a stale fallback limit?
- Are partial results acceptable? Must all vendors be contacted?
- Vendor quotas, call cost, and latency distribution?
- Does booking revalidate? It must.
- Can vendors push feeds or only answer synchronous requests?

## 2. Functional requirements

- Normalize a search and query vendors.
- Aggregate/deduplicate comparable results.
- Store and return results with freshness/completeness.
- Refresh after expiry and support stale fallback if product-approved.
- Add new vendors without modifying orchestration.

## 3. Nonfunctional requirements

- Useful results under two seconds.
- One vendor cannot exhaust global resources.
- Cache failure does not corrupt correctness.
- Explicit freshness and partial-result semantics.
- Replay/debug provenance and secure tenant/partner handling.

## 4. Capacity

Assume 1 million searches/day, 10× peak, 20 vendors:

```text
average ≈ 11.6 QPS; peak ≈ 116 QPS
naive fan-out = 2,320 vendor calls/sec
70% cache/coalescing hit => about 696 live calls/sec
```

Fan-out and hot-key expiry drive the design.

## 5. Entities

```text
search_key, search_snapshot, vendor_task,
raw_vendor_result, normalized_offer, offer_group
```

Snapshot fields: `fetched_at`, fixed `fresh_until`, optional `stale_until`, supplier completion, normalization version.

## 6. API

```http
POST /v1/searches
GET /v1/searches/{id}
```

Return `status`, `results_as_of`, `fresh_until`, `completed/failed vendors`, and offer provenance. Use `206` or a domain `PARTIAL` status consistently; do not return empty success for dependency failure.

## 7. Storage and indexes

- Redis/distributed cache for hot snapshots.
- Durable snapshot/result store for recovery and stale fallback.
- Index `(search_key, created_at DESC)`.
- Offer index `(snapshot_id, canonical_item_id, total_price)`.
- Raw payload store with short secure retention for parser repair.

## 8. Architecture

```mermaid
flowchart LR
    Client --> API[Search API]
    API --> Cache[(Hot Cache)]
    API --> Single[Single-flight / Lease]
    Single --> Plan[Vendor Planner]
    Plan --> Queue[(Bounded Tasks)]
    Queue --> Connectors[Vendor Connectors]
    Connectors --> Vendors
    Connectors --> Normalize[Normalize / Deduplicate]
    Normalize --> Durable[(Snapshot Store)]
    Normalize --> Cache
```

## 9. Components

- Canonicalizer prevents cache fragmentation/collision.
- Single-flight prevents stampedes.
- Connector interface owns vendor auth/protocol/timeout/error mapping.
- Orchestrator owns deadlines, partial policy, aggregation, and cache.
- Durable store is recovery source; cache is acceleration.

## 10. Request flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant R as Cache
    participant L as Refresh Lease
    participant V as Vendors
    C->>A: Search
    A->>R: Canonical-key lookup
    alt Fresh hit
        R-->>C: Fresh snapshot
    else Miss/stale
        A->>L: Acquire single-flight
        A->>V: Parallel bounded calls
        V-->>A: Results/failures
        A->>R: Store validated snapshot
        A-->>C: Results + completeness
    end
```

## 11. Scaling and partitioning

- Stateless API and connector pools.
- Partition snapshots by canonical key hash.
- Per-vendor concurrency/quota bulkheads.
- Coalesce popular routes/products.
- Demand-aware refresh for hot keys.

## 12. Cache and queues

Canonical key includes market, route/property/product, dates, passenger/occupancy, currency, locale, eligibility, filters, and supplier/config version.

For a hard one-hour freshness contract:

```text
fresh_until = fetched_at + 60 minutes
```

Jitter refresh-ahead timing, not `fresh_until`. Use stale-while-revalidate only within explicit `stale_until`. Negative-cache genuine empty results briefly; never cache a timeout as “no inventory.”

## 13. Failures

- Vendor outage: circuit open, partial results, approved stale snapshot.
- Cache outage: bounded durable-store/live fallback and load shedding.
- Refresh worker crash: lease expiry allows takeover.
- Malformed payload: quarantine raw sample and isolate connector.
- Retry storm: per-vendor token bucket/backoff/jitter.

## 14. Consistency and availability

- Search snapshots are eventually consistent and age-labeled.
- The service favors availability through partial/stale responses only when policy allows.
- Booking always reaches the authoritative vendor and reprices/revalidates.
- Durable snapshot commit precedes publication as a complete cache entry.

## 15. Trade-offs

One-hour TTL reduces calls but risks stale price/inventory. Adaptive freshness by volatility may lower cost and mismatch. A persistent fallback improves resilience but must never be misrepresented as live availability.

## Code-review focus

Reject vendor `if/else` chains, missing timeouts, new clients per request, broad exception-to-empty, cache keys missing dimensions, TTL unit errors, and shared mutable cache values. Inject a connector registry, cache, clock, and typed failure policy.

## Testing/metrics

Test canonical-key dimensions, exact expiry, single-flight under thousands of misses, partial failure, cache loss, vendor schema drift, circuit recovery, and booking mismatch. Measure hit/coalescing rate, paid calls/search, vendor p99/error/quota, result completeness/freshness, stale-served rate, and conversion.

## Follow-ups

**What if all vendors fail?** Serve only within approved stale window with age; otherwise explicit unavailable.  
**Why durable store?** Recovery, provenance, stale fallback, and reprocessing.  
**How prevent stampede?** Lease/single-flight, refresh-ahead, TTL scheduling jitter, and bounded refresh.

## Spoken close

> I make one-hour validity explicit through fixed freshness metadata, use canonical keys and single-flight to minimize calls, isolate every vendor behind a connector and bulkhead, and persist normalized snapshots so cache loss is recoverable. Partial/stale results are labeled; booking still revalidates authoritative inventory.

