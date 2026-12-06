# Flight Search Across 20–200 Suppliers

> **Source:** [LeetCode — Agoda Interview Experience, IC5 Backend Lead](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) — browser-verified Round 3 architecture report posted October 17, 2026, describing September–October interviews.

## What was asked

Design flight search across 20–200 suppliers with different protocols and SLAs. Suppliers accept route/date/passenger/cabin queries; duplicate flights require cheapest-fare selection. Return early UI results even when some suppliers take minutes, retain data valid for one hour, and explain late results, reconnect/resume, connector failure, and cache outage/recovery.

**Source boundary:** [Audit of this report's Round 3 prompt](../../14-browser-source-audit.md#2-ic5-flight-platform-and-20200-supplier-architecture); [original-source index](../../sources.md#round-3). Supplier count, slow responses, early results, and one-hour validity are reported. SSE, queues, cache products, and exact search QPS are solution choices, not mandated technologies.

## Beginner guide: a search is a conversation over time

Imagine Maya searches Bangkok → Tokyo for two adults in economy on January 10, 2027.
SwiftAir returns an offer quickly; BudgetFlights returns the same flight later with
a cheaper comparable fare; RemoteTravel takes three minutes. Maya should see useful
choices without waiting three minutes, and should not lose the search on reconnect.

**Actors:** Maya's browser, our search service, supplier connectors, and independent
flight suppliers. A connector translates our query into one supplier's protocol.
The suppliers own their offers; our service owns the search session and its history.

**Simple goal:** show the best comparable offers found so far, explain what is still
missing, and recover the conversation after a disconnect or server failure.

**Scope:** route search, supplier fan-out, offer grouping, incremental delivery, and
one-hour retention. Ticket issuance, seat inventory, and payment are outside this
search service; the booking handoff must revalidate the chosen offer.

**Starting point versus assumptions:** the report describes the supplier behavior
and follow-ups, not a mandatory deployment to repair. The candidate proposed
gateway/orchestration/cache/SSE ideas. Our durable logs, planner waves, performance
targets, capacity estimates, and Maya's example are practice choices, not Agoda requirements.

Read this story, then the issues and architecture walkthrough below, then sections
5–10 for identities and contracts. Read capacity, partitioning, and recovery last.
The numbered 15-step solution remains the detailed interview answer.

### Small glossary

| Term | Meaning for Maya's search |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| Fan-out | Send one route query to many suppliers |
| Canonical query | A normalized query identity including fare eligibility and filters |
| Deduplication | Group the same flight without hiding materially different fare terms |
| SLA / SLO / p95 / p99 | Supplier commitment / our target / latency below which 95% or 99% of calls finish |
| SSE | Server-Sent Events: a one-way stream of search changes to the browser |
| Outbox / relay | Durable work saved with the session / worker publishing that work |
| Idempotency | Replayed supplier work or results do not create duplicate effects |
| Lease / fencing / CAS | Temporary ownership / rejecting stale owners / conditional version update |
| Quota / bulkhead / backpressure | Call allowance / isolated pool / slowing intake to match capacity |
| Snapshot / watermark | Current result view / sequence through which that view is complete |
| TTL / RPO / RTO | Retention limit / acceptable lost durable work / recovery time |

### Issues explained: why a normal request-response API is not enough

These are risks of candidate designs, not proof that the reported starting system
contained every defect.

#### Waiting for the slowest supplier

**Meaning:** a synchronous fan-out holds the user's request until every call finishes.
**Example:** SwiftAir answers in 300 ms but RemoteTravel answers after three minutes.
**Impact:** Maya sees nothing useful; server connections remain occupied, and a
browser timeout can discard work that suppliers have already done.
**Fix:** create a durable search identity, return an initial snapshot, and stream
sequenced progress while slower tasks continue within explicit lifetimes.
**Tradeoff:** the browser must handle partial state and reconnect; operators must
run event retention and recovery instead of one simple request handler.

#### Treating every matching flight as an interchangeable price

**Meaning:** itinerary identity and fare comparability are different questions.
**Example:** BudgetFlights offers the same flight without baggage, while SwiftAir's
fare includes baggage and flexible cancellation. A price-only merge hides that.
**Impact:** “cheapest” misleads Maya, and an early winner may incorrectly suppress a
later lower comparable fare.
**Fix:** retain supplier provenance and fare conditions, define comparison groups,
and emit an upsert when a group's best comparable offer changes.
**Tradeoff:** richer groups consume storage and make ranking/UX more complicated;
correctness is more important than making the result count artificially small.

#### Assuming a connected browser owns the work

**Meaning:** an in-memory coordinator or SSE connection is not a recovery record.
**Example:** the SSE pod dies after result 417; a cheaper result 418 arrives elsewhere.
**Impact:** restarting the browser may rerun paid calls or miss the cheaper offer.
**Fix:** keep sessions, tasks, results, and event sequences durably; resume from
the saved event ID, or send a consistent snapshot plus its watermark when replay
history is unavailable.
**Tradeoff:** durable writes add latency and storage; losing a reconstructible
search may be acceptable under its stated RPO, but silently losing bookings is not.

#### Using cache retention as proof that an offer is current

**Meaning:** keeping a search for one hour does not guarantee every fare is bookable
for that hour, and replay must not make old results look freshly fetched.
**Example:** RemoteTravel's late response overwrites a newer shared snapshot, or Maya
tries to book a fare that the supplier has withdrawn.
**Impact:** prices go backward in freshness and checkout unexpectedly changes price.
**Fix:** preserve `as_of` and offer-specific `valid_until`, fence shared-cache writes,
and reprice at booking with explicit consent to a changed quote.
**Tradeoff:** checkout needs another supplier call; cache outage recovery must be
rate-limited rather than spraying new calls across all 200 suppliers.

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

### Architecture walkthrough: read each arrow as a responsibility

This is a **conceptual HLD**, not an actual deployment diagram. A box can be a module
or worker pool within one service; the drawing does not prescribe one pod per box.
Solid arrows mix calls and background consumption, so use the flows below rather
than assuming all arrows belong to one synchronous request.

- **Client → Gateway/Auth/Quota → Search Session API:** authenticate Maya, authorize
  session access, and reject excess work before dispatch. The API returns a search
  ID and a usable view; it does not wait for the slowest supplier.
- **API → Hot Snapshot Cache:** read a fast, advisory result view. The response comes
  back against the arrow. Cache/coalescing/leases accelerate work but do not own it.
- **API → Durable Session:** save query, owner, lifetime, and task outbox together.
  This is the recovery record for the session, not the supplier's inventory truth.
- **API → Supplier Planner → Priority Task Log:** planning chooses suppliers/waves;
  the durable outbox relay bridges session commit to queued tasks. The arrow is
  not permission to publish tasks before their session exists.
- **Task Log → Connector Pools → Suppliers:** workers consume durable tasks and make
  bounded external calls. Separate pools stop one supplier exhausting every thread.
  Supplier authentication and protocol translation belong here.
- **Connectors → Durable Result Log:** persist response identity/provenance before
  acknowledging work; this log permits normalization replay after a worker crash.
- **Result Log → Normalize/Dedup/Rank → Session:** apply each response idempotently,
  retaining alternatives and updating the recoverable result state.
- **Normalizer → Search Event Log → SSE Gateways → Client:** publish ordered changes.
  State and its event must have a recoverable consistency boundary; an event must
  not claim an update absent from a reset snapshot. SSE gateways own sockets only.

The diagram omits a cache-refresh arrow for clarity: the cache is rebuilt from
durable result state with version checks, not written as a competing source of truth.
The sequence diagram's aggregator-to-SSE shortcut means delivery through the event
log, not a bypass of event persistence.

#### Numbered happy path

1. Maya submits a complete route query; the API finds reusable eligible cached work.
2. It commits a session and planned task identities/outbox, then returns `search_id`
   and any available snapshot with age and completeness.
3. The relay dispatches supplier tasks; connectors run within per-supplier quotas.
4. SwiftAir's response is durably recorded, normalized, and added to a fare group.
5. The session advances its sequence; Maya receives upsert and progress events.
6. BudgetFlights arrives; the comparable group's cheapest-found offer changes.
7. The final progress says which suppliers responded or why they are missing.

#### Late updates, reconnect, and leaving the page

1. RemoteTravel may update the retained session after the initial UI deadline.
2. On reconnect, Maya sends `Last-Event-ID`; retained events resume after that ID.
3. If history was compacted, read snapshot and watermark atomically, reset the UI,
   and replay from watermark + 1 so there is no snapshot/stream gap.
4. Closing the page stops socket delivery, not necessarily valuable shared work.
   Session expiry ends its own work; shared tasks need ownership/reference checks
   before cancellation so one browser cannot cancel another's reusable search.
5. Booking uses the chosen offer's provenance to obtain a new verified quote.

#### Failure recovery and its cost

Unacknowledged tasks/results redeliver with stable identities. Malformed supplier
payloads are quarantined without blocking other suppliers. Cache loss reads/rebuilds
from durable records under admission control; queue loss leaves tasks in the outbox
for later publication. Durable state and events must converge before announcing a
complete session. The price is extra writes and operational state, justified here
by minute-late results, resumable delivery, and paid fan-out.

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

## Learning resources

Question evidence: the [original report](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4)
and [prompt audit](../../14-browser-source-audit.md#2-ic5-flight-platform-and-20200-supplier-architecture)
explain which constraints were actually reported.
The following are **technical learning, not evidence of the interview question**:

- [RFC 9110, partial content](https://www.rfc-editor.org/rfc/rfc9110#section-15.3.7): why partial supplier completeness is response metadata, not HTTP range status `206`.
- [The Tail at Scale](https://research.google/pubs/the-tail-at-scale/): why many dependencies amplify tail latency and when bounded hedging helps.
- [Kafka consumer isolation](https://kafka.apache.org/documentation/#consumerconfigs_isolation.level): committed log consumption and replay boundaries; Kafka is an option, not a requirement.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): why a paused stale cache owner needs version checks, not only a lock.

## Spoken close

> I model search as a one-hour durable session. Cached results return immediately while a quota-aware planner dispatches supplier tasks into isolated connector pools. Every result is durably normalized and idempotently grouped before sequenced SSE delivery, so late responses, pod loss, reconnect, and cache rebuild are recoverable. Booking still revalidates.

