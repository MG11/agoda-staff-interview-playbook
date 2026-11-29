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

The idempotency key prevents duplicate quote records and gives stable behavior across retries. Bind it to caller plus request hash; reject conflicting reuse.

Errors:

- `400`: invalid itinerary/context/currency.
- `401/403`: invalid partner or scope.
- `409`: idempotency key reused with different input or stale offer.
- `422`: valid request but no applicable/valid price.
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
7. Apply minimum margin, maximum markup/discount, and legal guardrails.
8. Calculate taxes/fees in the documented order.
9. Round once at defined boundaries using currency-specific rules.
10. Persist immutable quote and explanation.

Do not perform remote calls inside individual rule evaluation. Fetch required facts once with deadlines or include them in a signed context token.

## 5. Fairness and consistency

“Fairness” requires a precise policy, not a slogan.

Technical controls:

- Explicit, reviewed attributes allowed in pricing.
- Deterministic rules and versioned inputs.
- Partner-specific contract terms modeled openly, not hidden in code branches.
- Protected attributes excluded unless legally required and approved.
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

- Token bucket for daily/second quotas.
- Concurrency/bulkhead limit.
- Reserved capacity for booking revalidation, which is more valuable than speculative search.
- Deadline-aware queue; discard work whose result can no longer be used.
- Cost ledger and alerts.

If quota is nearly exhausted:

- Reduce low-value exploratory calls.
- Serve cache with age/completeness metadata.
- Preserve capacity for bookings/high-value markets.
- Never accidentally exceed a contractual rate because several pods have independent local counters; use coordinated allocation or preallocated quota slices.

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

Store both raw components and a normalized comparison total. Never compare a nonrefundable room-only rate with a refundable breakfast-included rate as if identical.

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
    AlertEval --> Notify[(Notification Queue)]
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

price_alert(
  alert_id, user_id, product_id, variant_key,
  threshold_minor, currency, cooldown, status
)

alert_delivery(
  alert_id, qualifying_observation_id, channel, status
)
```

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
- Relational/strong KV store for user alerts and current state.
- Search index for product discovery, not authoritative prices.

Partition history by date and hash/listing or product. Index current offers by `(product_id, variant_key, normalized_total)`.

## 7. Alert evaluation

When a new current observation arrives:

1. Find active alerts for the canonical product/variant.
2. Convert using the alert's pinned or current FX policy.
3. Verify comparable terms and availability.
4. Detect threshold crossing, not merely “still below.”
5. Create a unique delivery on `(alert_id, qualifying_observation_id)`.
6. Send asynchronously with retry/DLQ.

Noise controls:

- Cooldown.
- Require a meaningful percentage/absolute drop.
- Suppress an identical price.
- Notify only after availability confirmation if false positives are costly.
- Explain age, vendor, terms, and currency.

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

