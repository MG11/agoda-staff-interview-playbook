# E-commerce Product Information Collector for 100+ Vendors

> **Source:** [Hello Interview — Design an E-commerce Product Information Collector](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda) — browser-verified Agoda-associated prompt specifying 100+ vendors and hourly expiry.

## What was asked

Given a product ID, fetch and aggregate product information from 100+ vendors. The collected data expires every hour. Explain how to retrieve and serve that information reliably across many vendors.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#10-product-data-aggregator); [original-source index](../../sources.md#round-2). The vendor count and hourly expiry are stated. Scheduled ingestion, entity matching, storage choices, and traffic estimates below are proposed design decisions.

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
ingress at 5–20 KB/fetch ≈ 1.2–4.8 TB/day ≈ 14–56 MB/s
if 80% return 304 Not Modified (illustrative) → body ingress ≈ 0.24–0.96 TB/day
```

Jitter/schedule work continuously; do not issue an hourly thundering herd.

Cost (illustrative assumptions, not vendor prices):

```text
paid vendor API at $0.0001/call: 240M × $0.0001 ≈ $24k/day ≈ $720k/month
raw payloads kept 30 days (no 304 savings): 36–144 TB × $20/TB-month ≈ $0.7k–2.9k/month (before compression)
```

Call fees dominate storage, so adaptive refresh (fewer calls) is the main lever; a `304` saves bandwidth and parsing, but billing and rate-limit treatment are vendor-specific, and it still spends per-host politeness budget. Politeness bounds feasibility: at 10 req/s per host (illustrative), one host allows ≈ 36k fetches/hour, so an hourly refresh of a 1M-listing vendor (≈ 278 req/s) needs its feed/bulk API or tiered refresh (hot listings hourly, long tail slower).

## 5. Entities

```text
canonical_product, variant, vendor_listing,
fetch_task, raw_payload, normalized_observation,
current_offer, entity_match, connector_version
```

`vendor_listing` keeps validators `etag` and `last_modified` plus `last_verified_at` and `next_refresh_at`; each vendor host keeps its access mode (feed/API/page), politeness limits, and cached robots.txt with `fetched_at`.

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
- Crawl policy (P1, checked before any page fetch): prefer the vendor's licensed feed/bulk API; otherwise obey robots.txt (RFC 9309: re-fetch the cached file at least every 24 hours; 5xx/unreachable → assume complete disallow; 4xx → no robots rules, but terms still apply) and the vendor's terms of service after legal review. Use an identifiable User-Agent with contact details, per-host concurrency and rate limits that adapt to latency/errors, and back off on `429`/`503` honoring `Retry-After`.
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
- Conditional GET: send `If-None-Match` with the stored `ETag` (takes precedence, RFC 9110 §13.1.3) and/or `If-Modified-Since` with the stored `Last-Modified`; a `304 Not Modified` advances `last_verified_at` and `fresh_until` without re-parsing. Without validators, hash the normalized payload to skip unchanged writes.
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
- RPO/RTO: no money data here. Raw payloads are the replay source (replicated object store; lost recent fetches are re-fetched); projections, search index, and caches are rebuildable, so RTO = replay/warm-up time.

## 15. Trade-offs

Frequent polling improves freshness but costs quota. Entity resolution increases coverage but can merge wrong products. Prefer deterministic identifiers first, confidence thresholds, provenance, and adaptive refresh.

## Testing/metrics

Connector contract/schema fixtures, rate limits, robots.txt rules and unreachable/5xx handling, conditional GET `304`, per-host politeness under backoff, duplicate/reordered observation, parser replay, match confidence, cache loss, queue recovery, and stale policy. Measure freshness/coverage, fetch cost/error/throttle, `304` ratio, parser failure, match confidence, projection lag, API p99, and reprocessing backlog.

**Migration/rollback:** run a new connector/normalizer version in shadow on recorded raw payloads (no extra vendor calls), diff normalized output, canary per vendor, and roll back by pinning the previous `connector_version`; rebuild projections from raw.

## Follow-ups

**Why store raw?** Audit, parser repair, normalization reprocessing.  
**How avoid hourly spike?** Jittered/adaptive schedule and queues.  
**How identify same product?** Global ID first; normalized brand/model/variant with confidence otherwise.

**Interviewer checkpoint:** Before the fetch design, pause: "Do vendors give us licensed feeds or APIs, or must we fetch public pages under robots.txt and their terms, and does hourly expiry mean no listing is ever served older than one hour?"

## Spoken close

> With 100+ vendors I move collection off the user path. A quota-aware scheduler drives connector pools into immutable raw storage; versioned normalization/entity resolution builds current and historical projections. The API serves low-latency age-labeled data while outages, parser fixes, and reprocessing remain isolated and replayable.

