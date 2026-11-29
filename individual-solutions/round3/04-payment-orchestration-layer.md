# Multi-Party Payment Orchestration Layer

> **Source:** [Hello Interview — Design a Payment Orchestration Layer](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda) — browser-verified prompt visibly associated with Agoda and PayPal; no numeric throughput was stated.

## 1. Clarifying questions

- Pay-in only, or also split settlement/payout?
- Parties, currencies, taxes, commissions, refunds, and chargebacks?
- Which providers support authorization/capture, transfers, and idempotency?
- Required customer-visible atomic outcome?
- Throughput, compliance regions, and money-movement deadlines?

The key clarification: independent processors, banks, and tax systems cannot participate in one ACID transaction.

## 2. Functional requirements

- Create payment intent and calculate versioned split.
- Authorize/capture customer funds.
- Record balanced platform ledger.
- Accrue merchant/tax/platform liabilities.
- Settle/payout parties.
- Void/refund/reverse and reconcile.
- Expose processing, failed, and manual-review states.

## 3. Nonfunctional requirements

- No unintended double charge/payout.
- Immutable, auditable money history.
- Durable recovery from unknown external outcomes.
- Strong tenant/role isolation and PCI minimization.
- High availability without weakening financial correctness.

## 4. Capacity

Assume 100 million payment operations/day and 5× peak:

```text
average ≈ 1,157 TPS
peak ≈ 5,800 TPS
6 ledger entries/payment => 600 million entries/day
```

Ledger and reconciliation storage must be partitioned and lifecycle-managed.

## 5. Entities/state

```text
payment_intent, payment_attempt, split_plan(version),
ledger_account, journal, ledger_entry,
settlement_instruction, payout, refund, outbox, provider_event
```

```text
REQUIRES_ACTION -> PROCESSING -> AUTHORIZED -> CAPTURED
PROCESSING -> UNKNOWN -> resolved by query/webhook/reconciliation
```

Money uses integer minor units plus currency; entries in a journal balance to zero per currency.

## 6. API

```http
POST /v1/payment-intents       # Idempotency-Key
POST /v1/payment-intents/{id}/confirm
POST /v1/payment-intents/{id}/capture
POST /v1/refunds               # Idempotency-Key
GET  /v1/payment-intents/{id}
```

Mutating responses include resource version and stable operation identity.

## 7. Database/indexes

- Strong relational store for payment/workflow and double-entry ledger.
- Unique `(merchant_id, idempotency_key, operation_type)`.
- Unique provider event ID and provider operation reference.
- Ledger primary `(account_id, sequence)`; journal ID immutable.
- Work index `(state, next_retry_at)`.
- Outbox committed with state/ledger transaction.

## 8. Architecture

```mermaid
flowchart LR
    Client --> API[Payment API]
    API --> Risk[Risk / Compliance]
    API --> Orch[Payment Orchestrator]
    Orch --> DB[(Payment DB + Ledger + Outbox)]
    Orch --> Router[Provider Router]
    Router --> PSP[Processors / Banks]
    Orch --> Tax[Tax Service]
    DB -. facts .-> Bus[(Event Bus)]
    Bus --> Settle[Settlement / Payout]
    Bus --> Notify[Notifications]
    Recon[Reconciliation] --> DB
```

## 9. Components

- Orchestrator persists each step and stable external idempotency key.
- Provider adapters normalize APIs/statuses.
- Ledger records economic facts, not provider claims alone.
- Settlement batches independent liabilities after captured funds.
- Reconciliation compares provider/bank statements to internal records.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant C as Client
    participant O as Orchestrator
    participant P as PSP
    participant D as DB/Ledger
    participant S as Settlement
    C->>O: Confirm payment
    O->>P: Authorize/Capture(stable key)
    P-->>O: Success or timeout
    O->>D: State + balanced journal + outbox
    D-->>S: Captured-liability event
    S->>S: Tax/merchant/platform settlement
```

On timeout after send, store `UNKNOWN`; query the same provider reference before any new attempt.

## 11. Scaling/partitioning

- Payment home shard by merchant/payment ID.
- Ledger account confined to one shard where possible.
- Per-provider/merchant/currency bulkheads and rate limits.
- Separate online pay-in from payout/reconciliation workloads.
- Avoid a single globally hot ledger account; use hierarchical subaccounts and controlled rollups.

## 12. Cache/queues

- Never cache authoritative balances as the write source.
- Cache configuration/routing with versions and safe expiry.
- Event bus for captured liabilities and notifications.
- Durable command queue for retries, settlement, payout, and reconciliation.
- DLQ/manual review includes ownership and replay controls.

## 13. Failures

- PSP timeout: unknown, lookup/webhook/reconciliation.
- Tax unavailable: use approved versioned quote policy or keep pending; never invent tax.
- Capture succeeds, DB response lost: stable key and provider reference recover result.
- One payout fails: retain liability and retry that instruction; do not reverse unrelated parties automatically.
- Refund exceeds captured amount: atomic ledger/payment guard.
- Provider webhook duplicate/out of order: signed event, unique ID, transition guard.

## 14. Consistency/availability

- Strong consistency inside payment state + ledger + outbox transaction.
- Saga across external systems; no false claim of global atomicity.
- Customer-visible outcome can be atomic logically—confirmed only when required pay-in conditions hold—while downstream settlement is eventual.
- During ambiguity expose `PROCESSING`, not failed.

## 15. Trade-offs

Authorization then capture reduces irreversible partial outcomes but adds latency and expiry. Central orchestration improves audit/repair but must not become the owner of provider/domain secrets. Splits recorded as liabilities decouple customer payment success from slower multi-party payouts.

## Security/testing/metrics

Tokenize cards; isolate PCI zone; encrypt secrets/PII; signed webhooks; maker-checker for manual adjustment; immutable audit. Test crash/timeouts at every boundary, duplicate operations/webhooks, partial payout/refund, FX rounding, unbalanced journal rejection, provider outage, and statement mismatch. Monitor success/decline/unknown, duplicate suppression, unbalanced journal count (must be zero), reconciliation breaks, payout/refund age, and provider/currency exposure.

## Follow-ups

**Can it be one atomic transaction?** No; use local transactions, idempotent external commands, state machine, compensation, and reconciliation.  
**Exactly once?** Exactly-once financial effect through stable IDs and uniqueness, despite at-least-once delivery.  
**Why a ledger?** Payment status alone cannot represent balances, splits, reversals, or audit.

## Spoken close

> I separate the atomic local financial boundary from non-atomic external execution. Payment state, balanced ledger entries, and outbox commit together; provider, tax, settlement, and payout steps use durable idempotent sagas. Unknown outcomes remain processing until webhooks, status queries, or reconciliation resolve them.

