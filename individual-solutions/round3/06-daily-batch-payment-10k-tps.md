# Payment System with Daily Batches at 10,000 TPS

> **Source:** [Hello Interview — Design a Payment System](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda) — browser-verified prompt containing daily batching and 10,000 TPS.

> **Evidence note (updated December 3, 2026):** The full prompt and 10,000-TPS constraint were browser-verified. A December 3, 2026 authenticated browser audit found the question in the Hello Interview catalog, and its timeline lists an Agoda Staff report from late November 2025—but that report describes a 10M-DAU payment gateway, not this generic 10k-TPS daily-batch specification. Confidence: medium for the page association, limited for the exact constraints. These are community reports, not official Agoda confirmation; treat this as high-value payment practice rather than a confirmed Agoda Round 3 assignment.

## What was asked

Design a payment system that requests external approval/denial, holds approved amounts, and batches all transactions daily for final processing, supporting 10,000 transactions/second. The key distinction is online approval followed by a separate daily processing stage.

**Source boundary:** [Audit of this specific prompt and its attribution caveat](../../14-browser-source-audit.md#18-daily-batch-payment-system); [original-source index](../../sources.md#round-3). Daily batching and 10k TPS appear in the generic prompt; the associated Agoda report instead describes a 10M-DAU gateway. Sustained-versus-peak interpretation, batch windows, and storage estimates below are assumptions.

## Beginner guide: approved now does not mean settled now

Imagine Mira makes payment P101 through fictional DayPay. The provider approves
and holds the amount at lunchtime. Tonight a batch sends P101 with the day's other
eligible transactions for final processing. DayPay must prove P101 was neither
forgotten nor processed twice, even if a builder or submission worker crashes.

**Actors:** payer/merchant, online authorization service, approval provider,
cutoff coordinator, batch builders, submission service, and Finance/reconciliation.
**Simple goal:** safely turn online approvals into an auditable daily processing run.

**Scope:** authorization, eligibility, cutoff, immutable files/manifests, submission,
item-level settlement, cancellation/expiry, and repair. The provider's banking
internals and an unspecified all-or-nothing file protocol are not assumed.

**Original versus practice:** the generic prompt supplies 10k TPS and daily batching,
not an original component design. The Agoda-linked timeline describes a different
10M-DAU gateway; this page does not convert that into evidence of these exact constraints.
Sustained load, processing windows, shards, and file format are practice assumptions.

Read the issues and architecture walkthrough before the capacity arithmetic.
Then follow the state and critical flow, and finish with cutoff/DR tests. The
15-step answer retains every numeric assumption and detailed recovery policy.

### Small glossary

| Term | Meaning for DayPay |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| Authorization / settlement | Approved held funds / later final processing outcome |
| TPS / in flight | Transactions per second / calls sent but not yet finished |
| CDC / outbox | Committed database change feed / work saved with payment state |
| Watermark / cutoff | Closed committed-log boundary / membership policy for a daily run |
| Manifest / checksum | Immutable list of chunks, counts, totals / integrity fingerprint |
| ACK / partial rejection | Provider acknowledgment / only some items failed |
| Idempotency | Repeating the same operation/chunk does not create a second effect |
| Shard / backpressure | Non-overlapping data partition / slowing builders to safe capacity |
| RPO / RTO / DLQ | Tolerated loss / recovery time / failed-work quarantine with an owner |

### Issues explained: batch correctness is membership plus outcome

These are hazards of possible implementations, not facts about an undisclosed
starting system.

#### Paging by insert sequence across a daily cutoff

**Meaning:** an allocated sequence number says when an insert happened, not when its
transaction became committed and visible.
**Example:** A allocates 101, B allocates 102 and commits first; the batch checkpoints
102, then A commits. Advancing to `>102` loses A forever.
**Impact:** an approved payment is silently absent even though timestamps and counts
look plausible on each individual page.
**Fix:** seal per-shard commit-ordered CDC positions or transactional-log offsets,
then reconcile item membership/counts/amounts through those closed watermarks.
**Tradeoff:** the cutoff is a vector, not one magic global counter. Define how each
shard maps to the business day and where late commits belong.

#### Thinking 10k online TPS means 10k batch items/sec is enough

**Meaning:** a full day's work must fit into a much smaller processing window.
**Example:** at sustained 10k TPS, 864M items need 60k items/sec in four hours.
**Impact:** a pipeline sized only for ingestion misses its submission deadline;
authorizations can expire while backlog grows.
**Fix:** size build/upload/submission and recovery headroom separately, use bulk
protocols where supported, and parallelize non-overlapping shards/chunks.
**Tradeoff:** burst batch capacity and bandwidth cost more; if 10k is merely peak,
measure actual daily volume before committing to the sustained-load budget.

#### Generating a new batch identity after a timeout

**Meaning:** submission may have succeeded even if its ACK was lost.
**Example:** chunk C7 is accepted; a retry creates C8 containing exactly the same payments.
**Impact:** the provider can process both, creating duplicate settlement.
**Fix:** freeze chunk identity/content/checksum, persist submission intent, query the
same batch/chunk identity, and resend only under the provider's idempotency contract.
**Tradeoff:** the provider must support status or deduplication; without it, resolve
ambiguity through reconciliation/manual review rather than blind automatic replay.

#### Treating approval or file ACK as final money truth

**Meaning:** authorization can expire, and a file acknowledgment may not be an
item-level settlement result.
**Example:** P101 expires before submission while P102 is accepted and P103 rejected.
**Impact:** marking the entire file settled hides unpaid or duplicate obligations.
**Fix:** check authorization lifetime near submission, track batch and item outcomes
separately, and repair/reverse rejected items under the provider contract.
**Tradeoff:** partial state and per-item audit cost storage, but one batch status
cannot safely replace them unless the provider guarantees atomic processing.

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

### Architecture walkthrough: online path and daily path meet at committed facts

This **conceptual HLD** is not an actual banking deployment. Solid arrows include
calls and async worker reads; dotted CDC/outbox propagation is background work.
Mira waits for authorization status, not tonight's builders and settlement files.

- **Client → Payment API → Authorization Orchestrator:** validate and bind one
  intended payment to durable operation identity before asking for approval.
- **Authorization → External Approval/Hold:** the provider approves/denies and owns
  its hold outcome. Unknown approval remains inquiry work, not batch-eligible success.
- **Authorization → Payment/Ledger/Outbox Shards:** commit known approved state and
  appropriate financial records/outbox atomically. These shards own internal records.
- **Store → Eligible Transaction Log:** CDC/outbox carries committed eligibility.
  The feed must include later cancellation/repair facts, not only first approvals.
- **Cutoff Coordinator → Parallel Batch Builders:** freeze per-shard boundaries and
  assign disjoint work. The coordinator owns membership metadata, not every payment.
- **Eligible Log → Builders:** consume eligible state through each frozen boundary,
  applying changes in order so cancelled/excluded work is not included accidentally.
- **Builders → Immutable Batch Files:** write deterministic bounded chunks and root
  manifest with item IDs, currency totals, count, and checksum.
- **Builders → Submission Service → Provider:** pass sealed references, not an
  unrepeatable live query. Persist per-chunk submission intent before external send.
- **Provider → ACK/Settlement Files → Reconciliation:** receive asynchronous batch
  and per-item evidence; an upload ACK may be earlier than settlement.
- **Reconciliation → Store:** record guarded settled/rejected/repair transitions and
  audited corrections; sealed files are never edited to rewrite history.

The sequence diagram's batch-to-store claim abbreviates the log-based frozen
membership: it must not become a moving database timestamp scan.
An eligibility log is replayable derived evidence; payment shards and immutable
manifests retain the internal audit trail, while provider statements prove outcomes.

#### Numbered happy path

1. P101's authorization operation is saved before the external hold request.
2. Approved evidence commits authorized state plus ledger/outbox.
3. The committed feed delivers P101 to its eligibility partition.
4. The daily coordinator records a closed watermark for every participating shard.
5. Builders select eligible items within that vector, claim them once, and seal chunks.
6. Counts, item sets, and currency totals reconcile before submission sign-off.
7. Submission sends stable chunk identities and records ACKs/outcomes.
8. Reconciliation marks accepted items settled and opens explicit cases for rejects.

#### Cancellation, expiry, and next-run inclusion

1. Before sealing, cancellation becomes an ordered fact that removes eligibility
   and initiates any required provider void.
2. After sealing, do not mutate files. Record an explicit adjustment and coordinate
   its ordering with submission under the provider's cancellation/void protocol.
3. After sending, cancellation needs provider outcome inquiry and a reversal/refund
   workflow; deleting the local payment is not a valid cancellation.
4. Near-expiry items are excluded or reauthorized under contract before submission.
5. Commits beyond a shard watermark follow the documented next-run policy, even
   when their business timestamps appear to precede the cutoff.

#### Recovery and tradeoffs

Builder restart reproduces the same item identity/content and checksums. Upload
and submit failures resume persisted chunk state; unknown send queries the original
identity. Partial ACKs settle only known successful items. A DR run resumes the
manifest and per-chunk outcomes, with writers fenced before promotion. Parallel
immutable chunks limit replay blast radius but add manifests, claim coordination,
and close procedures; one huge mutable file is simpler only until the first failure.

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

## Learning resources

Evidence: [daily-batch prompt](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda)
and [attribution audit](../../14-browser-source-audit.md#18-daily-batch-payment-system).
These are **technical learning, not proof of an Agoda 10k-TPS assignment**:

- [Kafka `read_committed`](https://kafka.apache.org/documentation/#consumerconfigs_isolation.level): last-stable-offset boundaries and transactional visibility.
- [PostgreSQL transaction information](https://www.postgresql.org/docs/current/functions-info.html): transaction IDs/snapshots and why insert sequences are not commit ordering.
- [Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html): avoiding the committed-payment/unpublished-event gap.
- [Stripe payment holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): why approval has an expiry and batch timing needs provider-specific limits.

## Spoken close

> I separate 10k-TPS authorization from daily settlement. Each approval atomically records payment state, ledger, and outbox; the batch pipeline freezes per-shard commit-ordered cutoff watermarks and creates deterministic checksummed manifests in parallel. Stable batch identities, authorization-expiry checks, per-item outcomes, and reconciliation prevent omissions and duplicates.

