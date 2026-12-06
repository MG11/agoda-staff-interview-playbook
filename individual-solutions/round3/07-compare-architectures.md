# Compare Architectures and Design a New System

> **Source:** [Reddit — Backend Staff/SSE Agoda interview experience](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) — browser-verified October 2025 Round 3 report; the exact new-system problem was not disclosed.

The reported prompt does not identify the supplied diagrams or new product. Do not invent them. Use this repeatable Staff-level evaluation and instantiate it with the interviewer’s requirements.

## What was asked

Compare supplied architectures, explain their pros/cons and suitable use cases, identify bottlenecks and fixes, and design high-level components for another problem. The report does not disclose the diagrams or the new product.

**Source boundary:** [Audit of this report's Round 3 prompt](../../14-browser-source-audit.md#11-staffsse-flight-booking-and-architecture-comparison); [original-source index](../../sources.md#round-3). The answer below is a reusable evaluation method, not a reconstruction of undisclosed interview diagrams or requirements.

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

## Spoken close

> I would not rank diagrams by fashion. I first establish the invariant and measured workload, then compare ownership, critical-path amplification, partitioning, failure isolation, recovery, operability, security, and cost. I recommend the simplest design that meets today’s SLOs, plus a reversible migration path and explicit trigger for the next level of complexity.

