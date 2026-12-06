# Payment Gateway for 10 Million DAU

> **Source:** [LeetCode — Agoda Staff Software Engineer, Bangkok, May 2026](https://leetcode.com/discuss/post/8487700) — browser-verified Round 3 report specifying a payment gateway for 10 million DAU, external-provider integration, and reconciliation.

## What was asked

Design a payment gateway for 10 million daily active users, including payment transactions, an external provider such as Stripe, and reconciliation. Explain safe processing and recovery when local and provider records disagree.

**Source boundary:** [Audit of this report's Round 3 prompt](../../14-browser-source-audit.md#9-flight-aggregator-and-10m-dau-payment-gateway); [original-source index](../../sources.md#round-3). 10M DAU is reported, but payments per user, peak TPS, and transaction protocol are not. This is not the separate 10k-TPS daily-batch prompt.

## Beginner guide: payment success can arrive after the browser gives up

Imagine Tessa pays 12,000 THB minor units at LotusShop. Our gateway sends a capture
to Processor A; the processor collects it but the response is lost. Tessa presses
“pay” again. We need to recover the first operation, not charge her via Processor B.
The amount and shop are fictional teaching examples.

**Actors:** shopper, merchant app, gateway, token vault, risk/authentication,
payment processors (PSPs), webhook workers, and Finance/reconciliation.
**Simple goal:** process one intended payment safely and show recoverable status
even when the gateway and provider learn the result at different times.

**Scope:** tokenized methods, intents, attempts, authorization/capture/refund, routing,
callbacks, and financial reconciliation. Bank network internals, shop inventory,
and a complete merchant-of-record business are not implicitly included.

**Starting point versus assumptions:** the report supplies 10M DAU, a provider such
as Stripe, and reconciliation; it does not disclose an original topology or TPS.
Three attempts per DAU, multiple providers, routing policy, and four-nines API
availability below are practice assumptions. DAU includes people who only browse.

Read the issues and HLD walkthrough, then entities/API and the critical flow.
Capacity and three-way reconciliation make more sense after the identity rules.
The 15-step solution keeps the full detail; this guide translates its motivations.

### Small glossary

| Term | Meaning for Tessa's payment |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| DAU / TPS | Daily active users / payment operations per second |
| Intent / attempt / operation | One intended purchase / one method-provider try / one authorize, capture, void, or refund |
| PSP / affinity | Payment provider / keeping an in-flight attempt on its original provider |
| PAN / token / PCI zone | Card number / substitute reference / restricted card-data environment |
| 3DS / APM / next_action | Card authentication / alternative payment method / required customer step |
| Authorization / capture | Reserving card capacity / collecting it |
| Webhook / idempotency | Provider callback / safe replay of one intended operation |
| Ledger / reconciliation break | Internal financial record / unexplained disagreement with external records |
| Outbox / bulkhead | Durable event work / isolated dependency capacity |
| p99 / RPO / RTO | Tail-latency percentile / tolerated lost state / recovery time |

### Issues explained: availability must not mean “try another charge”

These are design hazards to test, not confirmed defects of a supplied gateway.

#### Sizing from DAU as if every user pays equally

**Meaning:** active users measure participation, not transaction volume.
**Example:** 10M users at 0.1 attempts/day produce 1M attempts; at three they produce 30M.
**Impact:** both infrastructure budget and provider quotas can be wrong by 30×,
and retries/webhooks add traffic not counted in the shopper request rate.
**Fix:** confirm paying fraction, attempts, burst shape, methods, and downstream
amplification; retain the documented sensitivity rather than claiming exact TPS.
**Tradeoff:** planning has a range until measurements arrive. Headroom protects launch
but does not justify inventing a source-reported throughput target.

#### Rerouting an ambiguous in-flight payment

**Meaning:** a circuit breaker knows provider health, not whether a particular charge happened.
**Example:** Processor A times out after capture; routing Tessa to B creates a second capture.
**Impact:** improved response availability becomes a duplicate-money incident.
**Fix:** keep saved operation identity/provider affinity, return processing, query by
known reference, and route only new eligible attempts after the old result is resolved.
**Tradeoff:** one customer's payment can wait during A's outage even when B is healthy.
That is safer than treating unknown as declined.

#### Letting ordinary services see raw card data

**Meaning:** handling a card number expands the systems that must protect it.
**Example:** LotusShop posts PAN to the ordinary API and request logs store the payload.
**Impact:** breach exposure and PCI scope extend to logging, analytics, and API workers.
**Fix:** hosted fields send card data directly to the vault/PCI boundary; normal
services receive tokens and avoid sensitive payload logging.
**Tradeoff:** tokenization reduces exposure, not all compliance obligations; hosted
integration, vault availability, and controlled credential migration still matter.

#### Confusing API status with bank settlement truth

**Meaning:** a local captured status, a provider settlement line, and a net bank credit
describe different stages/granularities of the money lifecycle.
**Example:** A captured 12,000-unit payment settles in a fee-adjusted batch, but the bank
credit is delayed. Comparing one payment to the full bank credit flags a false mismatch.
**Impact:** genuine missing captures are overlooked or incorrect adjustments erase funds.
**Fix:** reconcile ledger-to-provider operations, then provider payout batches-to-bank
net credits, with currency/fees/value dates and owned aging cases.
**Tradeoff:** reconciliation is a continuing operational process, not a nightly query
that labels every mismatch failed and retries payment.

## 1. Clarifying questions

- Gateway/processor role, countries, currencies, and payment methods?
- Authorization/capture/refund/recurring/3DS scope?
- Merchant count and routing/compliance requirements?
- Availability and latency targets?
- Does the system hold funds or only orchestrate?

## 2. Functional requirements

- Tokenize payment method.
- Create/confirm intent.
- Risk/authentication and provider routing.
- Authorize, capture, void, refund.
- Receive webhooks and expose status.
- Ledger, settlement reports, disputes, and reconciliation.

## 3. Nonfunctional requirements

- No duplicate financial effect.
- 99.99% API availability target.
- Low latency excluding customer authentication/provider tail.
- PCI/data-residency controls.
- Auditable, recoverable, multi-provider operation.

## 4. Capacity

Assume 10M DAU, three payment attempts/day per DAU (**confirm with the interviewer**: most DAU browse without paying; at 0.1 attempts/DAU it is 1M/day, 30× lower), and 10× peak:

```text
30M attempts/day ≈ 347 TPS average
peak ≈ 3,500 TPS
webhooks/status/retries can add 2–3× internal traffic
```

At 4 KB durable data/attempt, base payment records are about 120 GB/day before indexes/replicas/logs.

## 5. Entities/state

```text
merchant, customer, payment_method_token, payment_intent,
payment_attempt, payment_operation, refund,
ledger journal/entry, provider_event, routing_decision
```

Keep intent/business identity separate from retriable provider attempts: a `payment_attempt` is one payment-method/provider try; each authorize/capture/void/refund call within it is a `payment_operation` with its own provider idempotency key.

```text
money facts: INITIATED -> AUTHORIZED -> CAPTURED -> PARTIALLY_REFUNDED -> REFUNDED
pre-money terminals: DECLINED | VOIDED | AUTH_EXPIRED; FAILED only before money moves
operation: payment_operation(type AUTHORIZE|CAPTURE|VOID|REFUND, amount,
           idempotency_key, provider_ref, status PENDING|SUCCEEDED|FAILED|UNKNOWN)
hold: review_hold + reason (orthogonal flag, not a state)
```

After capture, only refunds and chargebacks change the money state. `UNKNOWN` operations go to status query by provider reference, webhook, or reconciliation; `CAPTURE_*` states derive from the latest capture operation (section 13). A 3DS or APM `next_action` is a `PENDING` operation with an expiry; abandonment fails it, and no money moved.

## 6. API

```http
POST /v1/payment-method-tokens
POST /v1/payment-intents        # Idempotency-Key
POST /v1/payment-intents/{id}/confirm
POST /v1/payment-intents/{id}/capture
POST /v1/refunds                # Idempotency-Key
GET  /v1/payment-intents/{id}
```

Return `next_action` for 3DS or an APM redirect/QR, and `PROCESSING` for an uncertain outcome. Errors are problem+json; clients branch on `code`, never on the HTTP status alone:

```text
400 IDEMPOTENCY_KEY_MISSING   mutating call without a key
422 IDEMPOTENCY_KEY_REUSED    same key, different canonical request hash
409 REQUEST_IN_PROGRESS       first request still running (+ Retry-After)
same key + same hash after completion -> replay the stored original response
domain: 422 PAYMENT_DECLINED | UNSUPPORTED_METHOD; 409 INVALID_STATE_TRANSITION
```

The idempotency codes align with `draft-ietf-httpapi-idempotency-key-header-09` (IETF Internet-Draft, published November 21, 2026, expires May 25, 2027; a draft, not a standard).

## 7. Database/indexes

- Relational payment store + strongly consistent ledger.
- Unique `(merchant_id, idempotency_key)` bound to the canonical request hash, persisted before any PSP call.
- Unique provider/reference and provider/event ID.
- Index payment by merchant/created time and `(state, retry_at)`.
- Expiry scanner index `(status, auth_expires_at)`.
- Append-only journal/entries with balanced transaction constraint.
- Object storage for encrypted raw settlement files.

## 8. Architecture

```mermaid
flowchart LR
    App --> Edge[API Gateway / Auth / Rate Limit]
    Edge --> Pay[Payment API]
    Pay --> Vault[Token Vault / PCI Zone]
    Pay --> Risk[Risk / 3DS]
    Pay --> Orch[State Machine]
    Orch --> DB[(Payment DB + Ledger + Outbox)]
    Orch --> Route[Provider Router]
    Route --> Adapters[Provider Adapters]
    Adapters --> PSPs[Multiple PSPs]
    PSPs --> Webhook[Webhook Ingress]
    Webhook --> Orch
    DB -. events .-> Bus[(Event Bus)]
    Recon[Reconciliation] --> DB
```

### Architecture walkthrough: separate checkout, callbacks, and close

This **conceptual HLD** is not an actual Agoda or Stripe deployment. Solid arrows
show access/calls; DB events are background work. Returning processing is a valid
API result, not evidence that every downstream dependency completed.

- **App → API Gateway/Auth/Rate Limit → Payment API:** validate merchant identity,
  limits, operation schema, and idempotency. Tokens/IDs cannot authorize another
  merchant to access Tessa's intent.
- **Payment API → Token Vault/PCI Zone:** resolve an allowed token for processing.
  Raw PAN goes directly from hosted fields to this zone, not through ordinary APIs.
- **Payment API → Risk/3DS:** risk can approve, deny, hold, or request customer action.
  A challenge may continue asynchronously; abandonment is not a captured payment.
- **Payment API → State Machine → Payment DB/Ledger/Outbox:** persist intent, attempt,
  operation key/provider identity, and known facts. This is internal write authority;
  no PSP call begins without durable operation identity.
- **State Machine → Provider Router → Adapters → Multiple PSPs:** eligibility and
  policy choose a provider; adapters translate capabilities without losing references.
  The PSP owns its operation outcome; our ledger owns the internal accounting record.
- **PSPs → Webhook Ingress → State Machine:** callbacks are an independent async
  result path. Verify signatures, deduplicate event IDs, and use state guards so
  callback-before-response and response-before-callback converge.
- **DB → Event Bus:** relay committed status/accounting facts to downstream consumers.
  The drawing intentionally does not enumerate every dashboard/report consumer.
- **Reconciliation → DB:** process encrypted provider statements and bank records,
  record breaks, and apply audited repairs rather than overwriting immutable history.

Reconciliation also needs provider/bank evidence reads, omitted as implementation
detail. Dashboards/cache are derived; they cannot decide whether capture occurred.

#### Numbered happy path

1. Hosted card fields obtain a token without exposing PAN to LotusShop's normal API.
2. The merchant creates Tessa's intent; confirmation binds a key to the request hash.
3. Risk/authentication completes or returns an explicit required action.
4. The state machine stores the attempt/provider and operation before dispatch.
5. The adapter sends authorization; subsequent capture follows merchant policy.
6. Confirmed operation results update guarded state, appropriate ledger facts, and outbox.
7. The response/status API tells Tessa the known outcome; webhook duplicates do not repeat it.
8. Settlement reports and bank payouts later participate in three-way reconciliation.

#### Cancellation, refund, and method changes

1. Cancel an uncaptured authorization with a durable void operation after resolving
   any unknown capture; cancellation cannot erase money already collected.
2. A captured payment gets an independently idempotent refund guarded by remaining
   refundable amount, not a transition back to “failed.”
3. A definite soft decline may start an eligible new operation with a new key;
   unknown resend keeps the original key. Hard decline requires another method.
4. A new method/provider attempt preserves the intent and the resolved history of
   previous attempts; do not reset captured facts because the shopper retries.

#### Failure recovery and tradeoffs

If a PSP call times out, save unknown, use the known reference/webhook, and escalate
aged uncertainty. If DB is unavailable before durable identity, do not send money.
If provider success precedes a failed local journal write, return/retrieve processing
and repair from the saved operation and external evidence. Fenced home-region
failover prevents two gateways owning one payment. Smart routing improves conversion
for new work, while sticky in-flight routing deliberately limits aggressive failover.

## 9. Components

- Edge authenticates merchant and limits abuse.
- Vault keeps PAN outside ordinary services.
- Hosted fields: card inputs are iframes served from the PCI zone that post the PAN straight to the vault; merchant pages and ordinary services see only tokens, shrinking PCI scope.
- Risk/3DS produces explicit decisions/actions.
- Router uses versioned rules, capability, health, cost, and residency.
- Alternative payment methods (wallets, bank transfer/real-time payments, BNPL, local methods) use redirect/QR `next_action`, asynchronous webhook completion, often no separate auth/capture, and their own refund/dispute rules—encoded in the router's capability matrix.
- Adapter translates normalized operations without hiding provider references.
- Reconciler closes asynchronous truth gaps.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant D as DB
    participant P as PSP
    C->>G: Confirm intent + key
    G->>D: Bind key to request hash, persist attempt/stable reference
    G->>P: Authorize
    alt response received
        P-->>G: approved/declined/action
        G->>D: State + ledger/outbox
    else timeout after send
        G->>D: UNKNOWN
        G->>P: Status lookup using same reference
    end
    G-->>C: terminal or PROCESSING
```

## 11. Scaling/partitioning

- Stateless APIs; shard by merchant/payment ID.
- Preserve payment home region and fence failover.
- Per-provider bulkheads, queues, circuit breakers, and adaptive routing.
- Separate webhook, reconciliation, and report capacity.
- Read replicas/search projection for merchant dashboards.

## 12. Cache/queues

- Cache merchant/routing/provider configuration with version.
- Do not use cache as payment truth.
- Outbox publishes status; consumer inbox dedups.
- Provider calls use bounded queues/deadlines, never indefinite retries.
- Reconciliation/report file processing is asynchronous with DLQ/manual review.

## 13. Failures

- Retry only when operation semantics and stable provider key make it safe.
- Circuit breaker does not reroute an ambiguous attempt to another provider.
- Webhook before synchronous response: conditional state transitions converge.
- Provider outage: route new eligible intents; preserve in-flight affinity.
- DB unavailable: do not call provider unless durable intent/attempt identity exists.
- Ledger write fails: do not acknowledge captured internal outcome; repair through the persisted operation and provider truth.
- Authorization window: store `auth_expires_at` per authorization—prefer the PSP value (e.g., Stripe `payment_method_details.card.capture_before`), else a conservative Payments Ops table. Stripe example (Stripe docs, retrieved December 3, 2026): card-not-present—Visa 7 days CIT / 5 days MIT (Stripe's exact MIT window is 4 days 18 hours), Mastercard, Amex, Discover 7 days; card-present—Mastercard, Amex, Discover 2 days; extended authorization only where eligible. Network maximums (e.g., lodging pre-/estimated authorizations) can differ from PSP limits (secondary sources; confirm with the acquirer).
- Expiry scanner on `(status, auth_expires_at)` captures or reauthorizes with a safety margin and alerts on near-expiry backlog. Reauthorization is a new AUTHORIZE operation with its own key and can be declined.
- Capture: `CAPTURE_PENDING → CAPTURED | CAPTURE_FAILED | CAPTURE_UNKNOWN`; unknown resolves by the known provider ID, and any resend reuses that operation's key, while a retry after a definite failure or soft decline is a new operation with a new key (a reused key can replay the stored failure). Enforce `Σcaptured ≤ authorized` and `Σrefunded ≤ Σcaptured`. On failure: retry soft declines or resolve unknown → reauthorize if expired → ask for a new payment method before a deadline → otherwise void the remaining authorization and notify the merchant, who cancels and releases inventory → high value to manual review.

## 14. Consistency/availability

- Strong state/ledger constraints per payment.
- Eventual dashboards, notifications, and settlement views.
- Multi-region reads can be global; writes have home ownership.
- Fail closed on duplicate-risk ambiguity, but return retrievable processing state.
- Provider/bank reconciliation is part of correctness.
- RPO/RTO: payment state, ledger, outbox, and idempotency records RPO ≈ 0 via synchronous/quorum replication, RTO in minutes with fenced failover; routing/config caches and dashboards are rebuildable (no RPO).

## 15. Trade-offs

Active-active writes improve regional latency but make duplicate prevention and ledger ownership harder; home-region writes with fenced failover are safer. Smart routing improves conversion/cost but requires experimentation guardrails and sticky routing for in-flight attempts.

## Reconciliation, migration, and ownership

- Settlement files: ingest each PSP settlement report and bank statement idempotently (file ID + checksum), keep the encrypted raw file, and parse it into normalized lines.
- Three-way match: ledger ↔ PSP settlement report ↔ bank statement, keyed by `provider_ref`/operation ID and comparing amount, currency, fees, FX, and value date. The bank leg matches net PSP payout batches, not single payments.

| Break | Typical cause | Aging → escalation (illustrative assumption) |
|---|---|---|
| PSP has it, ledger missing | Capture succeeded after a lost response | >24 h → Payments on-call |
| Ledger has it, PSP missing | Late PSP file or wrongly resolved `UNKNOWN` | >2 settlement cycles → Finance |
| Amount/fee/FX mismatch | Interchange, scheme fee, or rate difference | Within tolerance → fee/FX-difference account; else Finance |
| PSP settled, bank missing | Payout batch not credited | Value date + 2 days → Treasury |
| Duplicate | Two captures for one operation | Page immediately |

- Every break has an ID, owner, age, and SLA; Finance signs off the daily close, and there are no silent write-offs.
- PSP migration/rollback: move merchant cohorts by routing-policy version, keep in-flight attempts on their original provider, roll back by reverting the policy version, and move stored credentials by PSP-assisted vault-to-vault token export instead of re-collecting cards.
- Decision rights: Payments owns routing, retries, and capture policy; Risk owns 3DS/fraud thresholds and holds; Finance owns reconciliation, settlement, and accounting sign-off; Legal/Compliance owns PCI scope and data residency; Product owns checkout UX.

## Security/testing/metrics

PCI segmentation, tokenization, encryption, secret rotation, signed webhooks, least privilege, audit, fraud controls, retention. PCI DSS v4.0.1 was published in June 2024; v4.0 future-dated requirements (e.g., payment-page script inventory and tamper detection, MFA for all access into the cardholder data environment) have been mandatory since March 31, 2025 (regulatory summary, not legal advice). Test duplicate/timeout/crash matrices, idempotency-key reuse with a different payload, 3DS and APM abandonment, authorization expiry and reauthorization, provider failover, webhook ordering, partial capture/refund, ledger invariants, region failover, and reconciliation. Measure authorization/capture success, latency excluding/including PSP, unknown age, near-expiry authorizations, duplicate suppression, provider health, 3DS conversion, reconciliation breaks by type and age, ledger invariant, and availability by merchant/region.

## Follow-ups

**Timeout then retry another PSP?** Not until the original outcome is resolved.  
**Provider routing?** Eligibility and residency first, then health/conversion/cost using versioned policies.  
**Four nines despite PSP outage?** Gateway API can remain available with processing/fallback, but end-to-end success depends on providers.

**Interviewer checkpoint:** After capacity, pause: "Is three payment attempts per DAU right, or does most traffic browse with a small paying fraction—and are we a gateway in front of PSPs or the merchant of record?"

## Learning resources

Evidence: [10M-DAU report](https://leetcode.com/discuss/post/8487700) and
[specific audit](../../14-browser-source-audit.md#9-flight-aggregator-and-10m-dau-payment-gateway)
establish the prompt, not the assumed TPS. These are **technical learning, not question evidence**:

- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests): replay behavior, including stored failed responses.
- [Stripe authorization holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): capture windows and provider-supplied expiry.
- [Stripe search](https://docs.stripe.com/search): why an eventually searchable “not found” cannot prove no charge occurred.
- [Google SRE alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): separate API availability from payment success and alert on sustained error-budget burn.

## Spoken close

> For 10 million DAU I use stateless gateway APIs around a durable payment state machine, token vault, strongly consistent ledger, and isolated provider adapters. Stable idempotency, unknown states, webhooks, status lookup, and reconciliation make external uncertainty recoverable; routing and bulkheads improve availability without risking duplicate charges.

