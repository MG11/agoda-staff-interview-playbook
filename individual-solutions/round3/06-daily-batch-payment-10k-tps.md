# Payment System with Daily Batches at 10,000 TPS

> **Source:** [Hello Interview — Design a Payment System](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda) — browser-verified prompt containing daily batching and 10,000 TPS.

> **Evidence note:** The full prompt and 10,000-TPS constraint were browser-verified, but Agoda was not visible in the rendered company list. Treat this as high-value payment practice rather than a confirmed Agoda Round 3 assignment.

## 1. Clarifying questions

- Is 10k TPS sustained or peak?
- External service authorizes/holds funds, while final capture/settlement is submitted daily?
- Authorization validity and cutoff timezone?
- Batch protocol: file, API, acknowledgment, and partial rejection?
- Customer semantics before final batch?

## 2. Functional requirements

- Request approval/denial and hold from external provider.
- Record authorized transaction durably.
- Build deterministic daily cutoff batches.
- Submit, acknowledge, retry, and reconcile batch records.
- Handle expired authorization, cancellation, rejection, refund, and inquiry.

## 3. Nonfunctional requirements

- No authorized transaction omitted or included twice.
- 10k TPS sustained ingestion.
- Auditable cutoff and immutable manifests.
- Provider ambiguity and partial batch failures recoverable.
- Strong security and financial controls.

## 4. Capacity

At 10,000 TPS sustained:

```text
864,000,000 transactions/day
at 2 KB/transaction ≈ 1.73 TB/day raw
30-day raw retention ≈ 51.8 TB before replication/indexes
```

Six ledger/outbox rows per transaction imply over five billion rows/day; aggressive partitioning, compact schemas, archival, and reconciled summaries are necessary.

## 5. Entities/state

```text
payment, authorization, provider_operation,
ledger journal/entry, outbox_event,
cutoff, batch_manifest, batch_item, submission, reconciliation_break
```

```text
CREATED -> AUTHORIZATION_PENDING -> AUTHORIZED
AUTHORIZED -> BATCHED -> SUBMITTED -> SETTLED
repair: UNKNOWN_AUTH, AUTH_EXPIRED, REJECTED, REVERSAL_PENDING
```

## 6. API

```http
POST /v1/payments              # Idempotency-Key
GET  /v1/payments/{id}
POST /v1/payments/{id}/cancel
GET  /v1/batches/{batch_id}
```

The payment response distinguishes held/authorized from finally settled.

## 7. Database/indexes

- Horizontally partitioned transactional SQL/KV with conditional writes.
- Unique merchant/idempotency key and provider operation reference.
- Daily/time-bucket partition plus hash/payment shard.
- Index `(state, authorization_expires_at)` for batch eligibility.
- Manifest contains cutoff high watermark, item count, total by currency, and checksum.
- Archive immutable files/statements in object storage.

## 8. Architecture

```mermaid
flowchart LR
    Client --> API[Payment API]
    API --> Auth[Authorization Orchestrator]
    Auth --> Provider[External Approval / Hold]
    Auth --> Store[(Payment + Ledger + Outbox Shards)]
    Store -. CDC/outbox .-> Eligible[(Eligible Transaction Log)]
    Cutoff[Cutoff Coordinator] --> Builder[Parallel Batch Builders]
    Eligible --> Builder
    Builder --> Object[(Immutable Batch Files)]
    Builder --> Submit[Submission Service]
    Submit --> Provider
    Provider --> Ack[ACK / Settlement Files]
    Ack --> Recon[Reconciliation]
    Recon --> Store
```

## 9. Components

- Online path owns authorization and durable state.
- CDC/outbox prevents a committed authorization from being lost between DB and batch pipeline.
- Cutoff coordinator records a high watermark, not a moving timestamp query.
- Builders deterministically partition and checksum items.
- Submission/reconciliation tracks batch and per-item outcome.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Authorization
    participant P as Provider
    participant D as Store
    participant B as Batch Pipeline
    C->>A: Payment request
    A->>D: Persist stable operation
    A->>P: Approve/hold
    P-->>A: Approved
    A->>D: AUTHORIZED + ledger + outbox
    Note over B,D: Daily cutoff captures durable high watermark
    B->>D: Claim eligible records <= watermark
    B->>P: Submit immutable manifest/file
    P-->>B: Batch/per-item ACK
    B->>D: SETTLED or repair state
```

## 11. Scaling/partitioning

- Hash-shard online writes; time subpartitions for lifecycle.
- Parallel batch builders own non-overlapping shard/range partitions.
- Global cutoff metadata is tiny; data processing remains distributed.
- Aggregate totals hierarchically by shard/currency.
- Separate authorization capacity from batch/reconciliation IO.

## 12. Cache/queues

- Cache provider configuration, not payment truth.
- Outbox/CDC is the eligibility feed.
- Durable queues for provider calls, batch submission, and repair.
- Backpressure batch builders rather than overload DB/provider.
- DLQs require reconciliation case creation.

## 13. Failures

- Approval timeout after send: `UNKNOWN_AUTH`; query provider reference.
- Commit succeeds, event publisher dies: outbox/CDC republishes.
- Builder crashes: deterministic claim/manifest regenerates same identity/checksum.
- Submit timeout: query batch ID; never create a different batch blindly.
- Partial reject: settle accepted items, place rejects into explicit repair/reversal.
- Authorization near expiry: exclude or reauthorize according to contract before submission.
- Late-arriving pre-cutoff transaction: watermark/CDC position defines inclusion and next-batch policy.

## 14. Consistency/availability

- Payment state, ledger, and outbox commit atomically per transaction.
- Batch is not “all-or-nothing” unless provider guarantees it; track item outcomes.
- Cutoff snapshot is repeatable and auditable.
- Online API can remain available during batch delay, subject to authorization validity.
- Settlement status is eventual and reconciled.

## 15. Trade-offs

Database scans are simple but unsafe/expensive at 864M records/day; CDC/outbox with cutoff watermark scales and closes the publish gap. Larger files reduce provider overhead but increase replay blast radius; use bounded immutable partitions under one logical daily run.

## Security/testing/metrics

Encrypt/tokenize payment data, sign/encrypt files, checksum manifests, separate submit/approve roles, immutable audit. Test cutoff races, duplicate CDC, crash during build/upload/submit, missing/duplicate ACK, partial rejection, authorization expiry, clock/timezone, and totals. Measure authorization/unknown rate, outbox lag, cutoff lag, eligible-versus-batched counts/totals, checksum mismatch, submit attempts, settlement age, reconciliation breaks, and storage/partition health.

## Follow-ups

**How guarantee none missed?** Atomic outbox/CDC plus explicit cutoff high watermark and count/amount reconciliation.  
**What if batch times out?** Query same batch identity; do not regenerate under a new identity.  
**One giant file?** No—immutable bounded partitions with a root manifest.

## Spoken close

> I separate 10k-TPS authorization from daily settlement. Each approval atomically records payment state, ledger, and outbox; the batch pipeline freezes a durable cutoff watermark and creates deterministic checksummed manifests in parallel. Stable batch identities, authorization-expiry checks, per-item outcomes, and reconciliation prevent omissions and duplicates.

