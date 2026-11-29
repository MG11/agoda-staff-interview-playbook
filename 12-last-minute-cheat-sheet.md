# Last-Minute Cheat Sheet

## Round 2 order

```text
Clarify data owner/freshness/tenant/volume
-> critical correctness and security flaws
-> API contract
-> target architecture and migration
-> failure/recovery
-> production testing/metrics
-> code review by severity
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

## Numbers to calculate quickly

```text
100 requests/minute = 1.7 QPS
1 million/day = 11.6 QPS average
10 million/day = 116 QPS average
10,000 TPS = 864 million/day
QPS × fan-out × miss rate = downstream QPS
records/day × bytes = raw daily storage
```

Say the peak multiplier and why it is reasonable. Round aggressively.

## API defaults

- Safe read: `GET`.
- Complex/async search resource: `POST /searches`, then `GET`.
- Creation: `POST` + `Idempotency-Key`.
- Cancellation often creates an auditable resource: `POST /.../cancellations`.
- Cursor pagination ordered by a unique indexed tuple.
- Identity/tenant derived from authenticated principal.
- Errors distinguish invalid, declined, retryable, rate-limited, and unknown.

## Supplier call policy

```text
deadline
timeout
typed retry with same identity
backoff + jitter
quota
bulkhead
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

## Payment invariant

- Stable local payment/attempt ID.
- Stable provider idempotency/reference.
- Timeout after send = unknown.
- Webhook inbox deduplication.
- Conditional state transitions.
- Balanced immutable ledger.
- Operational + transaction + settlement reconciliation.

## Event-driven correctness

- State and outbox written in one local transaction.
- Consumer inbox/dedup or idempotent version update.
- Event ID, aggregate ID, version, causation/correlation.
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

