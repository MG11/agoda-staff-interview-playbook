# Compare Architectures and Design a New System

> **Source:** [Reddit — Backend Staff/SSE Agoda interview experience](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) — browser-verified October 2025 Round 3 report; the exact new-system problem was not disclosed.

The reported prompt does not identify the supplied diagrams or new product. Do not invent them. Use this repeatable Staff-level evaluation and instantiate it with the interviewer’s requirements.

## What was asked

Compare supplied architectures, explain their pros/cons and suitable use cases, identify bottlenecks and fixes, and design high-level components for another problem. The report does not disclose the diagrams or the new product.

**Source boundary:** [Audit of this report's Round 3 prompt](../../14-browser-source-audit.md#11-staffsse-flight-booking-and-architecture-comparison); [original-source index](../../sources.md#round-3). The answer below is a reusable evaluation method, not a reconstruction of undisclosed interview diagrams or requirements.

## Beginner guide: compare promises, not the number of boxes

Imagine an interviewer shows two candidate designs and asks Priya which is better.
She first asks what a user needs and what must never go wrong. A design that returns
quickly but loses an irreversible action may be worse than a smaller, slower design
that preserves it. There is no universal “more services is better” rule.

**Actors:** user/client, system owners, external dependencies, background workers,
and operators. Their actual identities depend on the interviewer-supplied problem.
**Simple goal:** trace one operation through both designs under the same workload,
find the first correctness or capacity failure, and propose the smallest safe fix.

**Scope:** evaluation method, ownership, contracts, bottlenecks, failures, and
reversible migration. We cannot reconstruct the undisclosed diagrams or product.
No product-specific requirement in an example below is claimed as reported evidence.

**Original versus practice:** the report says architectures were compared and a new
system designed, but does not publish either. Designs A/B below are representative
teaching sketches. The booking example and all numbers are explicitly hypothetical.
Use them to practice the method, not memorize them as the actual interview question.

Read this guide, issue examples, and walkthrough; then apply the 15-step checklist
to the diagrams actually supplied. Capacity and the worked example demonstrate
how to justify a recommendation, not a mandatory target architecture.

### Small glossary

| Term | Meaning in a comparison |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| Invariant | Business rule that every valid execution must preserve |
| Critical path | Work the user must wait for before receiving the promised result |
| Source of truth / projection | Authoritative owner / derived copy for reads |
| Fan-out / amplification | Downstream work multiplied from one incoming request |
| Bulkhead / backpressure | Dependency isolation / slowing work to fit safe capacity |
| Outbox / idempotency | Messages saved with state / safe repetition of one intended action |
| Shard / hot key | Ownership partition / one disproportionately busy record |
| Saga / reconciliation | Cross-owner workflow / comparing records to repair disagreement |
| SLO / error budget | Measurable target / allowed unreliability within that target |
| RPO / RTO / fencing | Tolerated loss / recovery time / excluding stale writers |

### Issues explained: representative review findings

Each example is **hypothetical**. Ask whether the supplied diagram/implementation
actually has the condition before declaring it defective.

#### One transaction spans a slow external call

**Meaning:** local locks/connections remain occupied while an independent service works.
**Example:** the later hypothetical supplier booking holds a DB connection for two seconds.
**Impact:** at 231 write TPS roughly 462 connections are occupied; unrelated requests
can fail even though CPU is low. A rollback still cannot undo supplier success.
**Fix:** persist pending intent with a stable reference, commit, then call through a
bounded adapter and persist the outcome; return processing when appropriate.
**Tradeoff:** the user may need polling and repair infrastructure. If synchronous
latency is mandatory, retain bounded calls without holding transactional locks.

#### A queue is added without a durable publishing boundary

**Meaning:** writing a record and publishing its event are separate operations.
**Example:** the DB commits a hypothetical order, then the process dies before enqueueing it.
**Impact:** downstream work never happens; reversing the order instead risks an event
describing state that never committed.
**Fix:** use local state plus outbox, a reliable relay, deduplicated consumption, and
reconciliation for externally visible effects.
**Tradeoff:** eventual progress, relay lag, and replay procedures are new obligations.
A queue logo alone proves neither durability nor exactly-once business effects.

#### Every service can mutate the same business record

**Meaning:** ownership exists on slides but not at the write boundary.
**Example:** in a hypothetical stock system, checkout and admin workers independently
decrement a shared count with different validation rules.
**Impact:** one path bypasses the no-negative-stock invariant, and schema changes
require coordinated deployments despite “independent microservices.”
**Fix:** assign one transactional owner and make other actors use its guarded commands;
read replicas/projections serve separate read needs.
**Tradeoff:** the owner can become hot; partition or modularize by real invariant
boundaries rather than allowing uncontrolled shared writes for convenience.

#### Calling a derived view strongly consistent

**Meaning:** a cache/index may lag the owning database even if its local reads are fast.
**Example:** a hypothetical index shows an object available after its owner withdrew it.
**Impact:** decisions based on the view violate correctness or mislead users.
**Fix:** state freshness/age, perform invariant-sensitive writes at the authority, and
define stale-serving/cache-outage behavior independently of write guarantees.
**Tradeoff:** rechecks add latency and conflicts. Not every browse result needs strong
consistency; impose it only where the business rule demands it.

## 1. Clarifying questions

- Business operation, correctness invariant, users, traffic, payload, and growth?
- Latency, availability, durability, freshness, and geography?
- Read/write ratio, hot-key pattern, compliance, and cost limit?
- Which parts of each supplied design are fixed?
- What failure or bottleneck matters most?

## 2. Functional requirements

Restate only the critical use cases and identify:

- synchronous user path;
- asynchronous side effects;
- source of truth;
- externally integrated operations;
- administrative/recovery workflows.

## 3. Nonfunctional requirements

Rank them rather than saying “highly scalable”:

```text
correctness invariant > durability > availability/latency target
> freshness > throughput > cost
```

Call out where one requirement may be relaxed.

## 4. Capacity

Calculate before choosing infrastructure. Example:

```text
20M requests/day / 86,400 ≈ 231 QPS average
10× peak ≈ 2,310 QPS
10% writes ≈ 231 write TPS peak
5 KB/object × 2M new objects/day ≈ 10 GB/day raw
```

Then model fan-out, replication, cache hit rate, retention, and hot tenants.

## 5. Entities/data ownership

For each entity, name one authoritative owner. Avoid a shared database that lets multiple services mutate the same rows. Define IDs, state machines, idempotency identity, and immutable events.

## 6. API/contracts

Review:

- resource-oriented method semantics;
- request/response schema and versioning;
- pagination/filtering;
- idempotency and conditional writes;
- authentication/authorization;
- timeout, retry, and error contract.

## 7. Database/schema/indexes

Choose from access patterns and invariants:

- relational for transactions/constraints;
- key-value for simple high-scale key access;
- search index as derived projection;
- object storage for large immutable payloads.

For every index, state the query it serves and its write/storage cost.

## 8. Architecture comparison

```mermaid
flowchart TB
    subgraph A[Design A: synchronous/shared]
      A1[API] --> A2[Shared Service/DB]
      A1 --> A3[External Dependencies]
    end
    subgraph B[Design B: owned/durable]
      B1[API] --> B2[Domain Owner + DB/Outbox]
      B2 -. events .-> B3[(Queue/Log)]
      B3 --> B4[Async Consumers/Projections]
      B2 --> B5[Bounded External Adapter]
    end
```

Score both with evidence:

| Dimension | Questions |
|---|---|
| Correctness | Where is invariant enforced? Can duplicate work change outcome? |
| Availability | What is the blast radius and degraded mode? |
| Latency | Sequential fan-out, queue wait, lock contention, cold cache? |
| Scale | Partition key, hot key, amplification, connection limits? |
| Recovery | Durable state, replay, reconciliation, RPO/RTO? |
| Operability | Ownership, deployability, observability, backfill? |
| Security/cost | Trust boundaries, data spread, always-on infrastructure? |

### Architecture walkthrough: how to interrogate the representative sketches

The A/B drawing is a **conceptual comparison**, not the undisclosed interview diagram
or a deployment plan. There are no literal client nodes in it; begin by adding the
actual caller and response promise verbally. A solid arrow is a call/access, while
the dotted event arrow is asynchronous propagation.

**Design A: synchronous/shared**

- **API:** accepts the request and orchestrates whatever must finish before response.
  Ask which steps are sequential versus parallel; the drawing does not answer that.
- **API → Shared Service/DB:** reads/writes the business record. The label combines
  compute/storage for brevity; ask which component enforces the invariant, which
  pools are shared, and whether external waits hold its connections.
- **API → External Dependencies:** an external call may determine user-visible success.
  Ask for timeout, retry identity, status lookup, and degraded behavior. The arrow
  does not prove an external transaction participates in the DB commit.

**Design B: owned/durable**

- **API → Domain Owner + DB/Outbox:** one owner validates the command and commits state
  with outgoing work. A combined box can be a module in a monolith plus its tables.
- **Owner → Queue/Log:** an outbox relay asynchronously publishes committed events.
  The bus is transport/replay infrastructure, not the authoritative business record.
- **Queue → Async Consumers/Projections:** workers deduplicate, then update read views
  or perform noncritical side effects. Ask which consumer effects need their own
  durable operation identity and whether lag meets the stated freshness target.
- **Owner → Bounded External Adapter:** isolate external concurrency, timeouts, and
  provider translation. The drawing does not dictate synchronous versus queued
  invocation; choose it based on what the response must promise.

**Source of truth:** identify the owning business store in each candidate, then
identify external truth for any irreversible remote action. An index or queue can
rebuild derived data but cannot prove a supplier never booked or a bank never charged.

#### Numbered happy-path evaluation

1. Pick one actual use case and name its immutable command identity.
2. Trace validation and the invariant's commit point in A; state what response means.
3. Trace the same operation in B, including state/outbox commit before publication.
4. List everything the user waits for, and separately list background consumers.
5. Use measured latency/rate to estimate connection, lock, and queue pressure.
6. Compare outputs under the same target: a durable pending response is not directly
   equivalent to a fully completed response unless Product permits that difference.
7. Recommend the simpler candidate that meets those constraints, with minimal fixes.

#### Updates, cancellation, and recovery evaluation

1. Apply an amendment or cancellation to the same business entity; ask who authorizes
   it and how a delayed old event is prevented from restoring stale state.
2. If an external effect already happened, identify the explicit compensating action
   and its limitations. In a hypothetical booking, cancellation may cost a penalty.
3. Kill the process immediately before/after each commit/send; list durable evidence
   the next worker uses to distinguish not-sent, unknown, and completed work.
4. Replay a duplicate event and verify it cannot duplicate an irreversible side effect.
5. Lose a queue/cache/region and state RPO/RTO by data class, not one label for all boxes.

#### Tradeoff and failure-recovery conclusion

For the hypothetical booking worked example, a lost response means query the saved
supplier reference before resending; an outbox crash delays progress but does not
lose the pending record. A region failover must fence old owners. B improves this
recovery story at the cost of pending UX, timers, queues, and on-call complexity.
A is still valid when dependencies are fast/bounded and durable identity/ownership
already exist. Do not assign arbitrary scores: cite the workload, observed failure
behavior, and business requirement that make each score defensible.

## 9. Component reasoning

Explain every box through a requirement. Delete boxes that do not serve one. Typical Staff-level improvements:

- isolate external dependencies behind adapters/bulkheads;
- move noncritical work off user path;
- add outbox for DB-to-event atomicity;
- add admission control before saturated resources;
- replace shared mutable database with explicit ownership;
- use cache only when stale semantics are defined.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant D as Domain DB
    participant Q as Event Log
    participant W as Worker
    C->>A: Idempotent command
    A->>D: State change + outbox
    A-->>C: Durable result/state
    D-->>Q: Publish
    Q->>W: At-least-once event
    W->>W: Deduplicate + side effect
```

Also draw one failure sequence, not only happy path.

## 11. Scaling/partitioning

Name the partition key and demonstrate evenness/locality. Cover celebrity tenants, cross-shard operations, rebalancing, read replicas, connection pools, regional ownership, and admission/backpressure.

## 12. Cache/queues

For cache: key, TTL/invalidation, source of truth, stampede, stale policy, and outage behavior. For queue: partition/order scope, retry identity, poison messages, retention, DLQ ownership, replay, and lag SLO.

## 13. Bottleneck/failure review

Use a layered walk:

1. Edge: abuse, burst, payload.
2. Compute: thread/connection pools, GC, CPU.
3. Data: locks, hot partitions, index write amplification.
4. Dependencies: timeout/retry storms, quota, correlated failure.
5. Async: lag, duplicates, poison events.
6. Region/control plane: failover, configuration, deployment.

Quantify the first saturation point and fix it without merely moving it downstream.

## 14. Consistency/availability

Classify each path separately:

- transactional invariant: strong/local consensus;
- cache/search/feed: eventual with freshness metadata;
- cross-service workflow: saga plus reconciliation;
- multi-region: single write owner or consensus, never wishful active-active.

State behavior during partitions.

- CRDTs fit only mergeable types (counters, sets); they cannot enforce a no-oversell invariant: a counter CRDT cannot keep stock ≥ 0 without coordination, and two regions can each sell the last seat.
- Homing each record to one write region avoids conflicts but adds cross-region write latency (tens to hundreds of ms) for remote users; home-region failover must fence the old home (epoch/lease) before promoting another, and loses up to the replication lag unless replication is synchronous.
- RPO/RTO by data class: bookings, payments, ledger RPO ≈ 0 via synchronous/quorum replication, RTO in minutes; search/offer caches rebuildable (no RPO), RTO = warm-up.

## 15. Recommendation/trade-offs

Conclude in this order:

1. Which design meets today’s constraints?
2. Which one fails and at what scale/failure?
3. Minimum changes required.
4. Migration sequence with compatibility/rollback.
5. What future trigger justifies more complexity?

Do not automatically choose microservices/event-driven design. A modular monolith with one transactional database is often superior at modest scale; extract only where ownership, deployment, scaling, or failure isolation requires it.

## Worked example (illustrative)

The reported diagrams were not disclosed; this hypothetical instantiation shows the method. Booking confirmation with an external supplier at §4's 231 write TPS peak, supplier call ≈ 2 s on average, local transaction ≈ 10 ms (illustrative assumptions):

| | A: request holds a DB connection across the supplier call | B: `PENDING` + outbox + bounded supplier adapter |
|---|---|---|
| DB connections in use (Little's Law) | 231/s × 2 s ≈ 462, beyond a typical pool | 231/s × ~10 ms ≈ 2–3 |
| Timeout, then client retry | No durable record of the attempt, so a retry can book the supplier twice (double-booking) | The `PENDING` row stores the supplier idempotency key, so every retry reuses it; a timeout becomes `UNKNOWN` → reconciliation |
| Supplier slowdown | Pool exhaustion fails unrelated endpoints | Queue age grows; the adapter's concurrency cap protects supplier and DB |
| Cost | Simplest; answer in one response | Relay, reconciliation, and status polling/notification to own |

Recommend B inside the existing service and database (an outbox table, not a new service). Roll out behind a per-market flag with a canary, with no shadow writes to real suppliers; roll back by disabling the flag while the relay drains the outbox idempotently.

## Testing/metrics

Test the invariant, duplicate/reorder, timeout ambiguity, overload, queue/cache loss, shard/region failure, replay, and migration parity. Measure saturation, error budget, latency decomposition, dependency error/timeout, queue age, hot-key skew, reconciliation mismatch, and cost per business operation.

## Follow-ups

**How do you compare objectively?** Same quantified workload, failure matrix, and weighted requirements.  
**Biggest red flag?** An invariant with no single enforcement point or unrecoverable side effect.  
**How migrate?** Strangler path, shadow reads/writes only where safe (never shadow writes to real suppliers), backfill from a snapshot plus its commit-ordered CDC position (never an insert-time sequence), compare, cut over, rollback.

**Interviewer checkpoint:** After restating each design's invariant and tracing one failure, pause: "Should correctness under timeout and retry outrank latency and cost when I rank these designs, and is either design's database or supplier integration fixed?"

## Learning resources

Evidence: [original architecture-comparison report](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda)
and [specific audit](../../14-browser-source-audit.md#11-staffsse-flight-booking-and-architecture-comparison)
explain why the actual product/diagrams cannot be reconstructed.
These are **technical learning, not evidence of the undisclosed designs**:

- [Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html): evaluate the DB-to-event boundary rather than merely presence of a queue.
- [Saga pattern](https://microservices.io/patterns/data/saga.html): distinguish compensation from local rollback.
- [Google SRE handling overload](https://sre.google/sre-book/handling-overload/): compare admission, saturation, and graceful degradation.
- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): review safe/idempotent HTTP semantics without confusing method names with business-effect guarantees.

## Spoken close

> I would not rank diagrams by fashion. I first establish the invariant and measured workload, then compare ownership, critical-path amplification, partitioning, failure isolation, recovery, operability, security, and cost. I recommend the simplest design that meets today’s SLOs, plus a reversible migration path and explicit trigger for the next level of complexity.

