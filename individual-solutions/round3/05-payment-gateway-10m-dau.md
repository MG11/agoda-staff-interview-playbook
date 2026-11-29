# Payment Gateway for 10 Million DAU

> **Source:** [LeetCode — Agoda Staff Software Engineer, Bangkok, May 2026](https://leetcode.com/discuss/post/8487700) — browser-verified Round 3 report specifying a payment gateway for 10 million DAU, external-provider integration, and reconciliation.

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

Assume 10M DAU, three payment attempts/day, and 10× peak:

```text
30M attempts/day ≈ 347 TPS average
peak ≈ 3,500 TPS
webhooks/status/retries can add 2–3× internal traffic
```

At 4 KB durable data/attempt, base payment records are about 120 GB/day before indexes/replicas/logs.

## 5. Entities/state

```text
merchant, customer, payment_method_token, payment_intent,
payment_attempt, provider_operation, refund,
ledger journal/entry, provider_event, routing_decision
```

Keep intent/business identity separate from retriable provider attempts.

## 6. API

```http
POST /v1/payment-method-tokens
POST /v1/payment-intents        # Idempotency-Key
POST /v1/payment-intents/{id}/confirm
POST /v1/payment-intents/{id}/capture
POST /v1/refunds                # Idempotency-Key
GET  /v1/payment-intents/{id}
```

Return `next_action` for 3DS and `PROCESSING` for uncertain outcome.

## 7. Database/indexes

- Relational payment store + strongly consistent ledger.
- Unique merchant/idempotency operation.
- Unique provider/reference and provider/event ID.
- Index payment by merchant/created time and `(state, retry_at)`.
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

## 9. Components

- Edge authenticates merchant and limits abuse.
- Vault keeps PAN outside ordinary services.
- Risk/3DS produces explicit decisions/actions.
- Router uses versioned rules, capability, health, cost, and residency.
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
    G->>D: Persist attempt/stable reference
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

## 14. Consistency/availability

- Strong state/ledger constraints per payment.
- Eventual dashboards, notifications, and settlement views.
- Multi-region reads can be global; writes have home ownership.
- Fail closed on duplicate-risk ambiguity, but return retrievable processing state.
- Provider/bank reconciliation is part of correctness.

## 15. Trade-offs

Active-active writes improve regional latency but make duplicate prevention and ledger ownership harder; home-region writes with fenced failover are safer. Smart routing improves conversion/cost but requires experimentation guardrails and sticky routing for in-flight attempts.

## Security/testing/metrics

PCI segmentation, tokenization, encryption, secret rotation, signed webhooks, least privilege, audit, fraud controls, retention. Test duplicate/timeout/crash matrices, 3DS, provider failover, webhook ordering, partial capture/refund, ledger invariants, region failover, and reconciliation. Measure authorization/capture success, latency excluding/including PSP, unknown age, duplicate suppression, provider health, 3DS conversion, reconciliation mismatches, ledger invariant, and availability by merchant/region.

## Follow-ups

**Timeout then retry another PSP?** Not until the original outcome is resolved.  
**Provider routing?** Eligibility and residency first, then health/conversion/cost using versioned policies.  
**Four nines despite PSP outage?** Gateway API can remain available with processing/fallback, but end-to-end success depends on providers.

## Spoken close

> For 10 million DAU I use stateless gateway APIs around a durable payment state machine, token vault, strongly consistent ledger, and isolated provider adapters. Stable idempotency, unknown states, webhooks, status lookup, and reconciliation make external uncertainty recoverable; routing and bulkheads improve availability without risking duplicate charges.

