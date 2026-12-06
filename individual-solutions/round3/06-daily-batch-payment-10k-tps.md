# Payment System with Daily Batches at 10,000 TPS

> **Source:** [Hello Interview — Design a Payment System](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda) — browser-verified prompt containing daily batching and 10,000 TPS.

> **Evidence note (updated December 3, 2026):** The full prompt and 10,000-TPS constraint were browser-verified. A December 3, 2026 authenticated browser audit found the question in the Hello Interview catalog, and its timeline lists an Agoda Staff report from late November 2025—but that report describes a 10M-DAU payment gateway, not this generic 10k-TPS daily-batch specification. Confidence: medium for the page association, limited for the exact constraints. These are community reports, not official Agoda confirmation; treat this as high-value payment practice rather than a confirmed Agoda Round 3 assignment.

## What was asked

Design a payment system that requests external approval/denial, holds approved amounts, and batches all transactions daily for final processing, supporting 10,000 transactions/second. The key distinction is online approval followed by a separate daily processing stage.

**Source boundary:** [Audit of this specific prompt and its attribution caveat](../../14-browser-source-audit.md#18-daily-batch-payment-system); [original-source index](../../sources.md#round-3). Daily batching and 10k TPS appear in the generic prompt; the associated Agoda report instead describes a 10M-DAU gateway. Sustained-versus-peak interpretation, batch windows, and storage estimates below are assumptions.

## 1. Clarifying questions

- Is 10k TPS sustained or peak?
- External service authorizes/holds funds, while final capture/settlement is submitted daily?
- Authorization validity and cutoff timezone?
- Batch protocol: file, API, acknowledgment, partial rejection, processing window, and submission deadline?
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
10,000 TPS × 86,400 s = 864,000,000 transactions/day
at 2 KB/transaction ≈ 1.73 TB/day raw
30-day raw retention ≈ 51.8 TB before replication/indexes

batch in a 4 h window: 864M / 14,400 s = 60,000 items/s
batch in a 2 h window: 864M / 7,200 s  = 120,000 items/s
batch files: 864M × ~200 B/line ≈ 173 GB/day

Little's Law (in flight = rate × latency; assume 0.5 s provider latency):
online: 10k/s × 0.5 s ≈ 5,000 calls in flight
per-item batch calls: 60k/s × 0.5 s ≈ 30,000 in flight -> submit chunked files/bulk calls

ledger/outbox: 864M × 6 rows ≈ 5.2B rows/day ≈ 60,000 inserts/s sustained
5.2B × ~200 B ≈ 1 TB/day; × 3 replicas ≈ 3.1 TB/day
30 hot days ≈ 93 TB ≈ $9.3k/month at $0.10/GB-month (illustrative assumption)
```

Storage dollars are modest; write IOPS and shard count dominate. Six ledger/outbox rows per transaction need aggressive partitioning, compact schemas, archival, and reconciled summaries—or, if Finance approves, one summary journal per batch chunk backed by a per-transaction subledger.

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
- Index `(status, auth_expires_at)` for batch eligibility and the expiry scanner (reauthorize or exclude with a safety margin; alert on near-expiry backlog).
- Manifest contains per-shard cutoff watermarks (CDC position or `read_committed` partition offsets—never an insert-time DB sequence), item count, total by currency, and checksum.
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
- Cutoff coordinator records per-shard high watermarks on the commit-ordered CDC/outbox log (CDC position or per-partition offsets read with `read_committed`), not a moving timestamp query or an insert-time sequence: if A gets 101, B gets 102, and B commits first, a cutoff at 102 seals without A, and A later commits behind the watermark and is silently skipped.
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
    Note over B,D: Cutoff records per-shard commit-ordered watermarks (CDC position or read_committed offset)
    B->>D: Claim eligible records up to each shard watermark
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

## Disaster recovery, migration, and ownership

- RPO/RTO by data class: payment, ledger, and outbox RPO ≈ 0 via synchronous/quorum replication, RTO in minutes with fenced failover; the eligible log (replication factor 3) is re-derivable from CDC/outbox; sealed files and manifests sit in versioned cross-region object storage and rebuild deterministically; the provider-configuration cache is rebuildable (no RPO).
- Mid-batch failover: resume from the manifest and per-chunk state, and query the provider by batch/chunk ID before any resubmission. The batch RTO must fit before the submission deadline minus build time; rehearse the DR-region runbook in game days.
- Migration/rollback: version the file format (`schema_version`); dual-run old and new builders and compare item counts, totals by currency, and item-ID sets before cutover; roll back by re-enabling the old builder for unsent chunks. Sealed chunks are never edited—corrections go in adjustment batches.
- Decision rights: Finance owns the cutoff time, sign-off, and breaks; Payments owns hold/reauthorization policy; the provider contract (Partner management) sets protocol, window, and deadlines; the pipeline team owns SLOs and on-call.

## Security/testing/metrics

Encrypt/tokenize payment data, sign/encrypt files, checksum manifests, separate submit/approve roles, immutable audit. Test cutoff races (a lower sequence committing after a higher one), duplicate CDC, crash during build/upload/submit, missing/duplicate ACK, partial rejection, authorization expiry, clock/timezone, DR failover mid-batch, and totals. Measure authorization/unknown rate, outbox lag, per-shard watermark lag, cutoff lag, eligible-versus-batched counts/totals, near-expiry authorizations, checksum mismatch, submit attempts, settlement age, reconciliation breaks, and storage/partition health.

## Follow-ups

**How guarantee none missed?** Atomic outbox/CDC plus per-shard commit-ordered cutoff watermarks and count/amount reconciliation.\
**What if batch times out?** Query same batch identity; do not regenerate under a new identity.  
**One giant file?** No—immutable bounded partitions with a root manifest.

**Interviewer checkpoint:** After capacity, pause: "Is 10k TPS sustained around the clock, and what processing window and submission deadline does the provider give the batch—that sets 60k–120k items/s?"

## Spoken close

> I separate 10k-TPS authorization from daily settlement. Each approval atomically records payment state, ledger, and outbox; the batch pipeline freezes per-shard commit-ordered cutoff watermarks and creates deterministic checksummed manifests in parallel. Stable batch identities, authorization-expiry checks, per-item outcomes, and reconciliation prevent omissions and duplicates.

