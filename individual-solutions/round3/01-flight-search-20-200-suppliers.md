# Flight Search Across 20–200 Suppliers

> **Source:** [LeetCode — Agoda Interview Experience, IC5 Backend Lead](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) — browser-verified Round 3 architecture report dated October 8, 2026.

## What was asked

Design flight search across 20–200 suppliers with different protocols and SLAs. Suppliers accept route/date/passenger/cabin queries; duplicate flights require cheapest-fare selection. Return early UI results even when some suppliers take minutes, retain data valid for one hour, and explain late results, reconnect/resume, connector failure, and cache outage/recovery.

**Source boundary:** [Audit of this report's Round 3 prompt](../../14-browser-source-audit.md#2-ic5-flight-platform-and-20200-supplier-architecture); [original-source index](../../sources.md#round-3). Supplier count, slow responses, early results, and one-hour validity are reported. SSE, queues, cache products, and exact search QPS are solution choices, not mandated technologies.

## 1. Clarifying questions

- Must all suppliers run, or may a planner select a subset?
- Partial results and incremental streaming allowed?
- Initial/useful/final latency and one-hour retention?
- Supplier quotas, costs, protocols, and late-response value?
- Reconnect semantics and search personalization boundaries?

Assume partial streaming, useful p95 under two seconds, one-hour session retention, and booking revalidation.

## 2. Functional requirements

- Create durable search session.
- Query 20–200 heterogeneous suppliers.
- Normalize, deduplicate, rank, paginate, and stream updates.
- Retain late results and support reconnect.
- Expose progress, age, completeness, and supplier failures.

## 3. Nonfunctional requirements

- 99.95% search-session availability.
- Cached snapshot p95 below 500 ms.
- Supplier/pod/cache failure recoverable.
- Bounded cost/quota and backpressure.
- No cross-session/partner fare leakage.

## 4. Capacity

Assume 5 million searches/day and 10× peak:

```text
average ≈ 58 QPS; peak ≈ 580 QPS
580 × 200 = 116,000 downstream calls/sec naive
580 × 30% miss × 40 selected ≈ 6,960 calls/sec
```

At 1 MB retained result/search, five million full snapshots/day would be 5 TB/day, so coalesce, compact, TTL, and tier storage.

```text
Redis working set (one-hour retention): 580 × 3,600 × 1 MB ≈ 2.09 TB at sustained peak (≈ 209 GB at 58 QPS)
SSE connections (Little's Law): 580/s × ~300 s open stream (illustrative assumption) ≈ 174k concurrent at peak
SSE upper bound if every stream stays open the full hour: 580 × 3,600 ≈ 2.1M
```

Order-of-magnitude cost (illustrative assumptions, not vendor quotes):

- Redis: 2.09 TB × 2 (one replica) × ~1.3 overhead ≈ 5.4 TB; at ~$10/GB-month ≈ $54k/month. Sessions referencing shared coalesced results instead of copies cut this to ~30% (≈ $16k/month).
- SSE: ~50k idle connections/pod → ~4 pods at peak (6–8 with headroom) at ~$150/pod-month ≈ $1k/month; even the 2.1M bound is ~42 pods ≈ $6k/month. The real risk is a reconnect storm on deploy, so drain gradually and send a jittered SSE `retry:`.
- Supplier calls: 58 × 30% × 40 ≈ 700 calls/sec ≈ 60M/day; at $0.0001–$0.001 per paid call ≈ $6k–$60k/day. This dominates, so planner waves, coalescing, and quotas are the cost levers.

## 5. Entities

```text
search_session, canonical_query, supplier_task,
supplier_response, normalized_offer, offer_group,
search_event(sequence), planner_version
```

Offer group preserves all supplier alternatives and comparable fare terms.

## 6. API

```http
POST /v1/flight-searches
GET  /v1/flight-searches/{id}/results?cursor=...
GET  /v1/flight-searches/{id}/events
Last-Event-ID: 417
```

Events: `snapshot/reset`, `upsert`, `remove`, `progress`, `complete`, `expired`.

Snapshots (HTTP `200`) and `progress` events carry completeness: `status` (`PARTIAL`/`COMPLETE`), `suppliers_total`, `suppliers_responded`, and `missing[]` of `{supplier_id, reason}` (`TIMEOUT | ERROR | CIRCUIT_OPEN | QUOTA_EXHAUSTED | SKIPPED`). While partial, label prices “from” or “cheapest found”, never “lowest”.

## 7. Database/indexes

- Redis for hot snapshots/coalescing/leases.
- Durable session/result/event store for recovery.
- Kafka/Pulsar-like task/result logs.
- Raw payload object store with controlled retention.
- Session key `search_id`; event primary `(search_id, sequence)`.
- Result index by search and stable rank tuple.

## 8. Architecture

```mermaid
flowchart LR
    Client --> Edge[Gateway / Auth / Quota]
    Edge --> API[Search Session API]
    API --> Cache[(Hot Snapshot Cache)]
    API --> Session[(Durable Session)]
    API --> Planner[Supplier Planner]
    Planner --> Tasks[(Priority Task Log)]
    Tasks --> Connectors[Per-supplier Connector Pools]
    Connectors --> Suppliers[20–200 Suppliers]
    Connectors --> Durable[(Durable Result Log)]
    Durable --> Normalize[Normalize / Dedup / Rank]
    Normalize --> Session
    Normalize --> Events[(Search Event Log)]
    Events --> SSE[SSE Gateways]
    SSE --> Client
```

## 9. Components

- Session API creates durable identity before work: the session row and supplier-task outbox rows commit in one transaction; a relay publishes the tasks, and a repair scanner republishes stale unpublished rows.
- Planner selects waves by coverage/latency/cost/quota/cache age.
- Connector pools own protocol/auth/timeouts/retries/bulkheads:
  - `timeout_i = min(supplier_budget_i, deadline − now − merge_margin)`, where `merge_margin` reserves time to persist, merge, and stream.
  - Retry only transient failures (connect errors, `429`, selected `5xx`) with exponential backoff and full jitter, honoring `Retry-After`, within `timeout_i` and quota.
  - A per-supplier circuit breaker opens on a rolling error/timeout rate, fails fast with `CIRCUIT_OPEN` in `missing[]`, and half-opens with probe calls.
  - Hedge only idempotent search reads, fired after the supplier's ~p95 latency and capped at ~5% extra load within quota; skip fee-bearing suppliers unless P(rescue) × expected margin exceeds the per-call fee. The p95 trigger and ~5% cap follow hedged requests in Dean and Barroso, “The Tail at Scale” (generic/supplemental; CACM, February 2013).
- Aggregator idempotently groups offers and emits sequenced events.
- SSE gateways own connections, not search work.
- Booking handoff: the client sends `search_id` + `offer_id`, never a price. Booking loads offer provenance, revalidates with the supplier, and issues a short-lived quote. Offer validity (`valid_until`) is separate from the one-hour session TTL, and `PRICE_CHANGED` requires explicit customer consent.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant S as Session
    participant Q as Task Log
    participant X as Connector
    participant R as Result Log
    participant G as Aggregator
    participant E as SSE
    C->>A: Create search
    A->>S: Persist session + task outbox (one txn)
    A-->>C: search_id + cached snapshot
    S->>Q: Outbox relay publishes supplier tasks
    Q->>X: Task
    X->>R: Durable supplier result
    R->>G: Normalized event
    G->>S: Idempotent state + sequence
    G->>E: Upsert/progress
    E-->>C: SSE
```

Reconnect fallback atomically reads `(snapshot, high_watermark)`, sends reset event ID, then replays from `high_watermark + 1`.

## 11. Scaling/partitioning

- Partition sessions/events by search ID.
- Shared canonical query work prevents hot duplicate fan-out.
- Per-supplier connector capacity and quotas.
- Priority queues separate interactive/background.
- Huge sessions can bucket offers with a small manifest.

## 12. Cache/queues

- Key includes route legs, dates, passengers/ages, cabin, currency, market, eligibility, filters, and policy version.
- Fixed freshness; coalesce in-flight identical queries.
- Shared-cache writes are fenced: CAS accepts only a newer `as_of`/version, so a late or replayed result cannot overwrite a fresher snapshot.
- Queue carries task deadline/priority/idempotency.
- Late work continues only while business value/session lifetime remains.
- Cache loss rehydrates from durable results under admission control.

## 13. Failures

- Connector dies: unacked task redelivers; durable result identity dedups.
- Aggregator dies: result redelivers and versioned state re-applies.
- SSE pod dies: reconnect with event ID.
- Supplier minutes late: update retained session/cache after client deadline.
- Corrupt schema: quarantine connector response and continue others.
- Queue unavailable: cached reads continue; durable outbox/task repair publishes later.

## 14. Consistency/availability

- Search is eventually consistent and partial.
- Sequence gives monotonic per-session updates.
- Durable log/state supports process recovery.
- Favor availability with explicit completeness; never infer bookability.
- Booking always reprices/revalidates.
- RPO/RTO: the hot cache is rebuildable (no RPO; RTO = warm-up under admission control); the durable session/result store tolerates seconds of RPO (worst case, the user re-searches); bookings and payments stay in the booking system with RPO ≈ 0.

## 15. Trade-offs

Synchronous fan-out is simpler for 20 fast suppliers. Durable sessions/SSE are justified by 200 suppliers, minute-late responses, and reconnect/recovery. Planner improves cost/latency but needs versioning and measurable quality.

Migration/rollback: shadow the planner against the existing fan-out, then enable it per market behind a flag with a canary. Rollback is a flag flip; keep event and schema changes additive.

Decision rights: Partner/Supplier management owns contracts, quotas, and per-call fees; Product owns partial-result UX and price labels; the search team owns latency SLOs and on-call.

## Security/testing/metrics

Authorize session ownership; protect negotiated fares and supplier credentials; minimize passenger PII. Test dedup arrival order, task/result duplicate, SSE gap/reconnect, slow/failed suppliers, cache loss, hot query coalescing, and pod death. Measure time to first/useful result, completeness, calls/cost, supplier p99/error/quota, queue age, stream resume success, cache rebuild, and booking mismatch.

## Follow-ups

**Why SSE?** One-way incremental HTTP with reconnect; WebSocket only if bidirectional interaction is needed.  
**All 200 suppliers?** Only if required; otherwise planner waves.  
**Pod failure?** Durable session/task/result ownership, not in-memory coordinator.

**Interviewer checkpoint:** After the API, pause: "At the 2-second deadline, is a `PARTIAL` result with `missing[]` and “from” prices acceptable, with late suppliers streamed over SSE for up to an hour?"

## Spoken close

> I model search as a one-hour durable session. Cached results return immediately while a quota-aware planner dispatches supplier tasks into isolated connector pools. Every result is durably normalized and idempotently grouped before sequenced SSE delivery, so late responses, pod loss, reconnect, and cache rebuild are recoverable. Booking still revalidates.

