# Round 2 — Pricing, Metered Suppliers, Rules, and Price Tracking

This file covers four supplied prompts:

1. Flight pricing for external vendors.
2. Flight search with metered vendor APIs.
3. Dynamic pricing rules.
4. Price tracking/comparison with alerts and history.

---

# Part A — Flight pricing API for external vendors

## 1. Clarify semantics before architecture

Ask:

- Is Agoda calculating the sell price, exposing supplier cost, or distributing an already-computed quote?
- Are prices public, partner-specific, customer-segment-specific, or negotiated?
- Does a returned price guarantee booking, and for how long?
- Must taxes and fees be included?
- Which currency and exchange-rate timestamp apply?
- What does “fairness” mean: equivalent inputs receive equivalent pricing, contractual parity, or regulatory non-discrimination?
- Is the system on the booking critical path?

Assume:

- External vendors request a quote for an itinerary/context.
- The system applies versioned pricing rules to a normalized base amount.
- A quote is immutable, auditable, and valid for a short period.
- Booking must reference and revalidate the quote.

Core invariants:

1. Same normalized input, eligibility data, and policy version produce the same result.
2. Every amount is represented in integer minor units or a decimal type, never binary floating point.
3. No hidden or unauthorized partner/customer attribute changes the result.
4. The final quote explains base, taxes, fees, adjustments, currency, policy version, and expiry.
5. Booking cannot mutate a quote or use it outside its eligibility/expiry scope.

## 2. API

For a complex quote calculation:

```http
POST /v1/price-quotes
Authorization: Bearer <partner token>
Idempotency-Key: 9787c34f-...
Content-Type: application/json
```

```json
{
  "offer_id": "off_123",
  "travelers": [
    {"type": "ADULT", "count": 2}
  ],
  "currency": "USD",
  "market": "US",
  "sales_channel": "PARTNER_API",
  "customer_context_token": "signed-minimal-context"
}
```

Response:

```json
{
  "quote_id": "q_456",
  "offer_id": "off_123",
  "total": {"amount_minor": 85342, "currency": "USD"},
  "breakdown": {
    "base": 70000,
    "taxes": 12000,
    "fees": 5000,
    "discounts": -1658
  },
  "policy_version": "pricing-2026-11-29.17",
  "valid_until": "2026-11-29T18:22:00Z",
  "revalidation_required": true
}
```

Why `POST`:

- Request can contain structured/contextual data.
- A durable quote resource is created.
- Partner context may be inappropriate in a URL/cache log.

The idempotency key prevents duplicate quote records and gives stable behavior across retries. Bind it to caller plus a canonical request hash (normalized body) before any offer/tax/FX call; reject conflicting reuse. A same-key, same-payload retry after completion replays the stored original response.

Errors are problem+json with `type` and `code`; clients branch on `code`, never on the HTTP status alone. Idempotency codes follow `draft-ietf-httpapi-idempotency-key-header-09` (IETF Internet-Draft, published November 21, 2026, expires May 25, 2027; a draft, not a standard):

- `400`: invalid itinerary/context/currency; `400 IDEMPOTENCY_KEY_MISSING` when the required key is absent.
- `401/403`: invalid partner or scope.
- `409 REQUEST_IN_PROGRESS` (+ `Retry-After`): the original request with this key is still running.
- `409 OFFER_STALE`: domain error; the referenced offer changed or expired, so re-search or reprice.
- `422 IDEMPOTENCY_KEY_REUSED`: same key, different canonical request hash.
- `422 NO_VALID_PRICE`: domain error; valid request but no applicable/valid price.
- `429`: contractual quota exceeded.
- `503`: pricing dependencies unavailable; retry policy declared.

## 3. Architecture

```mermaid
flowchart LR
    Partner[External Partner] --> Edge[Gateway / Auth / Quota]
    Edge --> Quote[Price Quote Service]
    Quote --> Offer[Offer Snapshot Store]
    Quote --> Context[Eligibility / Partner Context]
    Quote --> Engine[Deterministic Pricing Engine]
    Engine --> Rules[(Compiled Rule Snapshot)]
    Engine --> FX[(Versioned FX / Tax Data)]
    Quote --> Quotes[(Immutable Quote Store)]
    Quote --> Outbox[(Outbox)]

    Admin[Pricing Control Plane] --> Validator[Validate / Simulate / Approve]
    Validator --> Registry[(Immutable Rule Registry)]
    Registry -. publish version .-> Rules
    Outbox -. events .-> Audit[(Audit / Analytics)]
```

Separate:

- **Control plane:** author, validate, simulate, approve, version, and roll out rules.
- **Data plane:** evaluate a precompiled immutable rule snapshot with no remote rule lookup on every quote.

This makes the hot path fast and a policy change auditable/rollbackable.

## 4. Price calculation pipeline

Use a deterministic order:

1. Load immutable offer/base price and provenance.
2. Verify partner/customer eligibility.
3. Select explicit policy version.
4. Normalize currency/units and tax jurisdiction.
5. Evaluate eligible rules.
6. Resolve conflicts/stacking.
7. Apply minimum margin, maximum markup/discount, and legal guardrails (below).
8. Calculate taxes/fees in the documented order.
9. Round once at defined boundaries using currency-specific rules.
10. Persist immutable quote and explanation.

Do not perform remote calls inside individual rule evaluation. Fetch required facts once with deadlines or include them in a signed context token.

### Legal guardrails (regulatory summary, not legal advice)

- **Air, US:** 14 CFR 399.84 (US DOT) — the advertised fare is the entire price, including mandatory taxes and fees; optional services are opt-in. The DOT final rule of July 2, 2026 (91 FR 40368) restored the 2011 ancillary-fee standards after the Fifth Circuit vacated the 2024 rule.
- **Air, EU:** Regulation (EC) 1008/2008 Article 23 — the final price includes all unavoidable, foreseeable taxes, charges, and fees; optional supplements are opt-in.
- **Lodging, US:** FTC Rule on Unfair or Deceptive Fees, 16 CFR Part 464 (published January 10, 2025, 90 FR 2066; effective May 12, 2025) — short-term lodging and live-event tickets display the total price including all mandatory fees, such as resort fees.
- **Personalized prices, EU:** Directive (EU) 2019/2161 (Omnibus) inserted CRD Article 6(1)(ea) — disclose when a price is personalized through automated decision-making; demand-based dynamic pricing without personalization is not covered. CRD Article 3(3)(k) excludes passenger transport services from Article 6, so the duty reaches in-scope services such as hotel stays, not flight-only contracts.
- **Reduction announcements, EU:** the PID Article 6a prior-price rule (lowest price in the prior 30 days) applies to goods, not services (Commission Notice 2021/C 526/02, snippet-only); misleading reference prices for hotel/flight services fall under the UCPD.
- **Implementation:** tag each breakdown line `mandatory` or `optional`; `total` includes every mandatory line, so a partner can display a compliant all-in price. Set `personalized: true` on the quote when a personalization rule fired; it drives the disclosure. Legal/Compliance owns the per-market rule table and disclosure text.

## 5. Fairness and consistency

“Fairness” requires a precise policy, not a slogan.

Technical controls:

- Explicit, reviewed attributes allowed in pricing.
- Deterministic rules and versioned inputs.
- Partner-specific contract terms modeled openly, not hidden in code branches.
- Protected attributes and their proxies excluded unless legally required and approved; the distribution analysis below tests for proxy effects.
- Explainability: rule IDs and adjustment breakdown.
- Offline distribution analysis by market/channel/segment.
- Guardrails on price movement and margin.
- Dual approval for sensitive policy changes.
- Shadow evaluation before activation.
- Immutable audit of who changed what, why, and when.

Consistency choices:

- A quote pins rule, offer, FX, and tax versions.
- Reads of control-plane configuration may be eventually consistent, but a single quote must use one coherent snapshot.
- Multi-region rule rollout uses immutable version IDs; requests select only versions marked active for that region.
- Booking revalidation that finds a different price returns `PRICE_CHANGED` with a new quote (`quote_id`, total, `valid_until`). Never auto-accept: the customer explicitly consents by resubmitting with the new `quote_id`, unless the honor-or-reprice policy (Product with Finance) absorbs a within-tolerance change.

**Decision rights:** Product owns pricing UX, disclosure, and honor-or-reprice (with Finance); Finance owns reconciliation and accounting sign-off; Legal/Compliance owns regulatory text and consent; Partner/Supplier management owns contracts and quotas; the owning engineering team owns SLOs and on-call.

## 6. Scale and availability

Suppose 20,000 peak quote requests/second and a 4 KB response:

```text
egress ≈ 80 MB/sec before protocol overhead
```

Design:

- Stateless quote-service replicas.
- Rules held in memory and atomically swapped by version.
- Offer/context data cached with strict version/tenant keys.
- Partition quote records by stable hash of `quote_id` or account/time.
- Multi-AZ relational or strongly consistent KV store for quote idempotency and immutable records.
- Regional serving where regulations allow.
- Regional idempotency ownership: each `(partner_id, idempotency_key)` belongs to the partner's home region (or one global strongly consistent store). A retry that lands in another region is forwarded to the owner, or rejected with a retryable `503` if the owner is unreachable; it is never executed twice.
- RPO/RTO by data class: idempotency records and quotes (bookings reference them) need RPO ≈ 0 via synchronous/quorum replication and RTO in minutes; compiled rules and offer/FX/tax caches are rebuildable from the registry and sources (no RPO), with RTO = warm-up.

Graceful degradation must be product-approved:

- If nonessential personalization fails, using a documented base policy may be safe.
- If tax, eligibility, or authoritative offer is unavailable, fail explicitly rather than invent a plausible price.
- Never silently reuse another partner's cached result.

## 7. Cache policy

Cache only deterministic, safely reusable inputs:

- Compiled rules by version.
- Static partner configuration.
- Versioned tax/FX data.
- Offer snapshots within their freshness window.

A final personalized quote cache key must include every result-affecting dimension and usually has low reuse. Prefer idempotency storage over broad response caching.

## 8. Security and abuse

- OAuth2/mTLS and partner scopes.
- Contractual quotas plus burst limits.
- Signed offer/context references; do not accept arbitrary internal prices from clients.
- Replay protection and quote ownership validation.
- Encrypt commercial terms and customer context.
- Minimize PII and prevent it from entering logs.
- Detect quote scraping and abnormal market/currency patterns.

## 9. Testing

- Golden tests for rule/order/rounding combinations.
- Property tests: total equals breakdown; price remains within guardrails; deterministic repeat.
- Differential test old/new rule engine over recorded traffic.
- Shadow policy simulation and business KPI analysis.
- Concurrency/idempotency tests.
- Rule-distribution rollback and partial-region rollout.
- Load test with realistic rule count and cache miss.
- Failure injection for offer, tax, FX, and rule refresh.

---

# Part B — Flight search with metered vendor APIs

## 1. The key insight

If vendor calls cost money or consume strict quotas, querying every vendor for every search is economically and operationally invalid.

Model the problem as:

```text
maximize expected result quality / conversion
subject to:
  user latency
  vendor quota
  call cost
  freshness
  reliability
```

## 2. Architecture

```mermaid
flowchart LR
    Client --> Search[Search API]
    Search --> Cache[(Aggregated Cache / Search Index)]
    Search --> Planner[Supplier Selection Planner]
    Planner --> Budget[Quota + Cost Budget Service]
    Planner --> Tasks[(Search Task Queue)]
    Tasks --> Connectors[Supplier Connector Pools]
    Connectors --> Vendors[Metered Vendor APIs]
    Connectors --> Normalize[Normalize / Deduplicate]
    Normalize --> Cache
    Normalize --> Results[(Durable Result Store)]
```

## 3. Supplier selection

Start with a transparent heuristic:

- Route/market coverage.
- Historical success and latency.
- Price competitiveness.
- Cache age.
- Remaining quota and marginal cost.
- Business contracts.

Example score:

```text
expected incremental value
  = coverage_probability
  × probability_of_better_offer
  × conversion_value
  - call_cost
  - latency_penalty
```

Query suppliers in waves:

1. Return fresh cached results immediately.
2. Query a small high-value set in parallel.
3. If result quality/coverage is insufficient and deadline/budget remains, query another wave.
4. Allow selected late calls to refresh the cache after the client response.

Do not jump to opaque machine learning. A Staff answer should first provide a measurable heuristic, exploration policy, safety constraints, and offline evaluation. More advanced contextual bandits can be an evolution.

## 4. Reduce paid calls

- Canonical cache keys and one-hour or supplier-specific freshness.
- Request coalescing for identical searches.
- Proactive refresh of popular routes/dates.
- Bulk/feed APIs where vendors offer them.
- Scheduled ingestion for stable inventory.
- Negative cache for valid no-result outcomes.
- Adaptive TTL: shorter for volatile near-term travel, longer for stable future dates.
- Reuse supplier responses across compatible searches where contract permits.
- Stop calling after a quality/completeness threshold.

## 5. Quota enforcement

Per supplier:

- Hard daily cap: atomic counter per `(supplier_id, billing_day)`, with `billing_day` computed in the supplier's contractual timezone. Reserve a unit before each call, commit once the request is sent (count it even if it times out; the supplier likely did), and release only if the call is dropped before sending.
- Lease budget chunks from that counter to instances/regions so it is not a hot global key; the Quota + Cost Budget Service owns counters and leases. Unused leases expire or return to the pool; a crashed holder's lease counts as spent until reconciliation, so failures err toward underspending, never overspending. Shrink chunks as the day's remaining budget falls.
- Reconcile daily against supplier-reported usage and alert on drift.
- Token bucket only for per-second smoothing: it admits up to `B + r·T` calls over any window `T` and is not aligned to the billing day, so it cannot enforce a hard daily cap. Illustrative: a 1M/day cap smoothed at `r = 1M / 86,400 s ≈ 11.57/s` with burst `B = 5,000` admits up to 1,005,000 calls in one billing day.
- Concurrency/bulkhead limit.
- Reserved capacity for booking revalidation, which is more valuable than speculative search; carve it out of the daily cap and the concurrency limit so search cannot consume it.
- Deadline-aware queue; discard work whose result can no longer be used.
- Cost ledger and alerts.

If quota is nearly exhausted:

- Reduce low-value exploratory calls.
- Serve cache with age/completeness metadata.
- Preserve capacity for bookings/high-value markets.
- Never accidentally exceed a contractual cap because several pods keep independent local counters: pods spend only leased chunks of the shared daily counter, and the per-second rate is split across pods or enforced by a shared limiter.

Migration: run the counter in shadow mode (count and compare with supplier-reported usage) before enforcing; rollback returns to conservative static per-pod slices.

## 6. Metrics

- Paid calls per search and per booking.
- Cost per successful booking.
- Cache/coalescing hit rate.
- Result coverage, freshness, and best-price lift from each supplier.
- Supplier latency/error/quota utilization.
- Search conversion versus number/cost of calls.
- Percentage served stale/partial.

---

# Part C — Dynamic pricing rules system

## 1. Functional requirements

- Create, validate, approve, schedule, version, and retire rules.
- Conditions: market, supplier, channel, dates, inventory, customer eligibility, basket, and experiment.
- Actions: percentage/fixed discount, markup, fee, cap/floor, tiered amount.
- Rule priority, exclusivity, stacking groups, and conflict behavior.
- Preview/simulate against sample or historical traffic.
- Explain which rules affected a price.
- Fast real-time evaluation.

## 2. Rule model

```json
{
  "rule_id": "summer-partner-discount",
  "version": 7,
  "status": "APPROVED",
  "effective_from": "2027-01-01T00:00:00Z",
  "effective_to": "2027-02-01T00:00:00Z",
  "priority": 200,
  "stacking_group": "partner_discount",
  "exclusive": true,
  "currency": "USD",
  "conditions": {
    "all": [
      {"field": "market", "op": "IN", "value": ["TH", "SG"]},
      {"field": "partner_tier", "op": "EQ", "value": "GOLD"},
      {"field": "basket_minor", "op": "GTE", "value": 50000}
    ]
  },
  "action": {
    "type": "PERCENT_DISCOUNT",
    "basis_points": 500,
    "max_discount_minor": 10000
  }
}
```

Money fields (`basket_minor`, `max_discount_minor`) are integer minor units in the rule's `currency` using the ISO 4217 exponent (USD 2: `50000` = USD 500.00; `10000` = USD 100.00). The basket is compared after currency normalization at the quote's pinned FX version (Part A pipeline step 4); the validator rejects money fields in a rule that has no `currency`.

Avoid arbitrary executable scripts from users. Use a constrained typed DSL:

- Whitelisted fields/operators/actions.
- Static type and unit checking.
- Complexity and rule-count limits.
- No unbounded loops or remote I/O.

## 3. Precedence and conflicts

Define this before implementation:

1. Filter rules by effective time and eligibility.
2. Order by priority, then stable rule ID.
3. Apply at most one rule per exclusive stacking group.
4. Apply compatible additive/multiplicative actions in a documented order.
5. Enforce final floors/caps and margin rules.

Reject or warn on:

- Same priority plus overlapping exclusive conditions.
- Impossible date ranges.
- Circular dependencies.
- Unsupported currency/unit.
- Conditions on fields outside the reviewed allow-list (protected attributes or their proxies); personalization rules must set the quote's `personalized` flag for disclosure (Part A legal guardrails).
- Discount that can violate floor/margin.
- Broad rule unexpectedly covering most traffic.

## 4. Control plane

Workflow:

```text
DRAFT -> VALIDATED -> APPROVED -> SCHEDULED -> ACTIVE -> RETIRED
```

Every approved version is immutable. Editing creates a new version.

Controls:

- RBAC and separation of author/approver.
- Audit log and business ticket/reason.
- Static validation and overlap analysis.
- Simulation over historical samples.
- Estimated impact and guardrail report.
- Canary by market/traffic percentage.
- Instant rollback to previous version.

## 5. Data plane

- Control plane publishes an immutable compiled ruleset.
- Evaluators load it into memory.
- Atomic pointer/version swap avoids mixed configuration.
- Request pins the version.
- Evaluation emits rule trace IDs, not full sensitive context.
- No database query per rule.

For thousands of rules, compile indexes by common selective dimensions such as market, channel, product type, and effective interval before evaluating detailed predicates.

## 6. Tiered pricing example

Represent tiers explicitly:

```text
0–4 units:       $100 each
5–9 units:        $95 each
10+ units:        $90 each
```

Clarify whether tiers are:

- **Volume pricing:** all units use the reached tier.
- **Graduated pricing:** each band has its own price.

This is a classic source of production bugs; encode semantics in the rule type and test boundaries.

## 7. Failure and rollout

- If a new ruleset cannot be loaded, keep serving the last known good version and alert.
- If no valid ruleset exists at startup, fail readiness rather than using an unknown default.
- Signed/versioned artifacts prevent corruption.
- Control-plane outage must not stop pricing.
- Use a kill switch for a bad rule and compensate affected customers through a separate audited process.

---

# Part D — Price tracking and comparison

## 1. Requirements

- Track offers for a normalized product across many retailers/vendors.
- Preserve price history.
- Show current comparable prices.
- Allow users to create price-drop alerts.
- Avoid duplicate/noisy alerts.
- Handle products changing, disappearing, or varying by shipping/tax/variant.

## 2. Clarify “price”

Comparable total may include:

- Item/base amount.
- Tax.
- Shipping/resort/service fee.
- Currency and exchange rate.
- Membership requirement.
- Variant, occupancy, fare/room terms.

Store both raw components and a normalized comparison total. Never compare a nonrefundable room-only rate with a refundable breakfast-included rate as if identical. For US short-term lodging, the displayed total must include mandatory fees such as resort fees (FTC 16 CFR Part 464; Part A legal guardrails).

## 3. Architecture

```mermaid
flowchart LR
    Sched[Adaptive Scheduler] --> Tasks[(Vendor Fetch Tasks)]
    Tasks --> Connectors[Vendor Connectors]
    Connectors --> Raw[(Raw Payload Store)]
    Raw --> Normalize[Normalize + Entity Resolution]
    Normalize --> Stream[(Price Observation Stream)]
    Stream --> Current[(Current Offer Store)]
    Stream --> History[(Time-Series / Object Store)]
    Stream --> AlertEval[Alert Evaluator]
    AlertEval --> Alerts[("Alerts + alert_deliveries outbox")]
    Alerts -. relay .-> Notify[(Notification Queue)]
    Notify --> Channels[Email / Push]
    API[Comparison API] --> Current
    API --> History
    User --> API
```

## 4. Data model

```text
canonical_product(
  product_id, product_type, normalized_attributes, match_version
)

vendor_listing(
  vendor_id, vendor_listing_id, product_id, variant_key, url, status
)

price_observation(
  vendor_id, vendor_listing_id, observed_at,
  base_minor, tax_minor, shipping_minor, total_minor,
  currency, normalized_total_minor, normalized_currency,
  availability, terms_hash, source_event_id
)

current_offer(
  product_id, vendor_id, variant_key, terms_hash,
  latest_observation_at, normalized_total_minor, availability
)

alert(
  alert_id, user_id, product_id, variant_key,
  threshold_minor, currency, status,
  state ARMED|TRIGGERED, trigger_version, cooldown_until
)

alert_deliveries(
  alert_id, trigger_version, observation_id, channels, status,
  PRIMARY KEY (alert_id, trigger_version)
)
```

`status` is the user's lifecycle (active/paused/deleted); `state` is the firing state machine. `alert_deliveries` is the outbox written in the same transaction as the `ARMED→TRIGGERED` CAS.

## 5. Ingestion and deduplication

- Idempotency key on vendor/source observation identity.
- If no source ID exists, hash normalized payload plus vendor/listing/observation bucket.
- Preserve all meaningful changes; optionally suppress identical consecutive points in the chart projection.
- Store event time and ingestion time separately.
- Late observations update history but should not overwrite a newer `current_offer`.
- Entity-resolution version is recorded so matches can be rebuilt.

## 6. Storage and indexes

At 10 million tracked listings refreshed hourly:

```text
240 million observations/day
at 150 bytes logical ≈ 36 GB/day before indexes/replication
```

Use:

- A high-write time-series/wide-column store or partitioned analytical table for recent history.
- Object storage in columnar format for long retention.
- Relational/strong KV store for user alerts and current state (alerts and consent records: RPO ≈ 0 via synchronous/quorum replication; current offers and chart aggregates are rebuildable from observations).
- Search index for product discovery, not authoritative prices.

Partition history by date and hash/listing or product. Index current offers by `(product_id, variant_key, normalized_total)`.

## 7. Alert evaluation

When a new current observation arrives:

1. Find active alerts for the canonical product/variant.
2. Convert using the alert's pinned or current FX policy.
3. Verify comparable terms and availability.
4. Detect threshold crossing, not merely “still below”: only an `ARMED` alert can fire.
5. In one transaction, compare-and-set `ARMED→TRIGGERED` (incrementing `trigger_version`) and insert the `alert_deliveries` outbox row (SQL below).
6. Send asynchronously with retry/DLQ; deliveries dedupe on `(alert_id, trigger_version)`, and each channel send uses `(alert_id, trigger_version, channel)` as its provider idempotency key.

```sql
UPDATE alert SET state = 'TRIGGERED', trigger_version = trigger_version + 1
WHERE alert_id = :a AND state = 'ARMED' AND trigger_version = :v;  -- 0 rows: already fired; stop
INSERT INTO alert_deliveries (alert_id, trigger_version, observation_id, channels, status)
VALUES (:a, :v + 1, :obs, :channels, 'PENDING');                   -- same transaction
```

Noise controls:

- Re-arm (`TRIGGERED→ARMED`) only after hysteresis (price rises 2–5% above the threshold) or a cooldown, so an oscillating price does not spam.
- Require a meaningful percentage/absolute drop.
- Suppress an identical price.
- Notify only after availability confirmation if false positives are costly.
- Explain age, vendor, terms, and currency.

Consent and opt-out (generic/supplemental, not legal advice; Legal/Compliance owns the text):

- A user-created price alert is requested but promotional, so treat it conservatively as marketing: creating the alert is the opt-in for that product and channel; store the consent record (user, channel, time, wording version); include one-click unsubscribe/mute in every message; check the suppression list at send time. Cross-sell such as “similar deals” needs separate marketing consent.
- Transactional messages (booking confirmation, payment receipt, schedule change) do not depend on marketing consent and must not carry promotions.

Migration: when moving existing alerts to this model, initialize `state` from the current price (`TRIGGERED` if already at or below the threshold) so the cutover does not re-notify everyone.

## 8. Historical trends

Do not chart every raw point at long horizons. Precompute:

- Hourly/daily min, max, median, and last.
- Lowest price by comparable terms.
- Data coverage and stale periods.

Keep raw observations for a shorter repair/audit window and aggregates for long-term display.

## 9. Failures and data quality

- Vendor outage: mark stale; do not treat missing data as price increase.
- Parser/schema break: anomaly detector, quarantine, and connector kill switch.
- Currency feed unavailable: retain source price and last approved FX version; avoid publishing misleading normalized changes.
- Extreme price: validation bounds and confirmation fetch before broad alerting.
- Notification provider outage: queue/retry without re-evaluating or duplicating the business event.

## 10. Metrics

- Observation freshness and coverage by vendor/category.
- Fetch cost, success, throttles, and parse failures.
- Entity-match confidence and rematch rate.
- Current/history divergence.
- Alert qualification, duplicate suppression, delivery latency/failure.
- False-price incident rate and correction time.

