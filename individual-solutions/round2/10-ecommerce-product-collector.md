# E-commerce Product Information Collector for 100+ Vendors

> **Source:** [Hello Interview — Design an E-commerce Product Information Collector](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda) — browser-verified Agoda-associated prompt specifying 100+ vendors and hourly expiry.

## 1. Clarifying questions

- Product identifier quality: GTIN/UPC/ISBN or merchant-specific?
- Required fields, price/inventory freshness, and hourly-expiry meaning?
- Vendor feed, bulk API, webhook, or scrape-like pull?
- Volume of products/vendors and request quotas/cost?
- Is user-time fan-out allowed? Prefer no for 100+ vendors.

## 2. Functional requirements

- Fetch product/offer data from 100+ vendors.
- Preserve raw payload and normalize schema.
- Resolve vendor listings to canonical product/variant.
- Serve current aggregate and source freshness.
- Refresh hourly/adaptively and recover from vendor/parser failure.

## 3. Nonfunctional requirements

- High ingestion throughput and bounded vendor calls.
- No one vendor blocks others.
- Idempotent replay/reprocessing.
- Product API low latency and available during vendor outage.
- Data provenance, security, and quality observability.

## 4. Capacity

Assume 10 million tracked listings refreshed hourly:

```text
240 million fetch/update opportunities/day
≈ 2,778/sec average, much higher at synchronized expiry
```

Jitter/schedule work continuously; do not issue an hourly thundering herd.

## 5. Entities

```text
canonical_product, variant, vendor_listing,
fetch_task, raw_payload, normalized_observation,
current_offer, entity_match, connector_version
```

## 6. API

```http
GET /v1/products/{product_id}
GET /v1/products/{product_id}/offers?cursor=...
POST /internal/v1/refresh-requests
```

Return vendor/source, observed age, match confidence, normalized fields, and stale state.

## 7. Storage and indexes

- Object store for raw payloads.
- Wide-column/document store for observations/current vendor offers.
- Relational store for connector/vendor config and high-confidence product identity.
- Search index for discovery.
- Index `(product_id, variant_key, normalized_price)`, `(vendor_id, next_refresh_at)`, and source identity for dedup.

## 8. Architecture

```mermaid
flowchart LR
    Scheduler --> Queue[(Fetch Tasks)]
    Queue --> Connectors[Vendor Connector Pools]
    Connectors --> Vendors[100+ Vendors]
    Connectors --> Raw[(Raw Payload Store)]
    Raw --> Normalize[Normalize / Entity Resolve]
    Normalize --> Stream[(Observation Stream)]
    Stream --> Current[(Current Projection)]
    Stream --> History[(History / Analytics)]
    API[Product API] --> Current
    API --> Search[(Search Index)]
```

## 9. Components

- Scheduler chooses refresh by expiry, popularity, volatility, and quota.
- Connector strategy owns auth/protocol/error mapping.
- Raw store enables parser reprocessing.
- Normalizer versions schema/entity logic.
- Current projector applies newer event only.

## 10. Ingestion flow

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant Q as Queue
    participant C as Connector
    participant R as Raw Store
    participant N as Normalizer
    participant P as Projection
    S->>Q: Vendor/listing task
    Q->>C: Deliver under quota
    C->>R: Persist raw response
    R->>N: Normalize/version
    N->>P: Idempotent observation
```

## 11. Scaling and partitioning

- Partition fetch tasks by vendor/listing hash.
- Dedicated pools for fragile/high-volume vendors.
- Partition observations by product/listing and time.
- Hot products cached; cold products refreshed near expiry/on demand.
- Backfill/reprocess from raw store independently.

## 12. Caching and queues

- Product API uses current projection/cache, never 100-way live fan-out.
- Fixed `fresh_until`; jitter refresh scheduling.
- Queue priorities for user-demand refresh versus background.
- DLQ malformed schema with raw reference and connector owner.
- Coalesce refresh requests for same listing.

## 13. Failures

- Vendor outage: retain stale age-labeled projection and backoff.
- Parser break: quarantine, version fix, replay raw payload.
- Duplicate fetch/event: source identity/version dedup.
- Queue backlog: expose freshness, prioritize hot products.
- Bad entity match: reversible match version and manual review.

## 14. Consistency/availability

- Product view is eventually consistent and remains available during vendor outage.
- Current projection rejects older late events.
- Source/raw data immutable for audit.
- A checkout/booking system must revalidate inventory/price where necessary.

## 15. Trade-offs

Frequent polling improves freshness but costs quota. Entity resolution increases coverage but can merge wrong products. Prefer deterministic identifiers first, confidence thresholds, provenance, and adaptive refresh.

## Testing/metrics

Connector contract/schema fixtures, rate limits, duplicate/reordered observation, parser replay, match confidence, cache loss, queue recovery, and stale policy. Measure freshness/coverage, fetch cost/error/throttle, parser failure, match confidence, projection lag, API p99, and reprocessing backlog.

## Follow-ups

**Why store raw?** Audit, parser repair, normalization reprocessing.  
**How avoid hourly spike?** Jittered/adaptive schedule and queues.  
**How identify same product?** Global ID first; normalized brand/model/variant with confidence otherwise.

## Spoken close

> With 100+ vendors I move collection off the user path. A quota-aware scheduler drives connector pools into immutable raw storage; versioned normalization/entity resolution builds current and historical projections. The API serves low-latency age-labeled data while outages, parser fixes, and reprocessing remain isolated and replayable.

