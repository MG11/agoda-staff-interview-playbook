# Round 3 — Payments, Distributed Orchestration, Batches, and Coupons

This file covers:

- Payment gateway for 10 million daily active users.
- Multi-party payment orchestration.
- Order orchestration across payment, inventory, vendors, and communication.
- Payment approval/hold with final daily batches at 10,000 TPS.
- Coupon system, an additional low-confidence reported design prompt.

The foundational rule:

> External providers cannot participate in one ACID transaction with our services. We provide an atomic **business outcome** through durable state machines, idempotent commands, holds/reservations, compensations, and reconciliation. Temporary `UNKNOWN` states are real and must be represented.

---

# Part A — Payment gateway for 10M DAU

## 1. Clarify scope

Ask:

- Are we a gateway/orchestrator, merchant of record, or money-holding ledger?
- Authorization only, or authorization and capture?
- Immediate capture, delayed capture, partial capture, refunds, and chargebacks?
- Cards only or wallets/bank transfer?
- Multi-currency and regional routing?
- PCI scope and tokenization provider?
- Availability/latency target?
- Can one order have several payment attempts?

Assume:

- Gateway accepts tokenized payment methods.
- Routes to several payment service providers (PSPs).
- Supports authorize, capture, void, refund, status, and webhooks.
- Keeps an auditable immutable money ledger.
- Reconciles provider records and settlement.

## 2. Capacity

Assume one payment attempt per active user/day:

```text
10,000,000 / 86,400 ≈ 116 average TPS
20× peak ≈ 2,300 TPS
```

Even several attempts/user remain tractable for a partitioned relational system. The design difficulty is correctness under retries and provider uncertainty, not raw request rate.

Suppose 30 million payment events/day at 1 KB logical:

```text
~30 GB/day before indexes, ledger rows, replication, and audit
```

Partition/archive by time and payment/account/merchant according to queries and compliance.

## 3. State machine

```text
CREATED
  -> AUTH_PENDING
      -> AUTHORIZED
          -> CAPTURE_PENDING
              -> CAPTURED
          -> VOID_PENDING -> VOIDED
      -> DECLINED
      -> AUTH_UNKNOWN

CAPTURED -> REFUND_PENDING -> PARTIALLY_REFUNDED / REFUNDED

Any stage may enter REVIEW/FAILED where policy requires.
```

Do not collapse provider timeout into `FAILED`. A timeout means the result may be unknown.

## 4. API

### Create/authorize

```http
POST /v1/payments
Idempotency-Key: 9bf1...
```

```json
{
  "merchant_order_id": "ord_123",
  "amount": {"minor": 12500, "currency": "USD"},
  "payment_method_token": "pm_tok_abc",
  "capture": false,
  "customer_reference": "cus_456",
  "return_url": "https://merchant.example/payments/return"
}
```

Response:

```json
{
  "payment_id": "pay_789",
  "status": "AUTHORIZED",
  "authorized_amount": {"minor": 12500, "currency": "USD"},
  "provider": "psp_a",
  "next_action": null,
  "version": 4
}
```

Other APIs:

```http
GET  /v1/payments/{payment_id}
POST /v1/payments/{payment_id}/captures
POST /v1/payments/{payment_id}/voids
POST /v1/payments/{payment_id}/refunds
```

Each mutating child operation receives its own idempotency key. Amount/currency are server-validated against the order, not trusted from an arbitrary client.

Errors:

- `409` conflicting idempotency reuse or invalid state transition.
- `422` provider/business decline or unsupported method.
- `202` processing/unknown outcome where asynchronous resolution is needed.
- `429` merchant/client quota.
- `503` no eligible provider before an attempt; after an ambiguous attempt, return a payment resource in `*_UNKNOWN`, not a generic retryable failure.

## 5. Architecture

```mermaid
flowchart LR
    Merchant --> Edge[Gateway / Auth / Rate Limit]
    Edge --> Pay[Payment API / Orchestrator]
    Pay --> Risk[Risk / 3DS]
    Pay --> Router[Provider Router]
    Router --> A[PSP A Adapter]
    Router --> B[PSP B Adapter]
    A --> PSPs[External PSPs / Banks]
    B --> PSPs

    Pay --> DB[(Payment State DB)]
    Pay --> Ledger[(Double-entry Ledger)]
    Pay --> Outbox[(Outbox)]
    Outbox -. events .-> Bus[(Event Bus)]
    Bus --> MerchantHook[Merchant Webhook Delivery]

    PSPs --> Webhook[Provider Webhook Gateway]
    Webhook --> Inbox[(Webhook Inbox / Dedup)]
    Inbox --> Pay

    Recon[Reconciliation] --> PSPs
    Recon --> DB
    Recon --> Ledger
```

The state, ledger, and outbox boxes are logical responsibilities. When one payment transition recognizes a financial effect, its payment state, balanced ledger transaction, and outbox record should share one local transactional database/shard. If the ledger is an independently owned service, represent `LEDGER_PENDING`, send an idempotent ledger command, and reconcile it; do not claim an atomic cross-service write.

## 6. Data model

```text
payment(
  payment_id,
  merchant_id,
  merchant_order_id,
  amount_minor,
  currency,
  state,
  version,
  idempotency_key,
  request_hash,
  selected_provider,
  created_at,
  updated_at
)

payment_attempt(
  attempt_id,
  payment_id,
  operation,              -- AUTHORIZE/CAPTURE/VOID/REFUND
  provider,
  provider_reference,
  downstream_idempotency_key,
  state,
  request_amount_minor,
  response_code,
  started_at,
  resolved_at
)

provider_webhook_inbox(
  provider,
  provider_event_id,
  payload_hash,
  received_at,
  processed_at,
  PRIMARY KEY(provider, provider_event_id)
)

idempotency_record(
  merchant_id,
  operation,
  idempotency_key,
  request_hash,
  resource_id,
  response_status
)
```

Use optimistic `version`/conditional transitions so duplicate workers cannot apply incompatible state changes.

## 7. Double-entry ledger

If the system represents money owed/held/settled, use immutable balanced entries.

Example capture:

```text
Debit  PSP receivable          125.00
Credit merchant payable        120.00
Credit fee revenue               5.00
```

Invariant:

```text
sum(debits) == sum(credits) per transaction and currency
```

Never update past ledger rows. Post compensating/reversal entries.

Separate:

- Payment workflow state: what operation is in progress.
- Financial ledger: what money movement has been recognized.
- Provider settlement/reconciliation: what external system reports.

## 8. Idempotency

### API

- Scope by merchant and operation.
- Persist key plus canonical request hash before/with resource creation.
- Same key/request returns the original resource/outcome.
- Same key/different request returns `409`.
- Retain long enough to cover realistic merchant retries.

### Provider

- Derive stable downstream key from local `attempt_id`.
- Reuse on every retry.
- If provider has no idempotency, query by merchant reference before retrying or constrain to one in-flight owner and reconcile.

### Events/webhooks

- At-least-once transport.
- Deduplicate by provider event ID; detect conflicting payload reuse.
- State transition checks make out-of-order delivery safe.

“Exactly once” is achieved at the business-effect boundary through identity and conditional state, not by assuming the network delivers once.

## 9. Provider routing

Inputs:

- Payment method/currency/country.
- Merchant contract.
- Provider availability and latency.
- Authorization success rate.
- Cost.
- Regulatory/data-residency constraints.
- Risk/3DS capability.

Use policy-based routing with a version and explanation. Avoid switching providers after an ambiguous authorization: that can double charge. Fail over only when the previous provider definitely did not accept the operation or idempotent status is known.

## 10. Authorization flow

```mermaid
sequenceDiagram
    participant M as Merchant
    participant G as Payment Gateway
    participant D as Payment DB
    participant P as PSP
    participant W as Webhook Inbox
    participant R as Reconciler

    M->>G: POST /payments + Idempotency-Key
    G->>D: Get/create payment and attempt
    G->>P: Authorize with stable provider key
    alt Definite response
        P-->>G: Authorized or declined
        G->>D: Conditional state + ledger + outbox
        G-->>M: Terminal status
    else Timeout after send
        G->>D: AUTH_UNKNOWN
        G-->>M: 202 Processing
        P-->>W: Signed provider webhook
        W->>D: Deduplicated conditional resolution
        R->>P: Status/reconciliation query if needed
        R->>D: Resolve remaining unknown
    end
```

1. Authenticate merchant and validate request/order.
2. Get/create idempotency record and payment.
3. Run risk/3DS policy.
4. Choose provider; create durable attempt with stable downstream key.
5. Call provider with strict timeout.
6. On definite success/decline, conditionally transition and post any ledger effect.
7. Publish event through outbox.
8. On timeout/connection loss after send, transition to `AUTH_UNKNOWN`.
9. Poll/query provider, consume webhook, and reconcile until terminal.

Never hold a database transaction open across the PSP call.

## 11. Provider webhooks

- Verify signature, timestamp, source policy, and replay window.
- Store raw event in inbox before acknowledging.
- Deduplicate.
- Resolve payment by trusted provider reference.
- Apply conditional transition.
- Acknowledge quickly; process asynchronously.
- Handle webhook-before-API-response and out-of-order events.

Merchant webhooks from our system also require:

- Signed event ID and timestamp.
- Retry with exponential backoff.
- Delivery log and DLQ/manual replay.
- At-least-once contract and merchant deduplication guidance.

## 12. Reconciliation

Three layers:

1. **Operational:** poll unresolved/unknown attempts within minutes.
2. **Transaction:** compare provider transaction export/API to local attempts and ledger daily/intraday.
3. **Settlement:** compare bank/PSP settlement amounts, fees, currency, and chargebacks.

Every mismatch has:

- Stable identity.
- Classification.
- Age/SLA.
- Automated repair where safe.
- Human case workflow where not.
- Immutable audit.

Reconciliation is part of correctness, not a reporting afterthought.

## 13. Availability and multi-region

- Stateless API is multi-AZ.
- Payment/ledger database uses synchronous multi-AZ durability.
- A payment has one write home/partition to serialize state transitions.
- Global traffic can route to regional homes based on merchant/regulation.
- Active-active writes to one payment require consensus or deterministic ownership.
- Provider adapters have bulkheads and circuit breakers.
- If every provider is unavailable before an attempt, fail explicitly.
- If an attempt may have reached a provider, preserve unknown state through regional failover.

## 14. Security

- Keep raw card data out of the platform through hosted fields/tokenization.
- PCI segmentation, least privilege, KMS/HSM, key rotation.
- Encrypt sensitive payment/customer data and redact logs.
- Strong merchant auth, signed webhooks, replay prevention.
- Fraud/risk controls and velocity limits.
- Immutable admin/audit actions.
- Data retention/deletion aligned with regulation while preserving required financial records.

---

# Part B — Multi-party payment orchestration

Prompt: coordinate splits among internal services, vendors, banks, processors, and tax services at high throughput; discuss an “atomic” outcome.

## 1. Correct framing

Ask what atomic outcome means:

- Customer charged only if order can be fulfilled?
- Vendors/tax accounts eventually receive exact amounts?
- All payouts happen together?

Literal ACID across PSPs, banks, tax authorities, and vendor systems is normally impossible.

State:

> I will make the customer-visible/order decision atomic in our durable workflow and ledger. External effects converge through idempotent steps and reconciliation. If a downstream system is uncertain, the workflow remains pending rather than pretending rollback occurred.

## 2. Prefer one customer charge plus internal ledger splits

Where the business/legal model permits:

1. Authorize/capture one customer payment.
2. Post balanced internal ledger entries allocating:
   - Merchant/vendor payable.
   - Tax payable.
   - Platform fee.
   - Processor receivable/fee.
3. Execute vendor/tax payouts asynchronously in batches.
4. Reconcile payout providers/banks.

This is far easier to make correct than several customer charges that must all succeed.

## 3. Workflow model

```text
orchestration(
  workflow_id,
  order_id,
  state,
  policy_version,
  version
)

workflow_step(
  workflow_id,
  step_name,
  state,
  attempt,
  idempotency_key,
  external_reference,
  next_retry_at,
  last_error
)
```

Workflow states:

```text
CREATED
-> INVENTORY_RESERVED
-> CUSTOMER_AUTHORIZED
-> ORDER_CONFIRMED
-> CUSTOMER_CAPTURED
-> ALLOCATED
-> PAYOUT_PENDING
-> SETTLED
```

Compensation/repair:

```text
CANCEL_PENDING
VOID_PENDING
REFUND_PENDING
PAYOUT_REVERSED
MANUAL_REVIEW
```

## 4. Durable saga

- Persist workflow and next action before dispatch.
- Workers acquire a short lease/conditional version, not permanent ownership.
- Every step has a stable idempotency key.
- Step completion and next-step/outbox publication are atomic locally.
- Retries use backoff/jitter and stop at a declared manual-review boundary.
- Compensations are business operations, not database rollback.

Example:

1. Reserve inventory.
2. Authorize customer payment.
3. Confirm order/vendor.
4. Capture payment.
5. Allocate ledger splits.
6. Release payouts asynchronously.

If vendor confirmation fails after authorization, void the authorization. If void is unknown, remain `VOID_PENDING` and reconcile.

## 5. Tax service

Tax quote should be versioned and pinned to the order. If tax calculation is legally required and unavailable, fail before charging or use an explicitly approved fallback; do not silently guess.

## 6. Payouts

- Payout idempotency by `(payee, settlement_period, currency, ledger_batch_version)`.
- Net debits/credits where legally allowed.
- Hold reserves for refunds/chargebacks.
- Sanctions/KYC checks.
- Immutable payout ledger.
- Bank-file/API acknowledgments and reconciliation.

---

# Part C — Order orchestration service

## 1. Boundaries

The orchestrator coordinates; domain services still own their state:

- Inventory owns reservations.
- Payment owns authorization/capture/refund.
- Vendor/fulfillment owns external confirmation.
- Communication owns delivery, not order truth.
- Order service owns customer-visible aggregate state and workflow.

Avoid a “god service” that reaches into every database.

## 2. API and state

```http
POST /v1/orders
Idempotency-Key: ...

GET /v1/orders/{order_id}
POST /v1/orders/{order_id}/cancellations
```

Order state is an explicit projection from durable workflow steps. Include `PROCESSING`/`ACTION_REQUIRED`, not only success/failure.

## 3. Command/event design

Commands request one owned action:

```text
ReserveInventory
AuthorizePayment
ConfirmVendor
CapturePayment
ReleaseInventory
RefundPayment
```

Events report facts:

```text
InventoryReserved
PaymentAuthorized
VendorConfirmed
PaymentCaptured
ReservationExpired
```

Use correlation/workflow IDs. Consumers deduplicate event IDs and validate current expected state.

## 4. Orchestration versus choreography

Use explicit orchestration for a multi-step booking/payment workflow because:

- Sequence and compensation are business critical.
- Current progress must be queryable.
- Timeouts and manual repair need one durable view.

Use choreography for noncritical side effects such as analytics and notifications.

## 5. Notifications

Never block order confirmation on email/push. Emit an order event through outbox. Notification service:

- Applies user preferences.
- Deduplicates by business event/channel/template version.
- Retries and DLQs provider failure.
- Reports delivery status without changing order truth.

---

# Part D — Daily payment batches at 10,000 TPS

Prompt constraints:

- Ask an external payment service for approval/denial.
- Hold approved amounts.
- Submit final transactions in daily batches.
- Stated input scale: 10,000 transactions/second.

This is the prompt's scale, not a claim about Agoda traffic.

## 1. Capacity

```text
10,000 TPS × 86,400 = 864 million transactions/day
```

At 500 bytes of compact logical transaction data:

```text
~432 GB/day raw
```

With indexes, ledger, replication, and audit, plan for multiple TB/day. This requires partitioned ingestion, tiered storage, and parallel batch generation.

## 2. Real-time path

1. Receive request with idempotency key.
2. Persist transaction intent.
3. Call external approval service with stable reference.
4. On approval, record held amount, `authorization_expires_at`, `APPROVED_HELD`, and an outbox row in one local transaction.
5. On denial, record `DECLINED` and its outbox row in one local transaction.
6. On timeout, record `APPROVAL_UNKNOWN` and resolve before batching.
7. Publish from the transactional outbox/CDC stream. If the process dies after the provider response but before the local update, status lookup/reconciliation resolves the stable external reference.

Only terminal, unexpired approved transactions enter a final batch. Unknown or expired authorizations are not guessed.

## 3. Architecture

```mermaid
flowchart LR
    Client --> Ingest[Stateless Ingestion API]
    Ingest --> Txn[(Partitioned Transaction Store + Outbox)]
    Ingest --> Approve[Approval Adapter Pools]
    Approve --> External[External Approval Service]
    Txn -. outbox publisher / CDC .-> Log[(Durable Transaction Event Log)]

    Log --> BatchPlan[Batch Manifest Builder]
    BatchPlan --> BatchStore[(Immutable Batch Store)]
    BatchStore --> Sender[Parallel Batch Sender]
    Sender --> Processor[Final Processor / Bank]
    Processor --> Ack[ACK / Settlement Files]
    Ack --> Recon[Reconciliation]
    Recon --> Txn
    Recon --> Ledger[(Ledger)]
```

## 4. Partitioning

Partition transactions by a stable high-cardinality key while preserving required grouping:

```text
hash(merchant/account) + processing_date
```

Batch dimensions may include:

- Provider.
- Merchant.
- Currency.
- Region/legal entity.
- Processing date.

Do not build one 864-million-row file. Produce many deterministic chunks with a manifest.

## 5. Cutoff semantics

Define:

- Business timezone and cutoff instant.
- Which event timestamp qualifies: approval resolution time, not client clock.
- Grace period for late provider responses.
- Unknown/late approvals go to the next eligible batch.
- Required authorization validity through expected batch processing/settlement time.
- Renewal policy when supported; otherwise exclude and void expired/soon-to-expire holds before sealing.
- Batch version and reopen/correction policy.

At cutoff, record a high watermark per input partition. The batch includes approved events up to that watermark. New events are not allowed to drift into an already sealed batch.

If the external approval hold cannot remain valid until daily processing, the prompt's workflow is infeasible as stated: use a shorter batch/capture window or a provider-supported renewal/reauthorization step. Never submit an expired authorization as though funds are still held.

## 6. Deterministic batch generation

Each line has a stable transaction ID. Each chunk has:

- Batch/chunk ID.
- Sequence.
- Record count.
- Total amount by currency.
- Content checksum.
- Input high watermarks.
- Schema version.

Generation is restartable:

- Same manifest/version produces identical output.
- Output is immutable once sealed.
- A correction is a new adjustment batch, not editing history.

## 7. Submission and acknowledgment

- Idempotency/reference per batch/chunk.
- Parallel transmission within provider constraints.
- Persist sent/acknowledged state.
- Retry missing acknowledgments with same ID.
- Treat timeout as unknown; query status before resubmitting if provider cannot deduplicate.
- Reconcile provider accepted/rejected lines, totals, and settlement.

## 8. Failure scenarios

- Approval service outage: backpressure/fail explicitly; pending intents do not enter batch.
- Batch builder crashes: resume from manifest/high watermarks.
- Duplicate event: unique transaction identity prevents duplicate line.
- Sender crashes after transfer: provider batch ID/status query prevents duplicate processing.
- Partial batch rejection: accepted lines settle; rejected lines enter repair/adjustment workflow.
- Wrong batch logic discovered: stop unsent chunks, version fix, create correction batches; preserve audit.

## 9. Metrics

- Approval rate/latency/unknown age.
- Held amount and hold expiry.
- Input event lag.
- Batch build throughput, cutoff delay, count/amount checksum.
- Sent/ack/rejected/unmatched.
- Settlement and ledger mismatch by age.
- Storage/partition skew and replay time.

---

# Part E — Coupon system

Evidence for this prompt is a terse public Staff interview snippet with no constraints. This answer assumes a high-scale e-commerce/travel coupon platform.

## 1. Requirements

- Create/version/schedule campaigns.
- Eligibility by market, product, channel, account segment, and basket.
- Percentage/fixed discount with caps/floors.
- Global quantity and monetary budget.
- Per-account/device/payment-instrument limits.
- Validate/reserve at checkout.
- Redeem only when order confirms.
- Release reservation on expiry/cancel according to policy.
- Audit, abuse prevention, and analytics.

## 2. Invariants

1. Confirmed redemptions never exceed campaign count or money budget.
2. One checkout/idempotency key cannot consume capacity twice.
3. Eligibility and calculation use one immutable campaign version.
4. Cancellation/refund capacity policy is explicit.
5. Displayed discount may be advisory; checkout reservation is authoritative.

## 3. API

```http
POST /v1/coupon-validations
{
  "code": "SAVE20",
  "account_id": "acct_1",
  "basket_token": "signed-basket",
  "currency": "USD"
}

POST /v1/coupon-reservations
Idempotency-Key: checkout_123
{
  "code": "SAVE20",
  "basket_token": "signed-basket"
}

POST /v1/coupon-reservations/{id}/redemptions
POST /v1/coupon-reservations/{id}/releases
```

The service recalculates from trusted basket/order data. Do not accept a client-provided discount amount.

## 4. Data model

```text
campaign_version(
  campaign_id, version, code_hash,
  effective_from, effective_to,
  eligibility, discount_policy,
  count_budget, money_budget_minor, budget_currency,
  status
)

campaign_budget(
  campaign_id, version,
  remaining_count,
  remaining_money_minor,
  budget_currency,
  row_version
)

campaign_account_usage(
  campaign_id, version, account_id,
  reserved_count,
  redeemed_count,
  row_version,
  PRIMARY KEY(campaign_id, version, account_id)
)

coupon_reservation(
  reservation_id,
  campaign_id, campaign_version,
  account_id, checkout_id,
  discount_minor,
  state,
  expires_at,
  idempotency_key,
  request_hash
)

redemption(
  reservation_id, order_id, redeemed_at, amount_minor
)
```

Indexes/constraints:

- Unique active code lookup.
- Unique `(campaign_id, campaign_version, checkout_id)` to prevent one checkout reserving twice.
- Unique idempotency key.
- Expiry scanner index.

## 5. Atomic reservation

In one local transaction:

1. Load immutable campaign version and validate time/eligibility.
2. Calculate the discount deterministically in the campaign's single budget currency, using a pinned FX version if the basket currency differs.
3. Conditionally increment the account's `reserved_count` only when `reserved_count + redeemed_count` remains below the campaign's per-account limit.
4. Conditionally decrement remaining count and money budget.
5. Insert reservation and outbox event.

Conditional budget update:

```sql
UPDATE campaign_budget
SET remaining_count = remaining_count - 1,
    remaining_money_minor = remaining_money_minor - :discount,
    row_version = row_version + 1
WHERE campaign_id = :campaign
  AND version = :version
  AND budget_currency = :budget_currency
  AND remaining_count >= 1
  AND remaining_money_minor >= :discount;
```

The account-usage update and budget update must succeed in the same transaction; a prior read alone is race-prone. For multi-currency campaigns, use an independently capped budget per currency instead of mixing minor units.

One hot campaign budget row can bottleneck. Options:

- Admission/rate limits and database atomic update may be enough.
- Divide budget into hard-cap allocation shards issued by a central allocator.
- Each reservation consumes from one shard; sum allocations never exceeds campaign budget.
- Return unused allocation on campaign close/rebalance.

Never use an eventually consistent counter if overspend is forbidden.

## 6. Reservation/redemption

- Reservation has a short checkout TTL.
- Redemption changes account usage from reserved to redeemed without a second campaign-budget decrement.
- Expiry/release restores campaign budget and decrements account `reserved_count` only if policy permits and the reservation is not redeemed.
- Cancellation/refund may or may not restore capacity; make campaign policy immutable and explicit.
- Duplicate commands are idempotent.

## 7. Abuse prevention

- Per-account/device/payment/card/address velocity.
- Code guessing limits; store code hashes where appropriate.
- Prevent self-referral and account farms through risk service.
- Signed basket/order facts.
- Audit admin changes and manual grants.
- Avoid high-cardinality sensitive identifiers in general metrics.

## 8. Cache

Cache immutable campaign definitions by version. Do not rely on cache for remaining hard budget. Validation can be cached/advisory; reservation always reaches the authoritative budget transaction.

## 9. Failure/reconciliation

- Checkout succeeds but redemption event is delayed: order workflow retries same reservation ID.
- Reservation expires while payment unknown: mark protected/payment-pending or reconcile before release.
- Duplicate redemption: unique reservation/order key.
- Budget shard worker fails: allocation remains bounded; lease/recovery transfers only with fencing.
- Compare campaign budget equation:

```text
initial budget
= available + reserved + redeemed + explicitly adjusted
```

Alert on any divergence.

---

# Part F — Testing and observability across payment/orchestration

## Tests

- State-transition table and invalid transition tests.
- Idempotency same request and conflicting reuse.
- Provider success/decline/timeout before send/timeout after send.
- Webhook before API response, duplicate, out-of-order, and forged signature.
- Crash after local commit and before event acknowledgment.
- Ledger balance property tests.
- Reconciliation with missing, duplicate, amount/currency mismatch.
- Batch deterministic replay/checksum.
- Coupon concurrent final-budget race and expiry/payment race.
- Load with hot merchant/campaign, not uniform keys.
- Region/database/provider failover.

## Metrics

- Payment/order/workflow counts by state and oldest age.
- Provider latency, success, decline, timeout, unknown and circuit.
- Idempotency hit/conflict.
- Webhook lag/duplicate/signature failure.
- Ledger imbalance count: must be zero.
- Reconciliation unmatched amount/count and age.
- Compensation/refund/void backlog.
- Batch cutoff/build/send/ack/reject.
- Coupon budget remaining/reserved/redeemed and invariant divergence.

## Alerts

Page on:

- Rapid rise in unknown outcomes.
- Ledger imbalance.
- Reconciliation divergence past SLA.
- Provider-wide failure/circuit open with no route.
- Batch cutoff or acknowledgment deadline at risk.
- Coupon budget invariant violation.

Do not page solely on normal declines or traffic volume.

---

# Part G — Two-minute final summary

> I would model payment as a durable state machine backed by idempotency records, immutable attempts, a balanced ledger, and an outbox. Provider timeouts create an unknown state that webhooks, status queries, and reconciliation resolve; I would never fail over to a second provider after an ambiguous authorization because that can double charge. For multi-party payments, I prefer one customer charge and internal ledger splits, then idempotent payouts, rather than pretending external systems share a transaction. Order coordination uses an explicit saga with owned domain services and compensations. At 10,000 TPS daily batching, deterministic manifests, partition high watermarks, immutable chunks, checksums, and provider acknowledgments make generation and replay safe.

