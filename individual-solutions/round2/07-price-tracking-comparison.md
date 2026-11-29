# Price Tracking and Comparison

> **Source:** [Hello Interview — Design a Price Tracking and Comparison Platform](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda) — browser-verified prompt associated with Agoda, Meta, and Expedia; no polling frequency or scale was stated.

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
price_alert, alert_delivery
```

Store source amount/currency and normalized comparable total separately.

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
- Partition history by date plus listing/product hash.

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

## 9. Components

- Scheduler refreshes by volatility/popularity/expiry.
- Entity resolver matches GTIN/UPC or normalized attributes with confidence.
- Current projector ignores older late events.
- Alert evaluator detects a threshold crossing, not merely “still below.”
- Notification service deduplicates and retries.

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
    A->>A: Compare active thresholds/cooldown
    A->>Q: Unique qualifying alert event
```

## 11. Scaling and partitioning

- Partition tasks by vendor/listing.
- Partition history by time and hash.
- Keep current offer keyed by canonical product/variant/vendor.
- Large products/categories may receive dedicated partitions.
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
- Alert state/delivery identity is strongly consistent enough to prevent duplicates.
- History favors availability; corrections append rather than rewrite audit silently.
- FX uses pinned version/policy.

## 15. Trade-offs

Frequent polling improves freshness but raises vendor cost/rate-limit risk. Adaptive refresh and push feeds are preferred. Exact entity matching may reduce coverage; probabilistic matching requires confidence, review, and reversible remapping.

## Testing/metrics

Test duplicate/late observations, variant mismatches, vendor outage, FX failure, threshold crossing, cooldown, notification retry, and history rebuild. Measure freshness/coverage, fetch cost/error/throttle, entity confidence, current/history divergence, alert false-positive rate, and delivery latency.

## Follow-ups

**How deduplicate observations?** Vendor source ID or hash of listing/version/time bucket.  
**What is a comparable price?** Same variant/terms with normalized tax/shipping/fees and currency.  
**How avoid noisy alerts?** Threshold crossing, meaningful delta, cooldown, availability confirmation.

## Spoken close

> I preserve raw vendor evidence, normalize it into versioned comparable observations, maintain a low-latency current projection and tiered history, and evaluate idempotent threshold-crossing alerts asynchronously. Freshness and terms remain visible so missing or stale data never masquerades as a price change.

