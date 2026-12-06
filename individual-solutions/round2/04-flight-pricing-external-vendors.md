# Flight Pricing API for External Vendors

> **Source:** [Hello Interview — Design a Flight Pricing System for External Vendors](https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda) — browser-verified prompt with Agoda visible under “Asked at”; no round or numeric scale was shown.

## What was asked

Design flight-pricing APIs for external vendors, supporting dynamic pricing, fairness and consistency, high throughput/availability, rate limiting, and access control. The task is to expose prices safely and consistently, not merely collect flight-search results.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#4-flight-pricing-for-external-vendors); [original-source index](../../sources.md#round-2). The page associates the question with Agoda but gives no visible round or numeric scale. The solution's numbers and implementation are practice synthesis.

## Beginner guide: Orbit Travel asks for a usable price

Orbit Travel requests a price for offer O42 in USD. Supplier cost is only one input:
mandatory tax, partner contract, currency conversion, and approved pricing rules contribute
to the displayed total. Orbit needs quote Q42 that explains the total and when it expires.

**Actors:** external partner Orbit, Quote Service, offer owner, pricing engine,
tax/FX fact providers, rule authors/approvers, and booking consumers.
**Scope:** expose governed, consistent prices through a partner API.
**Excluded:** comprehensive flight discovery, airline inventory ownership, or implementing a payment gateway.
The source supplies a pricing problem, not a mandatory starting architecture.
The immutable quotes, technology choices, 20k-QPS scale, and validity period below are practice decisions.
Fairness must be defined with stakeholders; it is not an undocumented requirement that all partners pay the same price.

**Simple goal:** one request produces one explainable, authorized price from coherent inputs.
Read the issue explanations and section 8 walkthrough, then quote APIs/idempotency and versioning.
Read regulatory summaries as scoped policy guidance, not legal advice or source-reported interview constraints.

| Term | Meaning for Q42 |
| --- | --- |
| Quote / pinned version | Stored price promise or estimate / exact input version used to calculate it |
| Control plane / data plane | Manage approved rules / apply them to live quote requests |
| FX / minor units | Currency conversion / integer amount using that currency's exponent |
| DSL / guardrail | Restricted rule language / final bounds on acceptable pricing |
| Idempotency / request hash | One response for a retried identity / binding it to the same input |
| CAS / outbox | Conditional state change / durable message saved with the quote |
| Last known good | Approved rule version kept when a new one cannot safely load |
| RPO / RTO | Acceptable lost persisted state / recovery time |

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

Quote store (assumptions: 15-minute validity, every request persists a quote, peak sustained for a whole TTL, 1–4 KB per stored quote; an upper bound):

```text
live quotes ≈ 20,000/s × 900 s TTL = 18M
live data   ≈ 18M × 1–4 KB ≈ 18–72 GB (× RF if replicated: RF=3 → 54–216 GB)
writes      ≈ 20,000 quotes/s, each with its idempotency record in the same transaction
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

Request references a server offer plus market, passengers, currency, and signed minimal eligibility context. Response includes `quote_id`, integer-minor-unit total, breakdown, policy version, and `valid_until`. Minor units use ISO 4217 exponents (JPY 0, USD 2, KWD 3): `85342` minor units is USD 853.42, JPY 85,342, or KWD 85.342.

Idempotency follows `draft-ietf-httpapi-idempotency-key-header-09` (IETF Internet-Draft, published November 21, 2026, expires May 25, 2027; a draft, not a standard). Scope the key by `partner_id` and bind it to a canonical request hash before any offer/tax/FX call:

- `400 IDEMPOTENCY_KEY_MISSING`: required key absent.
- `422 IDEMPOTENCY_KEY_REUSED`: same key, different request hash.
- `409 REQUEST_IN_PROGRESS` + `Retry-After`: the original is still running.
- Same key and payload after completion: replay the stored original response.

Domain errors are separately coded problem+json (`type`, `code`): `409 OFFER_STALE`, `422 NO_VALID_PRICE`; also `429` quota and explicit `503` when required tax/eligibility data is unavailable. Clients branch on `code`, never on the HTTP status alone.

## 7. Database and indexes

- Immutable quote store in strongly consistent relational/KV storage.
- Unique `(partner_id, idempotency_key)` storing `request_hash`, status, and the original response.
- Quote lookup by ID and offer/expiry.
- Immutable rule registry indexed by status/effective interval/market.
- Audit store for policy changes and approvals.

## Explained issues: price correctness is a business contract

### Mixed input versions create an unrepeatable total

**Meaning:** a calculation must not read a changing rule/tax/FX set halfway through.
**Example:** Q42 uses an old discount and new tax table while a policy rollout occurs.
**Impact:** an identical retry can give a different price and audit cannot explain the original.
**Fix:** pin immutable offer, policy, tax, FX, and partner context once per quote;
persist those identities and the breakdown.
**Trade-off:** coherent snapshots may lag the latest update; define activation and emergency
revocation instead of pretending every region always has the latest rule instantaneously.

### Money representation and mandatory fees affect the actual advertised price

**Meaning:** currency exponents differ, and a bare supplier base amount is not necessarily the total.
**Example:** interpreting KWD minor units as cents changes the amount tenfold;
omitting unavoidable tax makes Orbit's displayed fare misleading.
**Impact:** financial discrepancies, lost trust, and market-specific compliance risk.
**Fix:** currency-aware integer/decimal arithmetic, explicit rounding, line-item mandatory/optional
flags, and a checked all-in total under approved per-market policy.
**Trade-off:** tax/FX availability becomes part of pricing correctness; fail explicitly when a
required fact is unknown rather than inventing zero tax. Legal owns the rules.

### A partner-provided attribute is not trusted eligibility

**Meaning:** callers cannot award themselves contract discounts or access another partner's offer.
**Example:** Orbit changes an eligibility field to "premium" or submits a rival's quote ID.
**Impact:** unauthorized pricing and leakage of commercial terms.
**Fix:** validate identity and ownership, derive contract context from trusted mapping,
and accept only signed/minimal eligibility facts within an approved allow-list.
**Trade-off:** verification adds dependencies and restricts flexible client context;
authorized contract differences are not automatically unfair.

### Retrying quote creation must preserve the original response

**Meaning:** POST can create durable state, and a lost response is not a failed write.
**Example:** Q42 commits, Orbit times out, then retries through another region.
**Impact:** duplicate quote state or a new price under a later policy breaks the retry contract.
**Fix:** claim partner-scoped idempotency plus request hash before expensive calls,
persist the original response with the quote, and route cross-region retries to the owning store.
**Trade-off:** strong coordination costs latency/availability; an unavailable home region
may return retryable failure instead of executing the same identity independently.

### An expiry time is not an unconditional inventory guarantee

**Meaning:** policy-pinned price and supplier availability are different guarantees.
**Example:** Q42 is unexpired but the supplier reprices or sells the last seat.
**Impact:** silently accepting a higher amount charges without informed agreement.
**Fix:** establish honor-or-reprice policy, revalidate at booking, and return a new quote
requiring consent unless approved tolerance is absorbed.
**Trade-off:** storing revocable/single-use quotes costs more than signed tokens;
tokens alone cannot enforce revocation or consumption without additional state.

### Flexible rules can become an unsafe execution platform

**Meaning:** arbitrary scripts/remote calls threaten deterministic, bounded pricing.
**Example:** one rule loops or fetches a remote service on each 20k-QPS evaluation.
**Impact:** a policy edit causes widespread latency or inconsistent totals.
**Fix:** constrained typed DSL, precompiled candidate indexes, simulation, approvals, and canary rollback.
**Trade-off:** some business logic is deliberately rejected or moved to precomputed facts.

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

### Architecture walkthrough: govern separately, calculate coherently

This HLD is conceptual, not a supplied diagram or one deployed service per icon.
The upper partner path is synchronous quote creation; the admin branch manages versions
asynchronously relative to those requests. Dashed publication does not occur for every quote.

| Component / arrow | Responsibility |
| --- | --- |
| Partner → Auth/Quota | Establish partner identity, allowed operations, and resource admission |
| Edge → Quote Service | Validate and claim request identity; orchestrate one coherent quote |
| Quote → Offer Store | Load a server-owned offer with provenance, terms, and version |
| Quote → Deterministic Engine | Supply normalized facts and pinned version identities |
| Engine → Compiled Rules in Memory | Evaluate an approved local snapshot; no live rule query per condition |
| Engine → Versioned Tax/FX | Resolve versioned required facts and currency-aware calculations |
| Quote → Quote DB + Outbox | Persist quote, breakdown, idempotency response, and pending event atomically |
| Admin → Rule Control Plane | Author, simulate, approve, and request activation/rollback |
| Control → Immutable Registry | Save approved versioned rule artifacts/history; registry is rule truth |
| Registry → Rules publication | Distribute approved versions; evaluators validate before atomic activation |

The offer source remains truth for supplier terms/inventory.
The registry owns approved rules; tax/FX providers own their facts.
Quote DB owns the persisted Q42 response and lifecycle, not the airline's remaining seats.
The outbox consumer is not drawn: it delivers audit/business events outside the request transaction.

**Happy path:**

1. Orbit authenticates and submits O42 plus a partner-scoped idempotency key.
2. Quote Service claims the key/request hash or replays a completed identical request.
3. It validates offer ownership/age and selects coherent policy, tax, FX, and contract versions.
4. The engine evaluates bounded local rules, resolves stacking, rounds, and checks guardrails.
5. Quote Service commits Q42, its complete response, and an outbox event.
6. Orbit receives total, breakdown, version identities, and validity.
7. A booking later refers to Q42; it checks expiry/ownership/lifecycle and supplier facts.

**Rule update:** an admin prepares version R8, passes validation/simulation/approval,
then publishes it. Each worker validates the artifact before atomic replacement;
explicit rollout routing pins new quotes to ready versions.
Q42 retains R7 unless approved revocation/honor-or-reprice policy requires a new consented quote.

**Failure recovery:** an invalid artifact leaves last known good R7 active.
Unknown required tax/eligibility yields explicit failure unless a documented approved fallback exists.
If the quote commit succeeds but HTTP is lost, the same key returns Q42, not a new evaluation.
If event delivery fails, replay the outbox; it does not roll back Q42.
Emergency rollback changes activation for future work and separately handles existing quote validity.

**Trade-offs:** local compilation removes control-plane latency from live pricing,
but region readiness/version skew must be managed. Quote storage buys revocation,
audit and conditional single-use consumption, while adding a strongly consistent write per request.
A signed quote token fits only contracts that do not need those stateful guarantees.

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
- Idempotency records live in the partner's home region (or one global strongly consistent store); a retry landing in another region is forwarded there or rejected with a retryable `503`, never executed twice.
- Cache versioned offer/tax/FX facts; protect hot partner keys.

## 12. Caching and queues

- Cache immutable compiled rule sets and versioned facts.
- Personalized final quotes generally have low shared-cache value; use idempotency storage.
- Rule publication and audit are asynchronous through outbox/events.
- If rule refresh fails, serve last known good version and alert.

## 13. Failures and bottlenecks

- Rule artifact invalid: reject activation/keep prior version.
- Tax/eligibility unavailable: explicit failure unless an approved fallback exists.
- Offer changed before quoting: `409 OFFER_STALE`; re-search or reprice.
- Price changed at booking revalidation: `PRICE_CHANGED` returns a new quote (`quote_id`, total, `valid_until`). Never auto-accept: the customer explicitly consents by resubmitting with the new `quote_id`, unless the honor-or-reprice policy (Product with Finance) absorbs a within-tolerance change.
- Cache loss: reload versioned facts; correctness remains in sources.
- Hot/expensive rules: constrain DSL complexity and pre-index candidates.

## 14. Consistency and availability

- One quote uses one coherent offer/rule/tax/FX snapshot.
- Control-plane propagation may be eventual; version activation is explicit.
- Quote persistence is strongly consistent/idempotent.
- Prefer correctness over availability when required tax/eligibility is unknown.
- RPO/RTO: quotes (bookings reference them) and idempotency records need RPO ≈ 0 via synchronous/quorum replication and RTO in minutes; compiled rules and tax/FX caches are rebuildable from the registry (no RPO), with RTO = warm-up.

## 15. Trade-offs

A generic scripting engine is flexible but unsafe/slow. A constrained typed DSL is auditable and compilable. Partner-specific pricing is legitimate only when contract terms are explicit, authorized, and explainable—not hidden supplier branches.

Quote state: a signed HMAC quote token (quote fields, `valid_until`, key ID `kid`) needs no lookup, but it cannot be revoked before expiry or made single-use, exposes its contents unless encrypted, and needs key rotation (accept old `kid`s during an overlap window). A TTL KV quote store costs a lookup and 18–72 GB of live state, but it is revocable, auditable, and enforces single use with a CAS on quote status at booking. Use the store for booking-critical quotes; a signed token only where revocation and single use are not required.

## Fairness and security

Whitelist allowed attributes, exclude protected data unless approved, run distribution analysis, require dual approval for sensitive changes, sign offer/context references, minimize PII, and detect scraping. Fairness is a defined policy with measurable checks, not “same price for everyone.”

## Price display rules (regulatory summary, not legal advice)

- **US air:** 14 CFR 399.84 (US DOT) — the advertised fare is the entire price, including mandatory taxes and fees; optional services are opt-in. The DOT final rule of July 2, 2026 (91 FR 40368) restored the 2011 ancillary-fee standards after the Fifth Circuit vacated the 2024 rule.
- **EU air:** Regulation (EC) 1008/2008 Article 23 — the final price includes all unavoidable, foreseeable taxes, charges, and fees; optional supplements are opt-in.
- **US lodging (if the API also prices hotels or packages):** FTC Rule on Unfair or Deceptive Fees, 16 CFR Part 464 (published January 10, 2025, 90 FR 2066; effective May 12, 2025) — short-term lodging and live-event tickets display the total price including all mandatory fees.
- **Contract consequence:** tag each breakdown line `mandatory` or `optional`; `total` includes every mandatory line, so partners can display a compliant all-in price. Set `personalized: true` when a personalization rule fired, so the partner can show the EU disclosure (CRD Article 6(1)(ea), inserted by Directive (EU) 2019/2161) for in-scope items such as hotels; flight-only quotes fall outside it because CRD Article 3(3)(k) excludes passenger transport services from Article 6. Legal/Compliance owns the per-market rules and text.

## Testing/metrics

Golden and property tests for rule order, rounding, boundaries, deterministic repeat, and breakdown sum. Differential/shadow old versus new policy; canary by market. Track p99, quote failures, rule version, guardrail triggers, booking reprice mismatch, and price distribution anomalies.

## Follow-ups

**Why POST?** It creates a durable quote from structured/sensitive context.  
**How ensure consistency?** Pin every input version in the quote.  
**What if new rules fail to load?** Keep last known good data-plane version; control-plane outage must not stop pricing.

**Interviewer checkpoint:** After the API contract, pause: "Is a quote a price guarantee until `valid_until` that we may need to revoke (quote store), or an estimate revalidated at booking (a signed token suffices)?"

## Learning resources

Question evidence: [original prompt](https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda)
and [specific audit](../../14-browser-source-audit.md#4-flight-pricing-for-external-vendors).
**Technical learning, not evidence of the question:**

- [ISO 4217](https://www.iso.org/iso-4217-currency-codes.html): learn currency minor-unit conventions before designing money fields.
- [Idempotency-Key draft](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header-09): study request-hash conflicts and retry semantics; this is a draft, not a standard.
- [Transactional Outbox](https://microservices.io/patterns/data/transactional-outbox.html): understand reliable publication after quote persistence.
- [EU air-price rules, Article 23](https://eur-lex.europa.eu/eli/reg/2008/1008/oj): learn why mandatory totals and optional supplements need distinct contract fields; market rules require legal review.

## Spoken close

> I separate a governed rule control plane from a deterministic in-memory pricing data plane. Every external response is an immutable, version-pinned quote using decimal money, explicit partner eligibility, guardrails, explanation, and booking revalidation. The design scales horizontally while policy rollout remains auditable and reversible.

