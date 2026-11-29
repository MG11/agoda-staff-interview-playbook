# Flight Pricing API for External Vendors

> **Source:** [Hello Interview — Design a Flight Pricing System for External Vendors](https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda) — browser-verified prompt with Agoda visible under “Asked at”; no round or numeric scale was shown.

## 1. Clarifying questions

- Are we exposing supplier cost, calculated sell price, or an immutable quote?
- Partner-specific contracts or one public price?
- Must taxes/fees be included? Quote validity?
- Definition of fairness: equal normalized inputs, regulatory constraints, or contract parity?
- Booking-critical latency/availability and currencies/markets?

## 2. Functional requirements

- Accept offer and pricing context.
- Apply versioned dynamic pricing/tax/FX policy.
- Return immutable quote and breakdown.
- Enforce partner eligibility/access.
- Revalidate quote during booking and audit every adjustment.

## 3. Nonfunctional requirements

- Deterministic result for identical normalized inputs and policy version.
- High throughput, low latency, multi-AZ.
- No floating-point money.
- Explainable/auditable pricing.
- Safe rule rollout and instant rollback.

## 4. Capacity

Assume 20,000 peak quote requests/sec and 4 KB response:

```text
egress ≈ 80 MB/sec before overhead
```

Stateless evaluation is horizontally scalable; remote rule lookup per quote is not.

## 5. Entities

```text
offer_snapshot, quote, quote_line,
pricing_policy_version, rule, partner_contract,
fx_version, tax_version, idempotency_record
```

Quote pins offer, policy, tax, FX, partner, amount, and expiry.

## 6. API

```http
POST /v1/price-quotes
Authorization: Bearer <partner token>
Idempotency-Key: ...
```

Request references a server offer plus market, passengers, currency, and signed minimal eligibility context. Response includes `quote_id`, integer-minor-unit total, breakdown, policy version, and `valid_until`.

Use `409` for conflicting idempotency/stale offer, `422` no valid price, `429` quota, and explicit `503` when required tax/eligibility data is unavailable.

## 7. Database and indexes

- Immutable quote store in strongly consistent relational/KV storage.
- Unique `(partner_id, idempotency_key)`.
- Quote lookup by ID and offer/expiry.
- Immutable rule registry indexed by status/effective interval/market.
- Audit store for policy changes and approvals.

## 8. Architecture

```mermaid
flowchart LR
    Partner --> Edge[Auth / Quota]
    Edge --> Quote[Quote Service]
    Quote --> Offer[(Offer Store)]
    Quote --> Engine[Deterministic Engine]
    Engine --> Rules[(Compiled Rules in Memory)]
    Engine --> Facts[(Versioned Tax / FX)]
    Quote --> Quotes[(Quote DB + Outbox)]
    Admin --> Control[Rule Control Plane]
    Control --> Registry[(Immutable Registry)]
    Registry -. publish version .-> Rules
```

## 9. Components

- Control plane validates, simulates, approves, versions, and rolls out rules.
- Data plane evaluates one immutable compiled snapshot.
- Quote store provides idempotency and booking reference.
- Policy guardrails enforce margin/discount/legal bounds.

## 10. Quote flow

```mermaid
sequenceDiagram
    participant P as Partner
    participant Q as Quote Service
    participant O as Offer Store
    participant E as Pricing Engine
    participant D as Quote DB
    P->>Q: Create quote
    Q->>O: Load immutable offer
    Q->>E: Evaluate pinned policy/tax/FX
    E-->>Q: Breakdown + explanation
    Q->>D: Persist idempotent quote
    Q-->>P: Quote ID + total + expiry
```

## 11. Scaling and partitioning

- Stateless quote workers.
- In-memory rules atomically swapped by version.
- Partition quotes by quote/partner hash and time.
- Regional serving with explicit policy versions.
- Cache versioned offer/tax/FX facts; protect hot partner keys.

## 12. Caching and queues

- Cache immutable compiled rule sets and versioned facts.
- Personalized final quotes generally have low shared-cache value; use idempotency storage.
- Rule publication and audit are asynchronous through outbox/events.
- If rule refresh fails, serve last known good version and alert.

## 13. Failures and bottlenecks

- Rule artifact invalid: reject activation/keep prior version.
- Tax/eligibility unavailable: explicit failure unless an approved fallback exists.
- Offer changed: stale-offer `409/422`, reprice.
- Cache loss: reload versioned facts; correctness remains in sources.
- Hot/expensive rules: constrain DSL complexity and pre-index candidates.

## 14. Consistency and availability

- One quote uses one coherent offer/rule/tax/FX snapshot.
- Control-plane propagation may be eventual; version activation is explicit.
- Quote persistence is strongly consistent/idempotent.
- Prefer correctness over availability when required tax/eligibility is unknown.

## 15. Trade-offs

A generic scripting engine is flexible but unsafe/slow. A constrained typed DSL is auditable and compilable. Partner-specific pricing is legitimate only when contract terms are explicit, authorized, and explainable—not hidden supplier branches.

## Fairness and security

Whitelist allowed attributes, exclude protected data unless approved, run distribution analysis, require dual approval for sensitive changes, sign offer/context references, minimize PII, and detect scraping. Fairness is a defined policy with measurable checks, not “same price for everyone.”

## Testing/metrics

Golden and property tests for rule order, rounding, boundaries, deterministic repeat, and breakdown sum. Differential/shadow old versus new policy; canary by market. Track p99, quote failures, rule version, guardrail triggers, booking reprice mismatch, and price distribution anomalies.

## Follow-ups

**Why POST?** It creates a durable quote from structured/sensitive context.  
**How ensure consistency?** Pin every input version in the quote.  
**What if new rules fail to load?** Keep last known good data-plane version; control-plane outage must not stop pricing.

## Spoken close

> I separate a governed rule control plane from a deterministic in-memory pricing data plane. Every external response is an immutable, version-pinned quote using decimal money, explicit partner eligibility, guardrails, explanation, and booking revalidation. The design scales horizontally while policy rollout remains auditable and reversible.

