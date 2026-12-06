# Last-Minute Cheat Sheet

## Start in 60 seconds

This is a recall aid, not a script to recite. Choose one scenario: **Palm Hotel
downloads booking changes**; do not mix it with Agoda querying flight suppliers.
Use the relevant order below, then name the hardest correctness rule and failure.
The round patterns are reported, not guaranteed; numeric design targets are assumptions unless labeled.

| Recall word | Plain meaning / say this |
| --- | --- |
| Invariant / source of truth | Unbreakable rule / authoritative record: “Palm sees only its own bookings.” |
| Cursor / CDC | Client bookmark / capture committed changes: “Resume without losing cancellations.” |
| Idempotency / unknown | Same operation has one effect / outcome not known: “Timeout is not proof of failure.” |
| Bulkhead / reconciliation | Isolated capacity / compare and repair: “One slow supplier cannot exhaust all workers.” |
| SLI / SLO / SLA | Measurement / internal target / external agreement; define population and window |
| Error budget | Allowed SLO failure, not permission for tenant leakage or double charging |

**Reasoning:** 100/min ≈1.7 QPS → bound pages and measure DB work before sharding.
**Mistake → fix:** “cache for an hour” → define allowable age; revalidate authoritative booking inventory.
**Trade-off:** replica is simpler initially; CDC projection improves isolation but adds lag/replay operations.

Need more than recall? [Explained Staff script](02-staff-level-answer-framework.md),
[worked follow-ups](11-mock-interviews-and-follow-ups.md), [source/evidence selection](sources.md).
For DSA or LLD, use [the correct format](00-complete-interview-framework.md), not the HLD checklist.

## Round 2 order

```text
Clarify data owner/freshness/tenant/volume
-> critical correctness and security flaws
-> API contract
-> target architecture and migration
-> failure/recovery
-> production testing/metrics
-> code review by severity (protect 10–15 min)
```

## Round 3 order

```text
Requirements/invariant
-> scale math
-> APIs/entities/state machine
-> simple HLD
-> two hard deep dives
-> partitions/failures/recovery
-> security/observability/testing
-> trade-off/evolution
```

## Phrases that signal Staff judgment

- “The cache is advisory; the authoritative write is…”
- “The client deadline and the background task lifetime are different.”
- “A timeout on a mutating request creates an unknown outcome, not a safe failure.”
- “At this stated scale I would not shard yet; the trigger would be…”
- “Transport is at-least-once, so the business effect is idempotent by…”
- “I prefer CDC over application dual writes because…”
- “I will preserve a stable external contract while migrating behind it.”
- “The product must define whether stale/partial data is acceptable; the API exposes age and completeness.”
- “There is no ACID transaction across this bank/supplier; the business outcome converges through a saga and reconciliation.”
- “I am optimizing time to useful result, not time to the slowest supplier.”
- “A regional failover needs fencing so two writers cannot sell the same inventory.”
- “My default is X, measured by Y; Product/Payments/Finance owns the final policy.”

## Numbers to calculate quickly

```text
100 requests/minute = 1.7 QPS
1 million/day = 11.6 QPS average
10 million/day = 116 QPS average
10,000 TPS = 864 million/day
QPS × fan-out × miss rate = downstream QPS
records/day × bytes = raw daily storage
burn 14.4× for 1 h = 2% of a 30-day error budget; 6× for 6 h = 5%; 1× for 3 days = 10%
```

Say the peak multiplier and why it is reasonable. Round aggressively.

## API defaults

- Safe read: `GET`.
- Complex/async search resource: `POST /searches`, then `GET`.
- Creation: `POST` + `Idempotency-Key` bound to a canonical request hash before any external call.
- Key errors: `400 IDEMPOTENCY_KEY_MISSING`, `422 IDEMPOTENCY_KEY_REUSED`, `409 REQUEST_IN_PROGRESS` (+ `Retry-After`); a completed same-key, same-body retry replays the stored response (aligned with `draft-ietf-httpapi-idempotency-key-header-09`, IETF Internet-Draft published November 21, 2026; a draft, not a standard).
- Domain conflicts get their own problem+json `code` (e.g., `409 OFFER_STALE`); clients branch on `code`, never on the HTTP status alone.
- Cancellation often creates an auditable resource: `POST /.../cancellations`.
- Cursor pagination ordered by a unique indexed tuple; change feeds page by commit-ordered `feed_seq` with a closed `watermark_feed_seq`, and clients dedupe by `(booking_id, version)`.
- Identity/tenant derived from authenticated principal.
- Errors distinguish invalid, declined, retryable, rate-limited, and unknown.

## Supplier call policy

```text
deadline
timeout
typed retry with same identity
backoff + jitter
token bucket = per-second smoothing only
hard daily cap = atomic (supplier_id, billing_day) counter,
  billing day in contract timezone; reserve -> commit/release,
  leased chunks, reconcile with supplier usage, revalidation slice
concurrency cap (bulkhead)
circuit breaker
bounded queue
partial/stale policy
per-supplier metrics/kill switch
```

## Cache checklist

```text
canonical key dimensions
tenant/eligibility/config version
business freshness
fresh_until + stale_until
TTL jitter
single-flight
negative-cache only valid empty
failure not cached as empty
cache loss behavior
authoritative revalidation
```

## Booking invariant

```text
AVAILABLE -> HELD -> CONFIRMED
              |
              -> AVAILABLE on expiry/failure
```

- Conditional update or short local row transaction.
- Never hold DB lock during payment.
- Idempotency on booking and downstream call.
- Unknown supplier/payment state plus reconciliation.
- Tickets: confirm only after capture succeeds (or use an immediate sale); capture unknown -> seat stays `PAYMENT_UNKNOWN`, hold extended, reconcile; capture failed -> void and release; `PAYMENT_PENDING` has `payment_deadline_at` + scanner.

## Payment invariant

- Stable local payment/attempt ID.
- Stable provider idempotency/reference.
- Timeout after send = unknown.
- Webhook inbox deduplication.
- Conditional state transitions.
- Money state is monotonic: `INITIATED → AUTHORIZED → CAPTURED → PARTIALLY_REFUNDED → REFUNDED`; pre-money terminals `DECLINED`, `VOIDED`, `AUTH_EXPIRED`; `FAILED` only before money moves; after capture only refunds/chargebacks.
- Operation attempts (`AUTHORIZE|CAPTURE|VOID|REFUND`, status `PENDING|SUCCEEDED|FAILED|UNKNOWN`) each have their own provider idempotency key; only a resend of an `UNKNOWN` attempt reuses it (`UNKNOWN` -> reconciliation), and a retry after a definite failure is a new attempt with a new key. Review hold is an orthogonal flag.
- Capture policy says when capture happens and who owns it (Payments with Product; Finance signs off).
- Store `auth_expires_at` per authorization; prefer the PSP value (e.g., Stripe `payment_method_details.card.capture_before`; Stripe card-not-present: 7 days, except Visa MIT 4 days 18 hours; Stripe docs, retrieved December 3, 2026), else a conservative table owned by Payments Ops. A scanner on `(status, auth_expires_at)` captures or reauthorizes with margin and alerts on near-expiry backlog.
- Capture status, derived from the latest capture attempt: `CAPTURE_PENDING → CAPTURED | CAPTURE_FAILED | CAPTURE_UNKNOWN`; unknown is reconciled by provider ID; `Σcaptured ≤ authorized`, `Σrefunded ≤ Σcaptured`.
- Capture failure: retry soft declines/resolve unknown -> reauthorize if expired -> new payment method before a deadline -> cancel, release, notify -> manual review if high value.
- Hotel pay later: no months-long authorization; store the credential with consent (CIT), charge by MIT before the free-cancellation deadline, with a defined failure policy.
- Balanced immutable ledger.
- Operational + transaction + settlement reconciliation (ledger ↔ PSP settlement report ↔ bank).

## Event-driven correctness

- State and outbox written in one local transaction.
- Consumer inbox/dedup or idempotent version update.
- Event ID, aggregate ID, version, causation/correlation.
- Feeds and batch cutoffs use a commit-ordered position (`feed_seq` from CDC, or `read_committed` Kafka offsets), never an insert-time sequence.
- DLQ is not resolution; alert, repair, replay.
- Tombstones for deletion.
- Rebuild and reconciliation tested.

## Partitioning questions

1. What is the dominant access path?
2. What key gives locality and distribution?
3. What is the hot-key/skew case?
4. Can one operation cross shards?
5. How is ownership moved/fenced?
6. How long does rebuild take?
7. What RPO/RTO does each data class need? Bookings/payments/ledger: RPO ≈ 0 via synchronous/quorum replication, RTO in minutes; search/offer caches: rebuildable (no RPO), RTO = warm-up.

## Distributed KV checklist

```text
get(key, consistency) -> {values[], context}   more than one value = siblings
put(key, value, context?, ttl?, consistency)   no context -> sibling; LWW only if declared
delete(key, context?) -> tombstone
context = vector clock; the client or a declared merge resolves siblings
R + W > N is not automatically linearizable: sloppy quorum, LWW clock skew, partial writes
hinted handoff covers short outages; read repair fixes divergence seen on reads
Merkle-tree anti-entropy repairs the rest
tombstones: Cassandra gc_grace_seconds default 864000 s = 10 days;
  repair must finish within it or deletes may resurrect
CAS / if_version only through consensus (Raft groups)
```

## Testing answer in one breath

> Unit-test pure policy and state machines; component-test real database/cache/queue semantics; contract-test every external API/event; keep a few end-to-end business journeys; load with real skew and dependency latency; inject pod, cache, queue, replica, and supplier failures; run cross-tenant/security tests; shadow, reconcile, canary, and gate rollout on SLOs and correctness.

## Code-review severity

1. Tenant/security/data corruption.
2. Wrong state or false success.
3. Missing timeout/idempotency/resource bound.
4. Concurrency and cache bugs.
5. Testability/extensibility.
6. Style.

Use:

```text
line/observation -> impact -> minimal fix -> test
```

## Common bad answers

- “Use microservices because they scale.”
- “Kafka guarantees exactly once.”
- “Redis lock prevents double booking.”
- “Retry three times.”
- “Use sharding” at 1.7 QPS without data/skew evidence.
- “Cache for one hour” without defining key, age, stale policy, or booking revalidation.
- “Return empty results” on supplier failure.
- “Use a distributed transaction” across a bank and supplier.
- “Active-active” without conflict/consensus/fencing.
- Waiting for all 200 suppliers.
- Listing tests without pass criteria, rollout, or recovery.
- Paging a change feed by an insert-time ID (a lower ID can commit after the client's checkpoint).
- “A token bucket enforces the supplier's daily quota.”
- “`R + W > N`, so reads are linearizable.”
- `CAPTURED -> FAILED` (money facts are monotonic; use refunds/chargebacks).
- `409` for a reused key with a different body (that is `422`; for idempotency keys, `409` means still in progress).

## If time is running out

Always cover:

1. Source of truth/invariant.
2. API and state/idempotency.
3. Main architecture.
4. Hard race/failure.
5. Partition/hot key.
6. Metrics/testing.
7. Trade-off.

Skip secondary technologies, not correctness.

## Positioning your 10-year Microsoft backend experience

Use true examples to demonstrate:

- An ambiguous problem you turned into explicit SLOs/invariants.
- A cross-team API or migration you influenced.
- A severe incident and permanent reliability improvement.
- A scale/cost trade-off driven by measurement.
- A design disagreement resolved through data/prototype/review.
- Mentoring or standards that raised multiple teams.

Bridge to the interview problem:

> A principle I used in a comparable production service was separating the durable source of truth from read-optimized projections. Here I would apply the same principle through a CDC-fed supplier model, with travel-specific freshness and booking revalidation.

Do not claim your former system had Agoda's exact traffic or architecture. Staff credibility comes from precise transferable judgment, not brand-dropping.

## Final 30-second close

> The design keeps the fast path responsive without weakening the correctness boundary. Authoritative state changes are conditional and idempotent; external work is bounded, isolated, and recoverable; derived data exposes freshness; and reconciliation repairs uncertainty. I would launch through shadowing and canaries, measure the stated SLOs and business invariants, and add distribution only at measured thresholds.

