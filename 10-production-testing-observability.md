# Production Testing, Quality, Observability, and Launch

This file answers the reported Round 2 follow-up:

> What testing strategies would make this system production-ready?

A Staff answer goes beyond naming the testing pyramid. Tie each test to a production risk, then explain rollout, monitoring, and recovery.

---

# 1. Start with risks and invariants

For a supplier/booking platform:

- Cross-tenant data must never leak.
- Pagination/synchronization must not lose changes.
- Duplicate events/requests must not create duplicate bookings or charges.
- Cached search must not be treated as authoritative inventory.
- Dependency timeout must not exhaust threads/connections or return false “no data.”
- Process/storage failure must recover from durable state.
- Deployment/schema change must remain backward compatible.

Say:

> I use the testing pyramid, but I will organize the strategy around these invariants. Unit tests give breadth, contract and component tests protect integrations, end-to-end tests cover a few critical journeys, and load/resilience/security tests verify production behavior. Canary and reconciliation continue verification after deployment.

---

# 2. Test pyramid adapted to distributed systems

## Unit tests

Fast and numerous:

- Validation and canonicalization.
- Cache-key construction.
- TTL boundaries with a fake clock.
- Cursor signing, tenant/filter binding, expiry.
- Deduplication independent of arrival order.
- State-machine transition table.
- Idempotency same/conflicting request.
- Retry classifier and deadline budget.
- Money rounding and ledger balance.
- Rule precedence/conflict.

Avoid tests that merely mock every method and restate implementation calls. Test observable policy.

## Component tests

Run one service with real owned dependencies, usually ephemeral/containerized:

- Real database schema, indexes, constraints, transaction behavior.
- Redis TTL and atomic operation.
- Queue duplicate/redelivery behavior.
- Outbox publisher and consumer inbox.
- HTTP serialization/error mapping.
- Migrations from previous schema.

These catch bugs that unit mocks miss: SQL ordering, isolation, serialization, encoding, and TTL units.

## Contract tests

### External supplier/PSP

- Request/response schema.
- Authentication/signing.
- Error/status mapping.
- Timeout and throttling behavior.
- Idempotency/status lookup semantics.
- Recorded/sanitized fixtures and provider sandbox.
- Compatibility suite every connector must pass.

Do not make a vendor sandbox the only CI dependency; it may be unstable. Use deterministic local stubs plus scheduled sandbox certification.

### Public API

- OpenAPI backward-compatibility check.
- Required fields never disappear/change type.
- Cursor and error semantics.
- Consumer-driven contracts for high-value partners.

### Events

- Schema registry compatibility.
- Unknown field tolerance.
- Version/upcaster tests.
- Duplicate/out-of-order/late events.

## Integration tests

Cover interactions among a small set of real components:

- Booking transaction plus outbox.
- CDC/event to supplier projection.
- Payment state plus ledger/outbox.
- Search connector to normalization to aggregation.
- OAuth principal to tenant-scoped query/cache.

## End-to-end tests

Keep fewer, focused on business-critical journeys:

- Create/update/cancel booking and observe supplier change feed.
- Search, reprice, hold, pay, confirm, and retrieve booking.
- Payment timeout followed by webhook reconciliation.
- Ticket hold expiry and reavailability.
- Rule publish, canary evaluation, quote, and rollback.

Assert durable state and emitted events, not just HTTP 200.

---

# 3. Pagination and synchronization testing

This is a likely interview deep dive.

Create deterministic fixtures and interleave writes:

1. Fetch first page.
2. Insert a row before/after the cursor, including out-of-order commits (A gets sequence 101, B gets 102, B commits first).
3. Update a row already read.
4. Delete/cancel a row.
5. Retry the same cursor.
6. Complete all pages.

Verify:

- No cross-tenant item.
- No missing item within the documented snapshot/change-log contract; A is still delivered because the cursor follows commit-ordered `feed_seq`, not an insert-time sequence.
- Duplicate behavior is documented and deduplicable.
- Stable order uses a unique tie-breaker.
- Cursor cannot be altered/reused with different filters or tenant.
- Expired cursor returns the documented recovery action.
- Tombstones are delivered.

Property test:

> Applying every returned change in order, with arbitrary duplicate delivery, produces the same final state as the authoritative snapshot at the checkpoint.

---

# 4. Idempotency and state-machine testing

For every mutation:

- Same key and request concurrently from many threads.
- Same key after timeout/retry.
- Same key with a changed body.
- Missing key on a retriable creation.
- Process crash before/after local commit.
- Event/webhook duplicates.
- Out-of-order terminal and nonterminal events.

Expected:

- Exactly one business resource/effect.
- Conflicting reuse or a missing key is rejected: `422 IDEMPOTENCY_KEY_REUSED` for a changed body, `409 REQUEST_IN_PROGRESS` (+ `Retry-After`) while the original runs, `400 IDEMPOTENCY_KEY_MISSING` when absent (codes align with `draft-ietf-httpapi-idempotency-key-header-09`, IETF Internet-Draft published November 21, 2026; a draft, not a standard).
- Stable response/resource ID: a completed same-key, same-body retry replays the stored response.
- State never moves backward except through an explicit compensating transition.
- Invalid transitions are visible and alerted, not silently ignored.

Model-based testing can generate command sequences and assert invariants for booking/payment/coupon state machines.

---

# 5. Cache testing

- Hit/miss and exact TTL boundary with injected clock.
- Key dimensions and tenant isolation.
- Jitter range.
- Stampede: thousands of concurrent misses cause one bounded refresh.
- Stale-while-revalidate semantics.
- Negative cache applies only to valid no-result response.
- Transient errors are not cached as empty success.
- Redis timeout/loss falls back without overwhelming the source.
- Cache/schema version rollout and old-key expiry.
- Hot-key memory/CPU behavior.

Test the contract with the cache unavailable. A cache should normally change latency/cost, not correctness.

---

# 6. External dependency testing

Build a programmable stub that can:

- Delay connect/read independently.
- Return `429` with `Retry-After`.
- Return selected `4xx/5xx`.
- Close connection after accepting a mutating request.
- Return malformed/oversized schema.
- Duplicate/reorder webhooks.
- Succeed after the caller times out.
- Change latency/error distribution over time.

Verify:

- Total deadline is respected.
- Retry attempts and backoff fit the budget.
- Non-retryable errors are not retried.
- Circuit breaker opens/recover probes are bounded.
- Per-supplier bulkhead prevents global pool exhaustion; when it is full, the call is skipped at once (not queued) and reported as missing in a partial response.
- Ambiguous mutation becomes `UNKNOWN`, not a blind retry.
- Partial response includes completeness/failure metadata.

---

# 7. Performance testing

## Workload model

Use production-like:

- Read/write ratio.
- Payload/page/result sizes.
- Hot suppliers/routes/events/campaigns.
- Burst shape.
- Cache hit rate.
- Slow and failing dependency distribution.
- Background CDC/repair/compaction.

A uniform random load test can miss the real bottleneck.

## Test types

- **Baseline:** expected steady state.
- **Peak:** forecast peak with headroom.
- **Spike:** sale opening or supplier retry storm.
- **Soak:** memory, connection, queue, and compaction leaks.
- **Stress:** find saturation and verify graceful rejection.
- **Recovery:** remove capacity, restore it, and measure catch-up.

Measure:

- p50/p95/p99/p99.9, not average.
- Throughput and errors.
- Queue time versus service time.
- Connection/thread pool.
- Database lock/IO/rows scanned.
- Cache hit/coalescing.
- Downstream call amplification.
- Recovery time and backlog drain.

Pass criteria are SLO/error-budget based and declared before the test.

---

# 8. Resilience and chaos testing

Start in deterministic lower environments, then controlled production game days.

Inject:

- API/worker/container termination.
- One AZ/database replica loss.
- Primary failover.
- Cache flush/unavailability.
- Queue broker/partition interruption.
- High CDC lag.
- Corrupt/poison event.
- Supplier latency/error/429.
- DNS/TLS/credential expiry.
- Clock skew where relevant.
- Disk/connection-pool exhaustion.

Verify:

- User-visible degradation matches policy.
- No correctness invariant breaks.
- Retries do not amplify outage.
- Backpressure/load shedding activates.
- Alert reaches the right owner.
- Runbook is executable.
- State recovers and reconciles after dependency restoration.

Chaos without a hypothesis/pass criterion is theater.

---

# 9. Security testing

## API and tenant isolation

- Supplier A requests Supplier B's path/cursor/cache key.
- Missing/expired/revoked scope.
- Object ID enumeration.
- Oversized ranges/pages and parser abuse.
- Injection and deserialization fuzzing.
- Rate-limit bypass across nodes/credentials.

## Secrets and transport

- Certificate and OAuth secret rotation.
- Expired TLS and signing keys.
- No secrets/PII/card data in logs, traces, events, DLQ, or error messages.
- Egress restricted to expected supplier endpoints.

## Payment

- Forged/replayed webhook.
- Token ownership.
- Amount/currency tampering.
- Privileged admin action audit.
- Dependency and image scanning, SAST/DAST as supporting controls.

Use threat modeling around trust boundaries before selecting tools.

---

# 10. Data pipeline and reconciliation testing

For CDC/projections:

- Initial snapshot while concurrent writes occur.
- Resume from every checkpoint.
- Duplicate/out-of-order version.
- Schema evolution.
- Poison event/DLQ and replay.
- Full rebuild from source/log.
- Checksum/count/version reconciliation.

For payment/supplier booking:

- Generate mismatches deliberately.
- Verify classification, aging, repair, and manual case.
- Re-run repair idempotently.
- Ensure repair itself emits audit/outbox events.

Define a correctness metric:

```text
authoritative records expected at checkpoint
minus correctly materialized records
```

Track count, monetary impact where applicable, and oldest age.

---

# 11. Deployment testing and release strategy

## Before deployment

- Static checks, unit/component/contract tests.
- Migration dry run on production-size clone/synthetic data.
- Backward/forward event and API compatibility.
- Capacity and failover test.
- Security review/threat model for new trust boundary.

## Safe deployment

1. Deploy dark with no traffic.
2. Shadow requests/events without affecting business state.
3. Compare old/new responses or projection checksums.
4. Canary one instance/tenant/market/supplier.
5. Increase gradually using SLO and business correctness gates.
6. Keep feature flag/traffic rollback.
7. Complete data reconciliation before retiring old path.

For mutating systems, shadowing must not call a real supplier/PSP twice. Shadow only pure computation or use sandbox/dry-run capability.

## Database migration

Use expand/migrate/contract:

1. Add backward-compatible schema.
2. Deploy writers/readers tolerant of both.
3. Backfill with checkpoints.
4. Switch reads behind a flag.
5. Verify.
6. Remove old field only after all consumers migrate.

---

# 12. Testing in production

Safe techniques:

- Synthetic partner/account/route with clearly tagged data.
- Continuous canary transaction/search.
- Read-only shadow.
- Feature-flagged small traffic.
- Fault injection limited by blast radius and abort threshold.

Do not use real customer money/bookings for uncontrolled experiments. Provide cleanup and audit for synthetic records.

---

# 13. Observability design

## Signals

- Metrics for aggregate health and SLO.
- Structured logs for discrete diagnostics.
- Distributed traces for request/dependency path.
- Audit logs for sensitive/business transitions.
- Reconciliation reports for correctness across systems.

## Correlation

Carry:

```text
trace_id
request_id
workflow/search/payment/booking ID
supplier/provider request reference
event_id and causation_id
config/rule/schema version
```

Do not put raw PII/secrets into identifiers.

## RED and USE

Services:

- Rate.
- Errors.
- Duration.

Resources:

- Utilization.
- Saturation.
- Errors.

Distributed workflows additionally need:

- State count.
- Oldest item age.
- Queue/backlog.
- Retry/unknown/reconciliation.

---

# 14. SLO examples

## Supplier bookings API

- 99.9% availability.
- 99% p95 under 200 ms for valid ordinary page.
- 99% of booking changes visible within 30 seconds.
- Zero cross-tenant access.

## Flight search

- 99.95% session-create availability.
- 95% initial snapshot under 500 ms.
- 99% useful results under 2 seconds where supplier coverage exists.
- Reconnect success for retained session >99.9%.

## Booking

- Zero confirmed oversell/double-booking.
- 99.9% hold operations under 500 ms after admission.
- Unknown booking outcome resolved within defined minutes/hours.

## Payment

- Zero ledger imbalance.
- Payment API availability/latency.
- Unknown provider outcomes below threshold and resolved within SLA.
- Reconciliation monetary mismatch below threshold/age.

Use separate SLIs for dependency-caused decline versus platform error.

---

# 15. Dashboards and alerts

## Dashboard layers

1. **Business:** search-to-book, booking success, payment conversion, price mismatch.
2. **SLO:** availability, latency, freshness, error budget.
3. **Dependency:** per supplier/PSP latency/error/quota/circuit.
4. **Pipeline:** queues, CDC lag, DLQ, oldest workflow.
5. **Storage:** DB/cache saturation, replica lag, hot partitions.
6. **Correctness:** duplicate booking, ledger imbalance, reconciliation divergence.

## Alert principles

Page for symptoms requiring immediate action:

- Fast error-budget burn.
- Cross-tenant/security signal.
- Oversell/double-charge/ledger imbalance.
- Growing unknown/reconciliation backlog near SLA.
- All-provider or critical supplier outage.

Ticket for:

- Slow capacity trend.
- One noncritical supplier's low result yield.
- Old DLQ below customer impact threshold.

Every page needs:

- Owner.
- Runbook.
- Dashboard/link.
- Safe mitigation/kill switch.
- Escalation.

### Burn-rate alerts (30-day SLO window)

Burn rate = observed error ratio ÷ (1 − SLO); budget consumed = burn rate × alert window ÷ 720 h (generic/supplemental; Google SRE Workbook, “Alerting on SLOs,” 2018):

| Action | Burn rate | Budget consumed | Long window | Short window |
| --- | --- | --- | --- | --- |
| Page | 14.4× | 2% | 1 h | 5 min |
| Page | 6× | 5% | 6 h | 30 min |
| Ticket | 1× | 10% | 3 days | 6 h |

Alert only when both the long and the short window exceed the rate: the long window proves significance, and the short window resets the alert soon after recovery. For a 99.9% SLO, the error-ratio thresholds are 1.44%, 0.6%, and 0.1%.

---

# 16. Production-readiness review checklist

## Correctness

- Source of truth and invariant documented.
- State machine and idempotency implemented.
- Unknown outcome and reconciliation exist.

## Reliability

- Deadlines, retries, circuit breakers, bulkheads.
- Backpressure and load shedding.
- Multi-AZ/failover and tested recovery.

## Data

- Schema/index/partition.
- Backup/restore and RPO/RTO.
- CDC lag/replay/reconciliation.

## API/security

- AuthN/AuthZ/tenant isolation.
- Pagination/versioning/errors/quotas.
- PII/PCI minimization and audit.

## Operations

- SLOs, dashboards, alerts, runbooks.
- Capacity headroom and cost.
- On-call ownership.

## Delivery

- Automated test layers.
- Backward-compatible migration.
- Canary/rollback.
- Post-launch validation and deprecation plan.

---

# 17. Five-minute interview answer

> I would start from the production invariants: no tenant leakage, no lost incremental updates, no duplicate booking/charge, and bounded behavior when a supplier is slow. Unit tests cover pure policies such as cursor, cache key, TTL, dedup, money, and state transitions. Component tests use the real database/cache/queue to verify constraints, transactions, indexes, TTL, and redelivery. Every supplier connector runs a common contract suite, while OpenAPI and event-schema checks protect external compatibility. A few end-to-end journeys assert durable state and events.
>
> I would then test nonfunctional behavior with production-like skew: burst, soak, cache loss, replica lag, CDC backlog, supplier timeout/429/malformed payload, pod death after each durable step, and failover. Security tests specifically attempt cross-supplier access and cursor/key tampering. Before cutover I would shadow and reconcile old versus new, canary by supplier or market, gate expansion on latency/freshness/correctness SLOs, and retain an immediate rollback. In production, dashboards include supplier latency, cache hit, projection lag, booking/payment state age, and reconciliation—not only CPU and HTTP errors.

