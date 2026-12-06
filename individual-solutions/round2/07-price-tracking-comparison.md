# Price Tracking and Comparison

> **Source:** [Hello Interview — Design a Price Tracking and Comparison Platform](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda) — browser-verified prompt associated with Agoda, Meta, and Expedia; no polling frequency or scale was stated.

## What was asked

Track product prices across retailers over time, show historical trends, and alert users when prices drop. Unlike a current-price aggregator, this system must preserve price history and detect changes.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#7-price-tracking); [original-source index](../../sources.md#round-2). Polling frequency, product/user counts, and exact alert semantics were not stated; the solution chooses them as practice assumptions.

## Beginner guide: Dev wants an alert for one exact camera

Dev tracks a black 128-GB camera bundle and asks for an alert below 500 USD including
mandatory shipping/fees. Shop A drops its comparable total to 480; Shop B lists a
different bundle at 450. The platform must not treat Shop B's product as the same item.

**Actors:** Dev, retailer sources, scheduler/connector workers, entity resolver,
current/history stores, alert evaluator, and notification delivery provider.
**Scope:** collect comparable prices over time, show history, and deliver meaningful alerts.
**Excluded:** retailer checkout, guaranteed purchase inventory, and a mandated polling interval.
The source specifies history/drop alerts, not an initial design or scale.
Hourly refresh, 10M listings, hysteresis percentages, and storage choices below are practice assumptions.

**Simple goal:** preserve what was observed and notify Dev once for a real comparable drop.
Read the explained risks and section 8 walkthrough; then the alert state/index model,
history storage, and failure tests. Do not confuse a current view with the historical evidence.

| Term | Meaning for Dev |
| --- | --- |
| Canonical product / variant | Shared product identity / exact model, size, color, bundle |
| Observation / provenance | A price seen at a time / retailer and source that produced it |
| Projection / late event | Derived current view / observation arriving after a newer one |
| Threshold crossing / hysteresis | Price enters Dev's alert range / buffer before re-arming |
| CAS / outbox | Atomic conditional alert transition / durable pending delivery |
| Trigger version / dedupe | Identity of one alert episode / suppress its duplicate processing |
| Time-series / aggregate | Dated observations / coarser summary for chart reads |
| Politeness / DLQ | Respect source access/load limits / quarantine for broken payloads |

## 1. Clarifying questions

- Product types: retail products, hotels, flights, or generic?
- Price definition includes tax/shipping/fees/membership?
- Number of vendors/listings and refresh SLA?
- Alert threshold semantics and notification channels?
- Historical retention and chart granularity?

## 2. Functional requirements

- Ingest prices from many vendors.
- Resolve vendor listings to canonical product/variant/terms.
- Show current comparable offers and history.
- Create price-drop alerts.
- Handle unavailable/stale/malformed data and corrections.

## 3. Nonfunctional requirements

- High-write ingestion and low-latency current reads.
- No false alert from duplicate/late/stale observations.
- Preserve raw provenance and normalization version.
- Cost-aware adaptive refresh.
- Multi-tenant privacy and notification reliability.

## 4. Capacity

At 10 million tracked listings refreshed hourly:

```text
240 million observations/day
at 150 bytes logical ≈ 36 GB/day before indexes/replication
```

Use tiered storage and aggregates; do not keep every point in an OLTP database forever.

## 5. Entities

```text
canonical_product, product_variant, vendor_listing,
price_observation, current_offer, price_aggregate,
alert, alert_deliveries
```

Store source amount/currency and normalized comparable total separately.

```text
alert(alert_id, user_id, product_id, threshold_minor, currency,
      state ARMED|TRIGGERED, trigger_version)
alert_deliveries(alert_id, trigger_version, price_minor, status)
  UNIQUE(alert_id, trigger_version)   -- outbox; delivery dedupe key
```

## 6. API

```http
GET  /v1/products/{id}/offers
GET  /v1/products/{id}/price-history?from=&to=&granularity=
POST /v1/price-alerts
GET  /v1/price-alerts/{id}
DELETE /v1/price-alerts/{id}
```

Response includes terms, availability, observed age, source, and normalization/FX version.

## 7. Database and indexes

- Relational/strong KV for alerts/current state.
- Wide-column/time-series store for recent observations.
- Object storage/columnar files for long history.
- Search index for discovery only.
- Index current offers by `(product_id, variant_key, normalized_total)`.
- Alert-match index over ARMED alerts only: `(product_id, currency, threshold_minor)` (B-tree or per-product sorted set). A new best comparable price `p` (per currency) range-scans `threshold_minor >= p`, returning exactly the alerts it newly satisfies in O(log n + k). Triggering moves the entry to a mirror index keyed by re-arm level (threshold plus hysteresis), which a price rise range-scans (`rearm_level <= p`) to re-arm (`TRIGGERED→ARMED`).
- Partition history by date plus listing/product hash.

## Explained issues: a price drop must mean the same product became cheaper

### Wrong product matching produces a convincing false bargain

**Meaning:** price comparison requires equal variants and commercial terms.
**Example:** Shop B's 450 price is for a smaller camera bundle without shipping.
**Impact:** Dev receives a false drop alert and the historical graph joins unrelated products.
**Fix:** deterministic identifiers first, then normalized variant/terms with confidence;
retain provenance, matching version, and reversible remapping.
**Trade-off:** stricter matching reduces coverage; uncertain matches should be visibly separate
or reviewed, not silently merged to make a fuller comparison page.

### Late data belongs in history but may not belong in "current"

**Meaning:** arrival order differs from observation order.
**Example:** Shop A's 09:00 price 520 arrives after its 10:00 price 480.
**Impact:** blindly overwriting current creates a fake increase, re-arms Dev, then duplicates an alert.
**Fix:** append valid history while current projection conditionally accepts newer source
versions/times; dedupe repeat observations and define equal-time conflict handling.
**Trade-off:** old corrections still matter historically and require explicit corrected records;
do not discard all late data or let uncertain timestamps decide silently.

### Repeated "below threshold" is not repeated new value

**Meaning:** an alert episode is a state transition, not every observation below 500.
**Example:** 480 is observed every hour; a stateless evaluator sends Dev twenty-four messages.
**Impact:** notification spam and loss of trust.
**Fix:** CAS `ARMED→TRIGGERED` plus one delivery outbox row in the same transaction;
re-arm only after approved hysteresis/cooldown, with a new trigger version.
**Trade-off:** a later smaller drop may not notify until the chosen re-arm rule permits it;
define "every new low" separately if that is the product requirement.

### An ingestion error can become a mass-alert incident

**Meaning:** malformed/missing data is not a legitimate low or high price.
**Example:** a parser interprets an unavailable price as zero on a product with one million alerts.
**Impact:** a huge false notification wave and unusable history.
**Fix:** typed missing/unavailable states, anomaly bounds, confirmation refetch before
mass fan-out, connector kill switch, and quarantine with raw reference.
**Trade-off:** confirmation delays real alerts and spends fetch budget; prioritize it when blast radius is high.

### Alert triggering and delivery are different successes

**Meaning:** changing state does not ensure the message left the process.
**Example:** Dev's alert commits TRIGGERED, then the worker dies before enqueueing email.
**Impact:** permanently missed notification if no durable delivery record exists.
**Fix:** atomic trigger plus outbox, relay/retry, and provider-side dedupe where available.
**Trade-off:** exactly-once physical email is not guaranteed merely by queue dedupe;
an unknown provider send outcome still needs policy/reconciliation.

### More polling is not always feasible or allowed

**Meaning:** freshness competes with vendor cost, access terms, and host capacity.
**Example:** refreshing every listing hourly overloads a retailer's permitted rate.
**Impact:** throttling blocks even near-threshold products and breaks the freshness promise.
**Fix:** prefer official feeds/APIs, obey page access policy, prioritize volatility and ARMED demand,
and show observation age when backlog/outage occurs.
**Trade-off:** cold products may be less fresh; never present an assumed schedule as a source requirement.

## 8. Architecture

```mermaid
flowchart LR
    Scheduler --> Queue[(Fetch Tasks)]
    Queue --> Connectors[Vendor Connectors]
    Connectors --> Raw[(Raw Payloads)]
    Raw --> Normalize[Normalize / Entity Resolution]
    Normalize --> Stream[(Observation Stream)]
    Stream --> Current[(Current Offers)]
    Stream --> History[(History Store)]
    Stream --> Alert[Alert Evaluator]
    Alert --> Notify[(Notification Queue)]
    API --> Current
    API --> History
```

### Architecture walkthrough: one observation feeds three different consumers

This conceptual HLD is not a mandated deployment.
Fetch/normalization/projection/alert work is asynchronous relative to Dev reading the API.
The stream's arrows indicate data consumption, not one transaction spanning all stores.

| Component / arrow | Responsibility |
| --- | --- |
| Scheduler → Fetch Tasks | Decide permitted vendor/listing refresh work and priority |
| Tasks → Vendor Connectors | Execute bounded source access with vendor-specific auth/protocol/failure rules |
| Connectors → Raw Payloads | Keep immutable evidence for parser fixes and replay |
| Raw → Normalize/Entity Resolution | Extract amounts/terms and map to exact product/variant identities |
| Normalize → Observation Stream | Publish versioned observations with time, source, and logic version |
| Stream → Current Offers | Maintain latest comparable offers, rejecting older replacements |
| Stream → History Store | Preserve valid observations and correction records for trends |
| Stream → Alert Evaluator | Evaluate only qualifying current-price transitions, not every old arrival |
| Evaluator → Notification Queue | Relay atomic trigger/delivery outbox records for retryable delivery |
| API → Current / History | Read already-built current pages and dated/aggregated history |

Retailers own their actual offers. Raw observations/history preserve what the platform saw.
Current is derived; alert state/outbox are authoritative for Dev's notification episode.
The notification consumer/provider and user alert-write API are not drawn; they still require
ownership checks, durable delivery tracking, and user preferences.

**Happy path:**

1. Dev creates an owned alert for the exact variant, comparable currency, and 500 threshold.
2. Scheduler queues Shop A's listing; the connector fetches under its access budget.
3. Raw response is saved, then normalized into a versioned 480-total observation.
4. Current projection conditionally applies it; History retains the observation.
5. Alert evaluation considers the accepted current comparable best price,
   range-scans qualifying ARMED thresholds, and claims Dev's transition.
6. One transaction increments trigger version, changes state, and inserts the delivery outbox.
7. Relay sends to the queue; a consumer delivers with `(alert_id, trigger_version)` identity.
8. Dev reads current offers and history through the API without issuing retailer calls.

**Updates/cancellation:** a later price rise re-arms only under the chosen hysteresis/cooldown rule.
Deleting an alert must be authorized and stop future triggers; queued deliveries re-check the
applicable cancellation/preference policy. Already sent messages cannot be recalled.
Corrections append audit history and repair current/aggregates with version-aware replay.

**Failure recovery:** duplicate stream events do not duplicate trigger transitions/outbox rows.
Late observations remain in history but cannot overwrite current indiscriminately.
Queue outage accumulates durable pending deliveries; malformed prices are quarantined.
For a hot product, page qualifying alerts into bounded asynchronous batches and rate-limit channels.
Source outage leaves last observation visible as stale, not a fabricated price change.

**Trade-offs:** multiple projections improve read/alert performance but can lag independently.
A stream event is not proof current has accepted it: consumers must share equivalent version
eligibility or consume accepted-current changes. History storage/aggregation saves chart cost,
but preserve raw granularity where audit/correction policy requires it.
Physical notification delivery remains provider-dependent even with idempotent local triggering.

## 9. Components

- Scheduler priority grows with ARMED-alert count (more when a threshold is near the current price), observed volatility, and staleness versus refresh SLA, capped by per-host politeness and vendor quota.
- Entity resolver matches GTIN/UPC or normalized attributes with confidence.
- Current projector ignores older late events.
- Alert evaluator fires on a crossing, not merely “still below”: it range-scans the alert-match index, then in one transaction CASes `ARMED→TRIGGERED` (incrementing `trigger_version`) and inserts an `alert_deliveries` outbox row. Re-arm only after hysteresis (price rises 2–5% above the threshold) or a cooldown, so oscillating prices do not spam.
- Notification service dedupes on `(alert_id, trigger_version)` and retries.
- Fetch policy: prefer official APIs/affiliate feeds; for pages, obey robots.txt (RFC 9309) and each vendor's terms of service (legal review), with per-host politeness/rate limits, an identifiable User-Agent, and conditional GET (`ETag`/`If-None-Match`, `Last-Modified`/`If-Modified-Since`).

## 10. Observation and alert flow

```mermaid
sequenceDiagram
    participant V as Vendor
    participant N as Normalizer
    participant C as Current Store
    participant A as Alert Evaluator
    participant Q as Notification Queue
    V->>N: Raw listing response
    N->>C: Versioned observation
    N->>A: New current observation
    A->>A: Range-scan ARMED thresholds at or above price
    A->>A: Same txn CAS ARMED to TRIGGERED + outbox row
    A->>Q: Relay outbox, dedupe on (alert_id, trigger_version)
```

## 11. Scaling and partitioning

- Partition tasks by vendor/listing.
- Partition history by time and hash.
- Keep current offer keyed by canonical product/variant/vendor.
- Large products/categories may receive dedicated partitions.
- Hot product (e.g., 1M ARMED alerts): after a confirmation refetch, page the range scan into ~1,000-alert batches on a queue; each batch is one asynchronous CAS + outbox transaction, and delivery is rate-limited per channel/provider and per user.
- Precompute hourly/daily min/max/median/last for chart reads.

## 12. Caching and queues

- Cache current comparison pages briefly with versioned keys.
- Queue vendor fetch, normalization, and notifications.
- Retry typed transient errors; DLQ schema/parser failures with repair.
- Do not treat missing vendor response as price increase.

## 13. Failures

- Vendor outage: mark stale; preserve last observation.
- Parser break: anomaly detection, quarantine, connector kill switch.
- Late event: history accepts it; current state rejects older observed time/version.
- Extreme price: bounds and confirmation fetch before mass alert.
- Notification outage: durable queue and idempotent delivery.

## 14. Consistency and availability

- Current view is eventually consistent and age-labeled.
- Alert state is strongly consistent: the `ARMED→TRIGGERED` CAS plus `UNIQUE(alert_id, trigger_version)` make triggering and delivery idempotent.
- History favors availability; corrections append rather than rewrite audit silently.
- FX uses pinned version/policy.
- RPO/RTO: alerts and the delivery outbox need RPO ≈ 0 (synchronous/quorum replication) and RTO in minutes; current offers, aggregates, and caches are rebuildable from the observation stream and raw payloads.

## 15. Trade-offs

Frequent polling improves freshness but raises vendor cost/rate-limit risk. Adaptive refresh and push feeds are preferred. Exact entity matching may reduce coverage; probabilistic matching requires confidence, review, and reversible remapping.

## Testing/metrics

Test duplicate/late observations, variant mismatches, vendor outage, FX failure, threshold crossing, hysteresis/cooldown re-arm under oscillating prices, hot-product fan-out, robots.txt disallow, notification retry, and history rebuild. Measure freshness/coverage, fetch cost/error/throttle, entity confidence, current/history divergence, alert false-positive rate, and delivery latency.

## Follow-ups

**How deduplicate observations?** Vendor source ID or hash of listing/version/time bucket.  
**What is a comparable price?** Same variant/terms with normalized tax/shipping/fees and currency.  
**How avoid noisy alerts?** One `ARMED→TRIGGERED` transition per crossing, re-arm only after hysteresis (2–5% above threshold) or cooldown, meaningful delta, availability confirmation.

**Interviewer checkpoint:** After the alert model, pause: "Should an alert fire once per threshold crossing and re-arm only after the price recovers 2–5% above it, or notify on every new low?"

## Learning resources

Question evidence: [original prompt](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda)
and [specific audit](../../14-browser-source-audit.md#7-price-tracking).
**Technical learning, not question evidence:**

- [Transactional Outbox](https://microservices.io/patterns/data/transactional-outbox.html): learn atomic alert transition plus durable delivery intent.
- [PostgreSQL explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html): understand concurrent trigger/re-arm/cancellation coordination.
- [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309): understand robots access rules when permitted page fetching replaces official APIs.
- [Kafka consumer configuration](https://kafka.apache.org/documentation/#consumerconfigs_isolation.level): learn stream-consumer visibility; it does not make email delivery exactly once.

## Spoken close

> I preserve raw vendor evidence, normalize it into versioned comparable observations, maintain a low-latency current projection and tiered history, and evaluate idempotent threshold-crossing alerts asynchronously. Freshness and terms remain visible so missing or stale data never masquerades as a price change.

