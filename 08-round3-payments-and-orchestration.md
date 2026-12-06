# Round 3 — Payments, Distributed Orchestration, Batches, and Coupons

This file covers:

- Payment gateway for 10 million daily active users.
- Multi-party payment orchestration.
- Order orchestration across payment, inventory, vendors, and communication.
- Payment approval/hold with final daily batches at 10,000 TPS.
- Coupon system, an additional low-confidence reported design prompt.

The foundational rule:

> External providers cannot participate in one ACID transaction with our services. We provide an atomic **business outcome** through durable state machines, idempotent commands, holds/reservations, compensations, and reconciliation. Temporary `UNKNOWN` states are real and must be represented.

## First-reading map and respective evidence

These are five separate families, not cumulative requirements for one system.

| Family / original source | What was asked / reported | Further worked answer |
| --- | --- | --- |
| [10M-DAU gateway](https://leetcode.com/discuss/post/8487700) | Round 3 payment transactions, external provider such as Stripe, reconciliation and 10M DAU; no exact TPS or payments/user | [Gateway](individual-solutions/round3/05-payment-gateway-10m-dau.md) |
| [Payment orchestration](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda) | Marketplace splits across services/processors/banks/tax, high throughput, atomic business outcome and partial failure; no numeric throughput or visible round | [Marketplace layer](individual-solutions/round3/04-payment-orchestration-layer.md) |
| [Order orchestration](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda) | Coordinate payment/inventory/vendor/communication reliably; no volume, SLA or mandated protocol | [Order coordinator](individual-solutions/round3/03-order-orchestration-service.md) |
| [Daily batches](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda) | Generic prompt: external approval, hold, daily final processing and 10k TPS; associated Agoda timeline instead describes 10M-DAU gateway | [Batch solution](individual-solutions/round3/06-daily-batch-payment-10k-tps.md) |
| [Coupon snippet](https://www.glassdoor.ca/Interview/Agoda-Staff-Software-Engineer-Interview-Questions-EI_IE461386.0,5_KO6,29.htm) | Terse “Design — Coupon system”; no visible constraints, low-to-medium confidence | Part E is a supplemental practice design, not a recovered source specification |

The [recorded audit](14-browser-source-audit.md#9-flight-aggregator-and-10m-dau-payment-gateway)
and [source index](sources.md#round-3) establish source boundaries. The December 3
batch catalog update gives **medium page-association confidence, limited confidence
for exact Agoda 10k-TPS constraints**; it is not a confirmed Round 3 assignment.
Coupon evidence is only the snippet in [secondary/public reports](sources.md#public-candidate-reports-and-indexed-summaries).
No external sources were re-audited for these edits.

All component choices, state machines, payment ordering, rule/budget policies and
numeric estimates beyond each source's explicit DAU/TPS are synthesis. Literal
global rollback is not implied by a prompt asking for an atomic business outcome.

| Small glossary | Everyday meaning |
| --- | --- |
| PSP / 3DS | Payment service provider / issuer authentication challenge |
| Authorization / capture / void / refund | Reserve spending capacity / collect / cancel authorization / return collected funds |
| Intent / attempt / money state | Intended purchase / one external operation / recognized financial facts |
| Ledger / settlement | Balanced record of obligations / external completion of money transfer |
| Idempotency / inbox / outbox | Reuse one operation identity / durable incoming event / pending event saved with state |
| Saga / pivot / compensation | Durable business steps / first hard-to-reverse step / explicit reversal operation |
| Unknown / reconciliation | External effect not established / compare trusted records and repair |
| Watermark / manifest | Closed input boundary / immutable recipe for a batch's contents |
| Coupon reservation / redemption | Temporary count/money allowance / confirmed consumption of that allowance |

Start with Part A's lost-reply story and diagram walkthrough. Then read the
specific B–E variant; shared vocabulary does not mean identical authority or timing.

---

# Part A — Payment gateway for 10M DAU

## Beginner story: the response can fail after the charge succeeds

Tessa pays through LotusShop. Processor A collects the payment but its reply is
lost. Tessa presses Pay again. The gateway must recover the first attempt, not
charge via Processor B and hope Finance finds the duplicate tomorrow.

**Actors:** shopper, merchant, payment API, risk/authentication, provider adapters,
PSPs/banks, webhook workers and reconciliation/Finance. **Scope:** tokenized
authorization/capture/void/refund, routing and repair.
**Excluded:** bank network internals, shop inventory, and automatically becoming
a merchant of record. 10M DAU includes browsing users; one attempt/user/day below
is an arithmetic assumption, not a source-stated conversion rate.

| Issue: meaning / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Timeout treated as definite failure | Retry/reroute can double charge | Persist UNKNOWN and resolve same attempt/reference; customer may wait |
| Two refunds each read the same remaining amount | Refund sum exceeds capture | Atomic pending-amount reservation and conditional update; serializes on payment |
| Duplicate/out-of-order webhook overwrites state | Captured money becomes falsely failed | Inbox identity plus monotonic facts/expected-state transitions; more event logic |
| Save payment then independently publish event | Crash loses merchant notification | State/recognized ledger/outbox transaction; asynchronous delivery still needs retry |
| Payment workflow status used as financial accounting | Cannot explain actual liabilities/settlement | Immutable balanced ledger plus reconciliation; accounting ownership and storage cost |
| Fail over to new PSP after ambiguous authorization | Two providers may authorize/charge | Only reroute after established no-effect; availability cannot override money correctness |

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

Model three separate things, not one enum:

```text
1. Money state: monotonic facts, forward-only
   INITIATED -> AUTHORIZED -> CAPTURED -> PARTIALLY_REFUNDED -> REFUNDED
   (an immediate sale skips AUTHORIZED; a full refund skips PARTIALLY_REFUNDED)
   Refunds are cumulative: Σrefunded ≤ Σcaptured (§6)
   Terminals before money moves: DECLINED, VOIDED, AUTH_EXPIRED
   FAILED is valid only before money moves. After CAPTURED, only refunds
   and chargebacks change money state.

2. Operation attempt: one payment_operation row per AUTHORIZE/CAPTURE/VOID/REFUND,
   each with its own provider idempotency key
   PENDING -> SUCCEEDED | FAILED | UNKNOWN
   UNKNOWN -> reconciliation -> SUCCEEDED | FAILED

3. Review/risk hold: orthogonal flag (review_hold + reason), not a state
```

Workflow-visible statuses derive from money state plus the latest attempt: `AUTH_PENDING`/`AUTH_UNKNOWN` from the authorize attempt; `CAPTURE_PENDING | CAPTURED | CAPTURE_FAILED | CAPTURE_UNKNOWN` from the capture attempt; `VOID_PENDING` and `REFUND_PENDING` likewise. A failed capture leaves money at `AUTHORIZED`; nothing turns a captured payment into `FAILED`. A review hold blocks the next operation until Risk clears it; a rejection resolves through a normal operation (void before capture, refund after). Terminals never reopen: a reauthorization is a new payment for the same order with a new key; void the old authorization if it is still live.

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

Errors use problem+json `type` and `code`; clients branch on `code`, never on the HTTP status alone:

- Idempotency, aligned with `draft-ietf-httpapi-idempotency-key-header-09` (IETF Internet-Draft, published November 21, 2026, expires May 25, 2027; a draft, not a standard): `400 IDEMPOTENCY_KEY_MISSING`; `422 IDEMPOTENCY_KEY_REUSED` (same key, different canonical request hash); `409 REQUEST_IN_PROGRESS` with `Retry-After`. A same-key, same-request retry after completion replays the stored response.
- `409 INVALID_STATE_TRANSITION` (for example, capture after void) is a separately coded domain error.
- `422 PAYMENT_DECLINED` / `422 UNSUPPORTED_METHOD` for a provider/business decline or unsupported method.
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

### Explain every HLD component and arrow

| Path | Meaning / authority |
| --- | --- |
| Merchant → edge → Payment API | Synchronous identity/rate/request checks; API binds idempotency and creates durable payment/attempt before external work |
| API → Risk/3DS | Approved fraud/authentication decisions; a required challenge may return Action Required and resume later |
| API → router → PSP A/B adapters → PSPs/banks | Select one eligible provider by versioned policy; adapters translate/authenticate calls and errors; PSP owns its external effect |
| API → state DB / ledger / outbox | State owns known progress; ledger owns recognized local obligations; outbox owns publishable facts, transactionally aligned as described above |
| Outbox ⇢ event bus → merchant webhook delivery | Asynchronous signed at-least-once notification with delivery log; merchant deduplicates event IDs |
| PSPs → provider webhook gateway → inbox → API | Validate signature, persist before acknowledgment, then asynchronously dedupe/resolve the known payment; callbacks are not trusted just because they claim success |
| Reconciliation → PSPs / state DB / ledger | Compare operational status, transactions and settlements; conditionally repair classified mismatches under audit |

**Happy path:** authenticate merchant, create one payment and durable authorize
attempt, evaluate risk, choose provider, call with a stable key, apply definite
success and return. Capture/refund are separate child attempts; capture creates
recognized balanced money entries. Outbox sends merchant updates later.
An authorization is not necessarily a final money-state outcome: the sequence
diagram's “Terminal status” means a definite **authorize-attempt** result.

**Failure/recovery:** after-send timeout becomes AUTH_UNKNOWN; inbox/webhook or
known-ID lookup/reconciliation resolves it. A crash after local commit replays
the existing API outcome; after-send-before-commit requires provider resolution,
not assuming no effect. Failed webhook delivery does not reverse capture.
One payment write owner and conditional versions serialize local changes; no
local transaction extends across the PSP call.

Stateless API replicas improve availability, but external unknown states remain.
The additional inbox/outbox/ledger/repair machinery buys auditable recovery rather
than magical network exactly-once behavior.

## 6. Data model

```text
payment(
  payment_id,
  merchant_id,
  merchant_order_id,
  amount_minor,
  currency,
  status,                 -- money state (§3)
  authorized_minor,
  captured_minor,
  capture_pending_minor,
  refunded_minor,
  refund_pending_minor,
  auth_expires_at,        -- from the authorization; PSP value preferred
  review_hold,            -- orthogonal risk flag
  review_reason,
  version,
  idempotency_key,
  request_hash,
  selected_provider,
  created_at,
  updated_at
)

payment_operation(
  attempt_id,
  payment_id,
  type,                   -- AUTHORIZE/CAPTURE/VOID/REFUND
  provider,
  provider_ref,
  idempotency_key,        -- provider key, derived from attempt_id
  status,                 -- PENDING/SUCCEEDED/FAILED/UNKNOWN
  amount_minor,
  response_code,          -- raw provider code + soft/hard decline class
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
  request_hash,           -- canonical hash, bound before any PSP call
  status,                 -- IN_PROGRESS (409) / COMPLETED (replay)
  resource_id,
  response_status,
  response_body
)
```

Use optimistic `version`/conditional transitions so duplicate workers cannot apply incompatible state changes.

Cumulative limits `Σcaptured ≤ authorized` and `Σrefunded ≤ Σcaptured` are conditional updates, never read-then-write. A refund attempt is created only if one update adds `:amount` to `refund_pending_minor` `WHERE refunded_minor + refund_pending_minor + :amount <= captured_minor`; `SUCCEEDED` moves it to `refunded_minor`, `FAILED` releases it, and `UNKNOWN` keeps it reserved until reconciliation. Partial captures reserve `capture_pending_minor` against `authorized_minor` the same way. Index `payment(status, auth_expires_at)` for the expiry scanner (Part B §4).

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

Currency and rounding:

- Store integer minor units using ISO 4217 exponents (JPY 0, USD 2, KWD 3); never floats.
- Each conversion records `fx_rate_id` and `as_of` and applies one explicit rounding mode (for example, half-even) at one defined step.
- Each currency leg balances on its own through an FX position account; conversion, rounding, and settlement-rate differences post to an FX-difference account rather than disappearing.

Separate:

- Payment workflow state: what operation is in progress.
- Financial ledger: what money movement has been recognized.
- Provider settlement/reconciliation: what external system reports.

## 8. Idempotency

### API

- Scope by merchant and operation; a missing key on a mutating call returns `400 IDEMPOTENCY_KEY_MISSING`.
- Persist key plus canonical request hash before/with resource creation, always before any PSP call.
- Same key/request returns the original resource/outcome by replaying the stored response.
- Same key/different request returns `422 IDEMPOTENCY_KEY_REUSED`; a retry while the original is still running returns `409 REQUEST_IN_PROGRESS` with `Retry-After` (§4).
- Retain long enough to cover realistic merchant retries.

### Provider

- Derive stable downstream key from local `attempt_id`.
- Reuse on every retry of the same attempt.
- If provider has no idempotency, query by merchant reference before retrying or constrain to one in-flight owner and reconcile.
- Search by merchant reference can lag: Stripe Search data is typically searchable within about 1 minute and can be delayed during outages (Stripe docs, docs.stripe.com/search, retrieved December 3, 2026). "Not found" does not mean "no charge": prefer provider idempotency keys, retrieve by known provider ID, and keep the attempt `UNKNOWN` until reconciliation resolves it.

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

Decline taxonomy (generic/supplemental; code mappings vary by network and PSP):

- Soft declines (for example, insufficient funds, issuer unavailable, authentication required): retry only these, with capped backoff, or step up to 3DS when authentication is required.
- Hard declines (for example, lost/stolen card, closed or invalid account, suspected fraud): never retry or reroute; ask for another payment method.
- Follow network reattempt rules, such as Mastercard Merchant Advice Codes; store the raw code with the normalized soft/hard class.
- A retry after a definite decline is a new attempt with a new idempotency key; only an `UNKNOWN` attempt is resolved with its original key.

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

3DS `REQUIRES_ACTION` lifecycle:

- If the issuer requires a challenge, return status `REQUIRES_ACTION` with `next_action` and `action_expires_at`; the authorize attempt stays `PENDING`, and inventory/coupon holds must cover the window.
- Completion (return URL or provider webhook) resumes the same attempt and key; never start a second authorization.
- On expiry or abandonment, a scanner on `action_expires_at` cancels the provider intent, marks the attempt and payment `FAILED` (no money moved), and releases holds; explicit customer cancellation takes the same path.
- If cancellation races a late successful authorization, void that authorization.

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
- RPO/RTO by data class: payment state, ledger, and idempotency records need RPO ≈ 0 via synchronous/quorum replication and RTO in minutes; caches and read projections are rebuildable (no RPO; RTO = rebuild/warm-up).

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

## Beginner story and scope

Sara pays USD 100. Under a fictional split, 80 is owed to the seller, 10 to tax
liabilities and 10 to the platform. Seller payout tomorrow is separate from the
customer charge today; the split is a teaching example, not a tax rule.
The [marketplace prompt](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda)
and [audit](14-browser-source-audit.md#17-payment-orchestration) state multi-party
coordination, not a mandated transaction protocol.

**Actors:** customer, marketplace, seller/payees, tax service, PSP, banks, risk,
settlement workers and Finance. **Scope:** pay-in, splits, liability/payout and
partial-failure repair. **Excluded:** bank internals and unreviewed tax/legal policy.
Unlike Part C, this family must account for who is owed money, not just which order
step completed.

| Issue / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Charge each payee separately and demand all-or-none network success | Partial customer charges | Prefer one pay-in and local balanced allocations when legally permitted; platform assumes more accounting responsibility |
| “Rollback” vendor confirmation after a penalized pivot | Hidden cancellation liability | Forward recovery then explicit audited compensation; requires deadlines/manual review |
| Retry payout with a new identity after a lost bank ACK | Seller paid twice | Stable payout/batch reference and unknown resolution; settlement may remain pending |
| Split before required tax is established or mix currencies without balancing | Wrong obligations | Pin tax/FX and balance each currency leg; approved facts can gate charging |

### HLD: local allocation and external execution

```text
Order/workflow -> inventory/vendor APIs + payment gateway
Payment result -> local payment state + balanced allocation ledger + outbox
Outbox -> payout workers -> PSP/bank -> acknowledgment/reconciliation
Tax service -> pinned order tax facts
```

Workflow owns sequence/progress, domains own reservations/payment/fulfillment.
The local financial transaction recognizes one charge and liabilities; it does
not move every bank balance at once. Outbox dispatches owed payouts asynchronously;
payout workers enforce payee/currency/period identity and compliance. Tax API
supplies versioned facts, not a database inside the charge transaction.
Reconciler matches ledger obligations to external accepted/settled outcomes.

**Happy path:** reserve, authorize, confirm vendor, capture, allocate balanced
seller/tax/platform liabilities, then execute eligible payouts.
**Failure/recovery:** before the pivot, release/void; after vendor confirmation,
resolve unknown capture, retry a permitted definite failure as a new attempt or
request a new payment method before cancellation. Unknown bank payout remains
pending by the same reference. One atomic local decision plus eventual external
convergence is the achievable promise; independent payouts may complete at
different times.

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
-> ORDER_CONFIRMED        (pivot: vendor confirmed)
-> CAPTURE_PENDING
-> CAPTURED
-> ALLOCATED
-> PAYOUT_PENDING
-> SETTLED
```

Compensation/repair:

```text
CAPTURE_UNKNOWN      (reconcile by known provider ID; retry with the same key)
CAPTURE_FAILED       (capture-failure path, §4)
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
3. Confirm order/vendor (pivot).
4. Capture payment per the capture policy, before `auth_expires_at` (lifecycle below).
5. Allocate ledger splits.
6. Release payouts asynchronously.

If vendor confirmation fails after authorization, void the authorization. If void is unknown, remain `VOID_PENDING` and reconcile. If capture fails after the pivot, follow the capture-failure path below rather than cancelling the vendor booking first.

**Pivot:** step 3 is the first step that cannot be cleanly compensated, because a confirmed vendor booking may carry a cancellation penalty. Steps 1–2 compensate (release, void). After the pivot, use forward recovery first (resolve an unknown capture with its original key, retry a soft decline as a new capture attempt with a new key, reauthorize, request a new payment method before a deadline) and only then explicit compensation: cancel the confirmed vendor booking (possibly with a penalty), release, notify, and send high-value cases to manual review.

### Capture lifecycle (canonical)

- **Capture policy:** capture on vendor confirmation or fulfillment, or use an immediate sale when the product confirms instantly. Payments owns it with Product; Finance signs off.
- **Authorization expiry:** store `auth_expires_at` per authorization. Prefer the PSP value (for example, Stripe `payment_method_details.card.capture_before`); otherwise use a conservative table owned by Payments Ops.
- **Example windows (Stripe docs, retrieved December 3, 2026):** card-not-present — Visa 7 days CIT / 5 days MIT (Stripe's exact MIT window is 4 days 18 hours); Mastercard, Amex, Discover 7 days. Card-present — Mastercard, Amex, Discover 2 days. Extended authorization only where eligible. Network maximums (for example, lodging pre-/estimated authorizations) can differ from PSP limits (secondary sources; confirm with the acquirer).
- **Expiry scanner:** on index `(status, auth_expires_at)`, select `AUTHORIZED` payments within a safety margin of `auth_expires_at` and capture or reauthorize them; alert on a near-expiry backlog.
- **Capture states:** `CAPTURE_PENDING → CAPTURED | CAPTURE_FAILED | CAPTURE_UNKNOWN`, derived from the capture attempt. Unknown is reconciled by the known provider ID, and any resend reuses that attempt's idempotency key. A retry after a definite failure or soft decline is a new capture attempt with a new key, because a reused key can replay the stored failure (Stripe API v1 saves and replays the first response for a key, including `500` errors; Stripe docs, retrieved December 3, 2026).
- **Invariants:** `Σcaptured ≤ authorized`, `Σrefunded ≤ Σcaptured` (Part A §6).
- **Capture-failure path:**
  1. Retry soft declines (Part A §9) or resolve unknown outcomes.
  2. Reauthorize if the authorization expired (a new payment and key; `AUTH_EXPIRED` never reopens).
  3. Ask the customer for a new payment method before a deadline; the order shows `ACTION_REQUIRED`.
  4. Otherwise, cancel the vendor booking (a penalty may apply), void any live authorization, release inventory, and notify the customer.
  5. Send high-value cases to manual review.
- **Settlement reconciliation:** match ledger ↔ PSP settlement report ↔ bank (Part A §12).
- **Hotel "pay later":** never hold an authorization for months. At booking, verify the account and store the credential with consent (CIT); charge through a stored-credential MIT before the free-cancellation deadline; define the failure policy (for example, the capture-failure path above, completed before the deadline).

### Decision rights

Typical split; confirm with the interviewer:

| Owner | Decides |
|---|---|
| Payments | Capture policy (with Product; Finance signs off), PSP routing, retries |
| Risk | Review holds, fraud and 3DS thresholds |
| Finance | Reconciliation, settlement, FX/rounding policy, accounting sign-off |
| Product | UX, disclosure, honor-or-reprice, coupon stacking policy |
| Legal/Compliance | Regulatory text, stored-credential consent |
| Partner/Supplier management | Vendor contracts and quotas, including cancellation penalties |
| Owning engineering team | SLOs, on-call |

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

## Beginner story and source boundary

Niran books RiverView. Inventory holds a room, Payment authorizes, the vendor
confirms, capture follows, and an email is sent. Each participant can succeed
while another fails. The respective
[order prompt](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda)
and [audit](14-browser-source-audit.md#16-order-orchestration) name those domains;
our saga order/pivot and budgets are synthesis.

**Actors:** customer, order coordinator, inventory/payment/vendor owners,
communication workers and repair operators. **Scope:** durable sequence, status,
timeouts and cancellation/recovery. **Excluded:** owning every domain database,
reimplementing card processing, or making email a confirmation prerequisite.

| Issue / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Coordinator remembers next step only in memory | Process loss strands a paid order | Durable workflow steps and dispatch outbox; extra state/replay |
| Orchestrator writes Inventory and Payment tables directly | Cross-domain invariants bypassed | Owned commands/events and local transactions; more explicit contracts |
| Duplicate completion starts capture twice | Duplicate payment | Event dedupe plus expected-step transition and stable attempt key |
| Email timeout marks confirmed order failed | False failure triggers retry/cancel | Async notification from confirmed fact; delivery status is separate |

### Every flow in the order HLD

```text
Customer -> Order API -> workflow store + dispatch outbox
Dispatch -> domain commands -> Inventory / Payment / Vendor services
Domain events -> durable inbox -> conditional workflow progress + next outbox
Confirmed-order outbox -> Communication
Timer/repair workers -> overdue steps + known domain status -> resume or compensate
```

Order API synchronously validates and returns resource/status. Workflow store
owns customer-visible progress, not underlying stock or money. Outbox/inbox
provide durable asynchronous handoffs; workers may make bounded synchronous
domain calls but the whole order is resumable. Commands ask an owner to act;
events report an established fact. Repair workers use domain APIs/references,
not a new attempt whenever an event is late.

**Happy path:** each domain completion advances the expected durable step and
records next work atomically. Confirmation emits notification independently.
**Failure/recovery:** missing acknowledgment reuses the same command identity;
unknown payment resolves before the next irreversible action. A duplicate event
cannot advance the workflow twice. Failed compensation remains tracked pending,
not called a successful rollback. Explicit orchestration adds a coordinator but
makes business sequence, deadlines and repair visible in one place.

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
VoidPayment
ReleaseInventory
RefundPayment
CancelVendorBooking
```

Events report facts:

```text
InventoryReserved
PaymentAuthorized
VendorConfirmed
PaymentCaptured
PaymentCaptureFailed
PaymentCaptureUnknown
ReservationExpired
```

`ConfirmVendor` is the saga pivot (Part B §4). `PaymentCaptureFailed` and `PaymentCaptureUnknown` trigger forward recovery (reconciliation or a same-key resend while the outcome is unknown, a new-key retry after a soft decline, reauthorization, or a new payment method while the order shows `ACTION_REQUIRED`) before any `CancelVendorBooking`.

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

## Beginner story and attribution

Mira's payment P101 is approved and held at lunchtime. Tonight a sealed batch
sends it for final processing. Approval, batch inclusion, submission acceptance
and settlement are different facts.

**Respective evidence:** [daily-batch prompt](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda),
[recorded audit and caveat](14-browser-source-audit.md#18-daily-batch-payment-system).
The generic page states 10k TPS/daily batches; the associated Agoda report states
10M DAU gateway instead. Sustaining 10k TPS all day below is capacity synthesis,
not proof of actual traffic or an all-or-nothing bank-file protocol.

**Actors:** payer/merchant, ingestion/approval adapter, provider, cutoff coordinator,
builders/senders, final processor/bank and Finance/reconciliation.
**Scope:** approval, eligible holds, deterministic cutoff/files, submission and
item-level repair. **Excluded:** bank internals and assuming every approved hold
survives until tomorrow without checking provider expiry.

| Issue / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Builder reads a moving day while approvals keep arriving | Omitted/duplicated boundary records | Closed per-partition commit-ordered watermarks; late events move to next eligible batch |
| Hourly authorization expires before daily submission | No held funds when processed | Exclude/renew or shorten cycle with provider support; prompt may be infeasible otherwise |
| Rebuild changes IDs/content after a crash | Cannot dedupe or audit submission | Immutable versioned manifest/checksums and deterministic chunks; corrections use new adjustment batches |
| Lost ACK means “send a new batch” | Duplicate final processing | Same batch/chunk reference plus status/reconciliation; unknown remains pending |
| One huge file/worker for 864M daily inputs | Cutoff cannot finish or recover | Parallel deterministic chunks; more manifests and per-item outcome tracking |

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
4. On approval, record held amount, `auth_expires_at`, `APPROVED_HELD`, and an outbox row in one local transaction.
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

### Read the batch diagram as two timelines

**Online:** Client → ingestion API creates idempotent intent in the partitioned
transaction store. Ingestion → approval adapters → external service performs
bounded approval/denial calls; adapters own protocol/retry identity.
External provider owns whether its hold exists; local store owns known
APPROVED_HELD/DECLINED/UNKNOWN state and expiry. A recognized local financial
effect, if recorded, must use the ledger/outbox transaction boundary from Part A.

**Daily/background:** Store ⇢ outbox/CDC log publishes committed changes.
Log → manifest builder consumes only closed committed watermarks and eligible
holds. Builder → immutable batch store seals identity/count/totals/checksum.
Batch store → parallel sender dispatches identified chunks to final processor/
bank. Processor → ACK/settlement files reports accepted/rejected/settled items.
Files → reconciliation → transaction store/ledger resolves each item and posts
recognized financial facts; ACK acceptance is not necessarily bank settlement.

**Happy path:** P101 is approved, recorded, included once under a sealed watermark,
submitted with a stable chunk reference, and matched to provider settlement.
**Failure/recovery:** unknown approvals wait outside final batches. Builder restart
uses the same manifest and output identity. Sender death after transfer queries/
resends only under provider dedupe rules. Partial rejection repairs rejected
items without resubmitting accepted ones. Log/batch storage supports replay, but
recovery speed must fit cutoff and authorization-expiry windows.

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

Define watermarks on a commit-ordered source (a CDC position, or per-partition Kafka offsets read with `isolation.level=read_committed`), never on an insert-time database sequence: a lower value can commit after the watermark is recorded and be silently skipped. Record the per-partition watermarks in the batch manifest.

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
- Treat timeout as unknown; query status before resubmitting if provider cannot deduplicate. A status/search miss is not proof of absence (search can lag; see Part A §8): keep the item unknown until reconciliation resolves it.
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

## Beginner story and explicit source limit

Lena uses SAVE20 while checkout is paying. The last campaign allowance must not
go to two customers; publishing revised discount rules must not reset its budget.
The only respective evidence is the
[Glassdoor snippet](https://www.glassdoor.ca/Interview/Agoda-Staff-Software-Engineer-Interview-Questions-EI_IE461386.0,5_KO6,29.htm)
recorded in [sources](sources.md#public-candidate-reports-and-indexed-summaries).
No campaign scale, budget, stacking, hold policy or exact round is disclosed.
Everything below beyond the coupon-system label is supplemental synthesis.

**Actors:** campaign author/approver, shopper/checkout, eligibility evaluator,
budget owner, order/payment workflow, expiry workers and Risk/operators.
**Scope:** governed campaign definitions, validation, reserve/redeem/release and
abuse control. **Excluded:** a full pricing or payment system.

| Issue / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Two checkouts read “one left,” then both redeem | Count/money overspend | Atomic account-usage and budget reservation in one transaction; hot campaign contention |
| New rule version has a fresh budget row | Campaign spend resets | Budget/usage keyed by campaign, version selects rules only |
| Validation cache authorizes final spend | Stale advisory answer overspends | Reservation reaches authoritative store; extra checkout latency |
| Expiry releases while payment might have succeeded | Discount capacity reused before redemption | Protected payment-pending reservation and reconciliation; allowance remains held longer |
| Stacked coupons reserve independently | Checkout gets partial discounts or inconsistent budget | All-or-none stacked reservation; colocate budgets or constrain distributed stacking rather than claiming cross-shard atomicity |

### Coupon HLD: definitions are not remaining budget

```text
Author -> campaign version registry -> cached eligibility/discount definitions
Checkout -> validation API -> trusted basket + versioned rules
Checkout -> reservation API -> account usage + campaign budget + reservation/outbox
Order confirmation -> redemption API -> conditional reservation transition
Expiry/cancel/repair -> release API -> guarded budget restoration
Outbox -> analytics / checkout status consumers
```

Registry owns immutable rule definitions, not spend capacity. Validation reads
trusted basket facts and computes an advisory discount. Reservation owns the
atomic count/money/account-limit boundary; its records must be colocated for the
claimed local transaction, including stacked campaigns. Redemption consumes the
existing allowance without decrementing campaign budget again. Release restores
only eligible still-owned reservations under policy. Outbox updates downstream
views asynchronously; caches/analytics do not own hard remaining capacity.

**Happy path:** validate Lena, reserve one allowance, protect it during payment,
then redeem once on confirmed order. **Failure/recovery:** replay same checkout
identity after a crash; unknown payment blocks blind release. Expiry/cancel uses
conditional state, so duplicate release cannot create budget. Reconciliation
checks available/reserved/redeemed against explicit adjustments. Sharded
allocations improve throughput but require bounded allocator/fenced ownership;
they cannot issue more capacity than the campaign owns.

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

1. Confirmed redemptions never exceed campaign count or money budget. Budget and per-account usage belong to `campaign_id`, never to a rule version; publishing a new version never creates budget or resets per-account limits.
2. One checkout/idempotency key cannot consume capacity twice.
3. Eligibility and calculation use one immutable campaign version; the version selects rules only.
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
  eligibility, discount_policy, stacking_policy,
  status                     -- rules only; no budget per version
)

campaign_budget(
  campaign_id,               -- never keyed by version
  budget_currency,
  count_budget, money_budget_minor,
  remaining_count,
  remaining_money_minor,
  row_version,
  PRIMARY KEY(campaign_id, budget_currency)
)

campaign_account_usage(
  campaign_id, account_id,
  reserved_count,
  redeemed_count,
  row_version,
  PRIMARY KEY(campaign_id, account_id)
)

coupon_reservation(
  reservation_id,
  campaign_id, campaign_version,   -- version = rules applied (audit)
  account_id, checkout_id,
  discount_minor,
  state,
  expires_at,
  idempotency_key,
  request_hash
)

redemption(
  reservation_id, order_id, campaign_version, redeemed_at, amount_minor
)
```

Indexes/constraints:

- Unique active code lookup.
- Unique `(campaign_id, checkout_id)` to prevent one checkout reserving twice, even across rule versions.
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
  AND budget_currency = :budget_currency
  AND remaining_count >= 1
  AND remaining_money_minor >= :discount;
```

The account-usage update and budget update must succeed in the same transaction; a prior read alone is race-prone. For multi-currency campaigns, use an independently capped budget per currency instead of mixing minor units.

Publishing version N+1 changes rules only; the budget row and per-account usage carry over. A genuinely new budget means a new campaign; a top-up is an explicit, audited budget adjustment.

One hot campaign budget row can bottleneck. Options:

- Admission/rate limits and database atomic update may be enough.
- Divide budget into hard-cap allocation shards issued by a central allocator.
- Each reservation consumes from one shard; sum allocations never exceeds campaign budget.
- Return unused allocation on campaign close/rebalance.

Never use an eventually consistent counter if overspend is forbidden.

### Stacking rules

- Each campaign version declares `EXCLUSIVE` or `STACKABLE` plus a stacking group; an exclusive coupon combines with nothing, and at most one coupon applies per group.
- Apply coupons in a fixed, documented order versioned with the rules (for example, item-level before basket-level, then priority, then campaign ID as a stable tie-break).
- Enforce caps: a per-coupon maximum, a total-discount cap per order, and a floor so the payable amount never drops below zero or a minimum charge; compute in minor units with one documented rounding rule.
- Reserve all stacked coupons in one transaction: all or none.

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
- Coupon concurrent final-budget race and expiry/payment race; a new rule version mid-campaign keeps budget and per-account usage.
- Authorization expiry before capture, reauthorization, capture soft decline/unknown, 3DS abandonment, and concurrent partial refunds at the cumulative limit.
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
- Authorizations near `auth_expires_at`; capture failed/unknown count and age.
- Batch cutoff/build/send/ack/reject.
- Coupon budget remaining/reserved/redeemed and invariant divergence.

## Alerts

Page on:

- Rapid rise in unknown outcomes.
- Near-expiry authorization backlog (capture or reauthorization at risk).
- Ledger imbalance.
- Reconciliation divergence past SLA.
- Provider-wide failure/circuit open with no route.
- Batch cutoff or acknowledgment deadline at risk.
- Coupon budget invariant violation.

Do not page solely on normal declines or traffic volume.

---

# Part G — Two-minute final summary

> I would model payment as monotonic money facts plus separate operation attempts, each with its own provider idempotency key, backed by idempotency records, a balanced ledger, and an outbox. Provider timeouts create an unknown state that webhooks, status queries, and reconciliation resolve; I would never fail over to a second provider after an ambiguous authorization because that can double charge. Every authorization stores `auth_expires_at`; an expiry scanner captures or reauthorizes in time, and capture failure after the vendor-confirmation pivot has an explicit recovery path. For multi-party payments, I prefer one customer charge and internal ledger splits, then idempotent payouts, rather than pretending external systems share a transaction. Order coordination uses an explicit saga with owned domain services and compensations. At 10,000 TPS daily batching, deterministic manifests, partition high watermarks, immutable chunks, checksums, and provider acknowledgments make generation and replay safe.

# Part H — Learning resources by family

Original sources establish prompts only. These recorded technical references
teach proposed implementation boundaries; they are **not newly audited evidence
of Agoda's architecture or exact constraints**.

| Family | Resources and what each teaches |
| --- | --- |
| Payment gateway | [Stripe idempotency](https://docs.stripe.com/api/idempotent_requests): replay and attempt identity. [Stripe holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): authorization/capture expiry. [Stripe Search](https://docs.stripe.com/search): why absence in delayed search is not no charge. [PCI DSS](https://www.pcisecuritystandards.org/document_library/): scope/controls; tokenization reduces exposure, not automatically all obligations. |
| Multi-party payment | [Saga pattern](https://microservices.io/patterns/data/saga.html): external partial failure and pivot recovery. [ISO 4217](https://www.iso.org/iso-4217-currency-codes.html): currency exponents for split accounting. [PostgreSQL isolation](https://www.postgresql.org/docs/current/transaction-iso.html): local refund/financial concurrency guards, as recorded in the individual solution. |
| Order orchestration | [Saga pattern](https://microservices.io/patterns/data/saga.html): compensate versus recover forward. [Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html): durable next-work publication, recorded in the individual solution. [Stripe holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): payment deadlines that the coordinator must respect. |
| Daily batches | [Kafka read-committed isolation](https://kafka.apache.org/documentation/#consumerconfigs_isolation.level): closed last-stable-offset boundaries. [PostgreSQL transaction information](https://www.postgresql.org/docs/current/functions-info.html): why insert sequence is not commit ordering. [Stripe holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): approval validity can constrain the batch window. |
| Coupon supplemental design | [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html): conditional local hard-budget transactions, already recorded in pricing prior art. [ISO 4217](https://www.iso.org/iso-4217-currency-codes.html): avoid mixing currency minor units. [Fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): reject stale allocation/expiry owners. These teach a practice solution, not missing snippet constraints. |

