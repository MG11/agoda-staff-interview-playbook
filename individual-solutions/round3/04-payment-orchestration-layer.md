# Multi-Party Payment Orchestration Layer

> **Source:** [Hello Interview — Design a Payment Orchestration Layer](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda) — browser-verified prompt visibly associated with Agoda and PayPal; no numeric throughput was stated.

## What was asked

Design a high-throughput marketplace payment layer that coordinates multi-party splits across internal services, external processors, banks, and tax APIs. Provide an atomic business outcome and a robust strategy for partial failures.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#17-payment-orchestration); [original-source index](../../sources.md#round-3). No numeric throughput or exact round was stated. The local ledger boundary and external saga below are proposed ways to meet the business goal, not a source-mandated distributed transaction.

## 1. Clarifying questions

- Pay-in only, or also split settlement/payout?
- Parties, currencies, taxes, commissions, refunds, and chargebacks?
- Which providers support authorization/capture, transfers, and idempotency?
- Required customer-visible atomic outcome?
- Throughput, compliance regions, and money-movement deadlines?

The key clarification: independent processors, banks, and tax systems cannot participate in one ACID transaction.

## 2. Functional requirements

- Create payment intent and calculate versioned split with a locked FX quote.
- Authorize/capture customer funds.
- Record balanced platform ledger.
- Accrue merchant/tax/platform liabilities.
- Settle/payout parties after KYC and sanctions screening.
- Void/refund/reverse, handle disputes/chargebacks and clawbacks, and reconcile.
- Expose processing/failed status and review holds.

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
payment_intent, payment_operation, split_plan(version), fx_quote,
ledger_account, journal, ledger_entry, dispute,
settlement_instruction, payout, refund, outbox, provider_event
```

Three separate things, not one state machine:

```text
money facts: INITIATED -> AUTHORIZED -> CAPTURED -> PARTIALLY_REFUNDED -> REFUNDED
pre-money terminals: DECLINED | VOIDED | AUTH_EXPIRED; FAILED only before money moves
operation: payment_operation(type AUTHORIZE|CAPTURE|VOID|REFUND, amount,
           idempotency_key, provider_ref, status PENDING|SUCCEEDED|FAILED|UNKNOWN)
hold: review_hold + reason (orthogonal flag, not a state)
```

- After capture, only refunds and chargebacks change the money state. Each attempt has its own provider idempotency key; `UNKNOWN` is resolved by query of the known provider reference, webhook, or reconciliation.
- Workflow-visible `CAPTURE_PENDING | CAPTURED | CAPTURE_FAILED | CAPTURE_UNKNOWN` derive from the latest capture operation; money facts stay monotonic.
- 3DS `REQUIRES_ACTION` is a `PENDING` authorize operation with an expiry; abandonment or cancellation fails that operation, and no money moved.
- Store `auth_expires_at` per authorization: prefer the PSP value (e.g., Stripe `payment_method_details.card.capture_before`; Stripe docs, retrieved December 3, 2026), else a conservative table owned by Payments Ops.
- Invariants: `Σcaptured ≤ authorized`; `Σrefunded ≤ Σcaptured` (with disputes, `Σrefunded + Σcharged_back ≤ Σcaptured`).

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
- Expiry scanner index `(status, auth_expires_at)`: capture or reauthorize with a safety margin; alert on near-expiry backlog.
- `dispute` unique provider dispute ID; index `(status, evidence_due_at)`.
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
- Provider adapters normalize APIs/statuses and classify declines as soft or hard.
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
- Decline: soft (insufficient funds, issuer unavailable) vs hard (lost/stolen card, closed account, "do not retry"). Retry only soft declines, with backoff and within network reattempt rules such as Mastercard Merchant Advice Codes (generic/supplemental); a hard decline needs a new payment method.
- Capture fails or authorization expires: retry a soft decline as a new capture operation with its own key (a reused key can replay the stored failure) or reauthorize (new operation, own key); otherwise request a new payment method before a deadline, else void and cancel. No liabilities accrue before `CAPTURED`.
- Tax unavailable: use approved versioned quote policy or keep pending; never invent tax.
- Capture succeeds, DB response lost: stable key and provider reference recover result.
- One payout fails: retain liability and retry that instruction; do not reverse unrelated parties automatically.
- Refund exceeds captured amount: atomic ledger/payment guard `Σrefunded ≤ Σcaptured`.
- Provider webhook duplicate/out of order: signed event, unique ID, transition guard.

## 14. Consistency/availability

- Strong consistency inside payment state + ledger + outbox transaction.
- Saga across external systems; no false claim of global atomicity.
- Customer-visible outcome can be atomic logically—confirmed only when required pay-in conditions hold—while downstream settlement is eventual.
- During ambiguity expose `PROCESSING`, not failed.
- RPO/RTO: payment state, ledger, and outbox RPO ≈ 0 via synchronous/quorum replication, RTO in minutes; routing/config caches are rebuildable (no RPO).

## 15. Trade-offs

Authorization then capture reduces irreversible partial outcomes but adds latency and expiry; capture on merchant fulfillment/confirmation versus immediate sale is a per-merchant capture policy owned by Payments with Product (Finance signs off). Central orchestration improves audit/repair but must not become the owner of provider/domain secrets. Splits recorded as liabilities decouple customer payment success from slower multi-party payouts.

## Disputes, payee balances, FX, and compliance

- **Chargebacks:** `dispute(OPEN -> EVIDENCE_SUBMITTED -> WON | LOST)` with `evidence_due_at`. PSPs typically debit the amount plus a fee when the dispute opens (generic/supplemental): post a reversal journal and re-credit if won. Block refunds on a disputed payment (double-loss risk); the contract decides whether the loss hits the merchant/vendor payable or the platform.
- **Negative balances/clawback:** a dispute or refund after payout can make a payee balance negative. Net it against future payouts, keep rolling reserves for risky payees, never pay out below the reserve, escalate aged negatives to invoicing/collections, and write off uncollectible amounts to a loss account with Finance approval.
- **FX locking:** lock `fx_quote(fx_rate_id, as_of, expires_at)` at confirmation; store presentment and settlement amounts and post settlement-rate differences to an FX-difference account. Use ISO 4217 minor-unit exponents (JPY 0, USD 2, KWD 3), an explicit rounding mode, and deterministic remainder allocation so split legs sum exactly; make the refund FX policy explicit.
- **KYC/AML/sanctions:** KYC/KYB before a payee's first payout; sanctions screening at onboarding, on list updates, and before each payout; AML transaction monitoring. A hit sets `review_hold` and opens a case (generic controls; obligations vary by jurisdiction and Compliance owns them).
- **Migration/rollback:** pin `split_plan` and routing-policy versions per payment; move merchant cohorts after shadow-computed splits match production; roll back by reverting the default version while in-flight payments keep theirs.
- **Decision rights:** Payments owns capture policy, routing, and retries; Risk owns holds and fraud thresholds; Finance owns reconciliation, settlement, reserves, and accounting sign-off; Legal/Compliance owns KYC/AML, sanctions, and consent; Product owns UX and disclosure.

## Security/testing/metrics

Tokenize cards; isolate PCI zone; encrypt secrets/PII; signed webhooks; maker-checker for manual adjustment; immutable audit. Test crash/timeouts at every boundary, duplicate operations/webhooks, partial payout/refund, dispute after payout, sanctions hit before payout, FX rounding, unbalanced journal rejection, provider outage, and statement mismatch. Monitor success/soft-decline/hard-decline/unknown, duplicate suppression, unbalanced journal count (must be zero), near-expiry authorizations, dispute rate and negative-balance age, reconciliation breaks, payout/refund age, and provider/currency exposure.

## Follow-ups

**Can it be one atomic transaction?** No; use local transactions, idempotent external commands, state machine, compensation, and reconciliation.  
**Exactly once?** Exactly-once financial effect through stable IDs and uniqueness, despite at-least-once delivery.  
**Why a ledger?** Payment status alone cannot represent balances, splits, reversals, or audit.

**Interviewer checkpoint:** After clarifying, pause: "Is this one customer charge with internal ledger splits, or must each party be charged or paid out separately—and who bears chargeback losses after payout?"

## Spoken close

> I separate the atomic local financial boundary from non-atomic external execution. Payment state, balanced ledger entries, and outbox commit together; provider, tax, settlement, and payout steps use durable idempotent sagas. Unknown outcomes remain processing until webhooks, status queries, or reconciliation resolve them.

