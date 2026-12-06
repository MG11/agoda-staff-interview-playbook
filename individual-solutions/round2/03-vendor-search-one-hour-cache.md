# Improve a Vendor Search Service with One-Hour Results

> **Source:** [LeetCode — Agoda Staff Backend Interview Experience, one-day fast track](https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h) — browser-verified Staff platform/code-review report, posted September 26, 2026.

## What was asked

Improve a search service that calls multiple vendors, aggregates their results, stores them, and returns data valid for one hour. Discuss cache/database fallback, expiration stampedes, vendor separation, indexes, authentication, and refactoring vendor-specific branches into maintainable parallel calls.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#3-vendor-search-service); [original-source index](../../sources.md#round-2). One-hour validity is reported; exact traffic, vendor count, stale-serving permission, and technology choices below are design assumptions.

## Beginner guide: one search, many vendor answers

Nila asks for a Bangkok–Singapore flight. Vendor V1's answer was fetched at 10:00;
V2's at 10:10. At 10:55 the service can reuse them, but merging them at 10:55
does not make V1's information newly observed.

**Actors:** Nila/client, Search API, refresh planner/workers, vendor systems, and operators.
**Scope:** improve collecting, storing, serving, and refreshing multi-vendor search results.
**Excluded:** authoritative seat ownership and a complete checkout/payment system.
Booking revalidation is an important boundary, not a new claim about the reported prompt.
The source reports one-hour results and vendor-specific code, but not the full supplied implementation.
The twenty vendors, traffic/SLOs, stale window, and target diagram below are practice assumptions.

**Simple goal:** reuse genuinely fresh answers without launching duplicate refreshes or hiding missing vendors.
Read the risks and architecture walkthrough first, then sections 5–7 and 12 for the exact contract.
Finally read the failure tests, particularly the paused refresher and oldest-vendor cases.

| Term | Meaning in this search |
| --- | --- |
| Canonical key | One normalized identity for all inputs that change the answer |
| TTL / `fresh_until` | Physical expiry setting / business boundary for using data as fresh |
| Single-flight / leader / follower | Coalesced work / one refresher / other callers waiting for it |
| Lease / epoch / fencing | Temporary work ownership / increasing grant number / rejecting stale owners |
| Snapshot / provenance | Saved set of answers / which vendor and observation produced each |
| Bulkhead / circuit breaker | Vendor resource limit / temporarily stop calling a failing vendor |
| Negative cache | Briefly remember a genuine no-results answer, not a timeout |
| Stale-while-revalidate | Serve explicitly permitted older data while one worker refreshes it |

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

Snapshot fields: `fetched_at`, per-vendor `vendor_fetched_at`, fixed `fresh_until`, optional `stale_until`, supplier completion, normalization version, and the writer's `lease_epoch`.

## 6. API

```http
POST /v1/searches
GET /v1/searches/{id}
```

Return `200` with `status: "COMPLETE" | "PARTIAL"`, `results_as_of`, `fresh_until`, completeness metadata, and offer provenance:

```json
{"status": "PARTIAL", "suppliers_total": 20, "suppliers_responded": 18,
 "missing": [{"supplier_id": "v7", "reason": "TIMEOUT"},
             {"supplier_id": "v12", "reason": "CIRCUIT_OPEN"}]}
```

`reason` is `TIMEOUT | ERROR | CIRCUIT_OPEN | QUOTA_EXHAUSTED | SKIPPED`. Do not use HTTP Partial Content: RFC 9110 §15.3.7 reserves it for range requests and requires `Content-Range`. Never return empty success for dependency failure; with partial results, label prices "from" / "cheapest found", never "lowest".

## 7. Storage and indexes

- Redis/distributed cache for hot snapshots.
- Durable snapshot/result store for recovery and stale fallback.
- Index `(search_key, created_at DESC)`.
- Offer index `(snapshot_id, canonical_item_id, total_price)`.
- Raw payload store with short secure retention for parser repair.

## Explained issues: freshness is more than setting Redis TTL

### A merge must not restart the age of old data

**Meaning:** snapshot creation time and vendor observation time differ.
**Example:** V1 fetched at 10:00 is merged with V2 at 10:55; a merge-time TTL would
present V1 as fresh until 11:55, nearly two hours after it was observed.
**Impact:** expired prices/availability look valid under a hard one-hour contract.
**Fix:** compute the aggregate boundary from the oldest contributing vendor observation;
retain per-vendor times and jitter refresh-ahead work, not the promised freshness limit.
**Trade-off:** one old contributor can expire the whole aggregate; independently refreshed
vendor entries improve coverage but need more careful merge metadata.

### One expired key can multiply into thousands of calls

**Meaning:** concurrent misses all decide to refresh the same popular query.
**Example:** a fare promotion drives thousands of Nila-like searches at the expiry boundary.
**Impact:** vendors throttle, costs rise, and even unrelated queries lose capacity.
**Fix:** one refresh leader per canonical key, bounded follower waits, refresh-ahead,
and global/per-vendor concurrency limits.
**Trade-off:** followers may receive labeled stale/partial data or an explicit unavailable result;
they must not launch their own fan-out merely because their wait timed out.

### A lease expiry does not stop a paused process

**Meaning:** ownership can transfer while the old refresher is still alive.
**Example:** worker A pauses, its lease expires, B publishes newer offers, then A resumes.
**Impact:** A overwrites B's newer snapshot with older prices.
**Fix:** grant increasing epochs and make durable/cache publication reject stale epochs.
Define the check at the actual write boundary, not only when taking the lease.
**Trade-off:** fencing requires conditional writes and propagated metadata;
a plain distributed lock alone cannot provide this correctness guarantee.

### A cache key can accidentally change the customer's question

**Meaning:** sharing requires equality of every result-affecting input, not just route.
**Example:** Nila's one-adult economy request reuses a family/business or member-only result.
**Impact:** incorrect fares or eligibility-sensitive data are shown to the wrong caller.
**Fix:** canonicalize passenger mix, dates, currency, market, eligibility, filters,
and supplier/config version; test differences and equivalent reordered filters.
**Trade-off:** correct keys reduce hit rate; knowingly dropping context is not a valid optimization.

### A failed vendor is not a vendor with no inventory

**Meaning:** empty success and timeout have different business meanings.
**Example:** V2's parser breaks and a broad catch stores an empty list for one hour.
**Impact:** real offers disappear silently and the service appears healthy.
**Fix:** typed connector failures, missing-vendor reasons, short negative caching only
for genuine empty responses, and isolated retry/circuit policies.
**Trade-off:** partial results may omit better prices; expose completeness rather than claiming "lowest".

### Durable fallback is not automatically fresh fallback

**Meaning:** disk persistence preserves a snapshot but does not extend vendor validity.
**Example:** Redis is lost and the database contains yesterday's successful search.
**Impact:** an outage recovery path serves invalid offers as live.
**Fix:** check `fresh_until`/approved `stale_until` on every store read and revalidate at booking.
**Trade-off:** refuse data outside policy even when a durable copy exists;
bounded live refresh preserves capacity but cannot promise full coverage during an outage.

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

### Architecture walkthrough: follow the cache hit and refresh branches

This is conceptual, not one mandatory deployment per box.
The arrows show calls and data publication; task consumption and refresh can be asynchronous
even though the HLD uses solid arrows. A cache read's response travels back to the API.

| Component / branch | Responsibility |
| --- | --- |
| Client → Search API | Validate context, build canonical key, enforce access/admission, return honest metadata |
| API → Hot Cache | Fast lookup of a previously published snapshot; do not bypass age checks |
| API → Single-flight/Lease | Decide leader versus follower; grant an epoch to a refresh owner |
| Single → Vendor Planner | Select needed vendor work under the search's remaining deadline |
| Planner → Bounded Tasks | Queue only useful work; enforce bounded backlog and expiry |
| Tasks → Vendor Connectors → Vendors | Translate auth/protocol and call isolated vendor pools |
| Connectors → Normalize/Deduplicate | Preserve observation times, terms, provenance, and failures |
| Normalize → Snapshot Store | Save recoverable snapshot with publication epoch and completeness |
| Normalize → Hot Cache | Publish the saved snapshot under fencing; cache accelerates reads, not truth |

Vendors own current prices/inventory. The durable store owns the platform's saved snapshot;
neither it nor Redis guarantees the vendor will honor a price later.
Normalization and publication are orchestration responsibilities, not independent writes by each connector.

**Happy path:**

1. Nila submits her query and the API builds the complete canonical key.
2. A fresh cache hit returns immediately with its actual observation times.
3. On a miss, one caller acquires epoch e; others join as bounded followers.
4. The planner queues required vendors and connectors call them in parallel within budgets.
5. Successful replies are normalized; failures remain explicit missing coverage.
6. The leader computes the oldest-contributor freshness boundary and commits the durable snapshot.
7. Fenced cache publication makes it available; the API returns useful results/completeness.
8. Followers reuse that result if it arrives in time, otherwise follow the declared stale/partial policy.

**Refresh/update:** a refresh-ahead schedule starts before the fixed boundary.
Reused V1 data retains 10:00 as its observation, even when V2 is refreshed later.
A background vendor response may improve a later snapshot; it does not silently extend earlier validity.
Cancel queued tasks when no remaining consumer/business value justifies them; unsent work is not a vendor call.

**Failure recovery:** if the leader crashes, lease expiry permits takeover with a new epoch.
If it resumes later, stale-epoch durable and cache writes are rejected.
If durable commit succeeds but cache publication fails, recover from that saved version.
A cache outage triggers bounded durable reads and budgeted refresh; malformed vendor payloads
are quarantined for connector repair, not persisted as valid emptiness.

**Sync versus async:** a fresh lookup is a synchronous request.
The leader may wait for bounded refresh while HTTP is open; queued work can continue only
within explicit value/deadline policy. Followers are not refresh workers.
The trade-off is extra coordination and snapshot storage in exchange for fewer calls,
recoverable cache loss, and freshness that remains honest during concurrency and failure.

## 9. Components

- Canonicalizer prevents cache fragmentation/collision.
- Single-flight prevents stampedes: one leader refreshes; followers wait for its result with a bounded timeout (within the remaining deadline), then serve the labeled stale snapshot (within `stale_until`) or a `PARTIAL` result, never their own fan-out.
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
        A->>L: Try single-flight lease
        alt Leader with lease_epoch e
            A->>V: Parallel bounded calls
            V-->>A: Results/failures
            A->>R: Fenced store, rejected if e is stale
            A-->>C: Results + completeness
        else Follower
            A->>L: Await leader result, bounded timeout
            A-->>C: Leader result, else labeled stale or PARTIAL
        end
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
fresh_until = min(vendor_fetched_at of contributing vendors) + 60 minutes
```

A merged snapshot is only as fresh as its oldest contributing vendor result (reused per-vendor entries, late waves), so never stamp it with the merge time. Jitter refresh-ahead timing, not `fresh_until`. Use stale-while-revalidate only within explicit `stale_until`. Negative-cache genuine empty results briefly; never cache a timeout as “no inventory.”

## 13. Failures

- Vendor outage: circuit open, partial results, approved stale snapshot.
- Cache outage: bounded durable-store/live fallback and load shedding.
- Refresh worker crash: lease expiry allows takeover. Each grant carries a monotonically increasing `lease_epoch` (fencing token); the snapshot/cache publish is a conditional write that rejects an epoch lower than the stored one, so a paused or partitioned stale refresher cannot overwrite a newer snapshot.
- Malformed payload: quarantine raw sample and isolate connector.
- Retry storm: per-vendor token bucket/backoff/jitter.

## 14. Consistency and availability

- Search snapshots are eventually consistent and age-labeled.
- The service favors availability through partial/stale responses only when policy allows.
- Booking always reaches the authoritative vendor and reprices/revalidates.
- Durable snapshot commit precedes publication as a complete cache entry.
- RPO/RTO: snapshots and cache are rebuildable (no RPO). After cache loss, RTO is warm-up from the durable snapshot store; losing that store means budgeted live refresh, never a paid vendor stampede.

## 15. Trade-offs

One-hour TTL reduces calls but risks stale price/inventory. Adaptive freshness by volatility may lower cost and mismatch. A persistent fallback improves resilience but must never be misrepresented as live availability.

## Code-review focus

Reject vendor `if/else` chains, missing timeouts, new clients per request, broad exception-to-empty, cache keys missing dimensions, TTL unit errors, and shared mutable cache values. Inject a connector registry, cache, clock, and typed failure policy.

## Testing/metrics

Test canonical-key dimensions, exact expiry (oldest vendor wins), single-flight under thousands of misses, follower timeout, a paused refresher's stale-epoch write being rejected, partial failure, cache loss, vendor schema drift, circuit recovery, and booking mismatch. Measure hit/coalescing rate, paid calls/search, vendor p99/error/quota, result completeness/freshness, stale-served rate, and conversion.

**Migration/rollback:** bump the supplier/config version in the canonical key so old and new entries never mix, compare old versus new results offline from recorded raw payloads (no extra paid calls), canary by market behind a flag, and roll back by flipping the flag.

## Follow-ups

**What if all vendors fail?** Serve only within approved stale window with age; otherwise explicit unavailable.  
**Why durable store?** Recovery, provenance, stale fallback, and reprocessing.  
**How prevent stampede?** Fenced lease/single-flight, refresh-ahead, TTL scheduling jitter, and bounded refresh.

**Interviewer checkpoint:** After clarifying the one-hour rule, pause: "Is one hour a hard maximum age, so a merged result expires with its oldest vendor data, and may I serve a labeled stale or `PARTIAL` result when vendors fail?"

## Learning resources

Question evidence: [original report](https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h)
and [specific audit](../../14-browser-source-audit.md#3-vendor-search-service).
**Technical learning, not evidence of the question:**

- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): understand why lease expiry needs stale-writer rejection.
- [RFC 9110 §15.3.7](https://www.rfc-editor.org/rfc/rfc9110#section-15.3.7): distinguish partial vendor coverage from HTTP range responses.
- [SRE: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): monitor useful-result freshness and dependency impact, not only HTTP success.

## Spoken close

> I make one-hour validity explicit through fixed freshness metadata, use canonical keys and single-flight to minimize calls, isolate every vendor behind a connector and bulkhead, and persist normalized snapshots so cache loss is recoverable. Partial/stale results are labeled; booking still revalidates authoritative inventory.

