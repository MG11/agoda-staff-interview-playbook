# E-commerce Product Information Collector for 100+ Vendors

> **Source:** [Hello Interview — Design an E-commerce Product Information Collector](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda) — browser-verified Agoda-associated prompt specifying 100+ vendors and hourly expiry.

## What was asked

Given a product ID, fetch and aggregate product information from 100+ vendors. The collected data expires every hour. Explain how to retrieve and serve that information reliably across many vendors.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#10-product-data-aggregator); [original-source index](../../sources.md#round-2). The vendor count and hourly expiry are stated. Scheduled ingestion, entity matching, storage choices, and traffic estimates below are proposed design decisions.

## Beginner guide: Lin opens one product, not 100 vendor connections

Lin requests headphones P10. More than 100 vendors may describe P10 with different IDs,
names, colors, prices, and update times. Lin should receive an already prepared comparison,
not wait for every vendor to answer live.

**Actors:** Lin/client, Product API, scheduler, connector workers, vendor sources,
normalizer/entity resolver, projection/index consumers, and connector owners.
**Scope:** collect product data from 100+ vendors and serve it with hourly expiry.
**Excluded:** checkout, storing payment data, and assuming unrestricted scraping access.
The source specifies the count/expiry, not an initial HLD, feed format, listing volume, or refresh algorithm.
Scheduled collection, matching rules, stored history, and costs below are proposed choices.
Clarify whether hourly expiry forbids all stale serving or permits explicitly labeled fallback.

**Simple goal:** one trustworthy product comparison whose sources and age are visible.
Read the explained risks and section 8 walkthrough; then data identity/validators and fetch policy.
Capacity/cost examples show why feed/bulk access can be necessary, not just a faster implementation.

| Term | Meaning for P10 |
| --- | --- |
| GTIN/UPC / variant | Global product identifier / exact color/model/bundle |
| Entity resolution / confidence | Match vendor listing to P10 / certainty of that match |
| Raw payload / projection | Original vendor response / normalized current serving copy |
| ETag / conditional GET / `304` | Source validator / check if changed / unchanged response without a body |
| `fresh_until` / `last_verified_at` | Validity boundary / time source successfully verified unchanged or new data |
| Politeness / robots.txt | Bounded permitted source access / crawler access rules |
| Stream / DLQ | Retained observation transport / quarantine for unprocessable data |
| Replay / connector version | Reprocess saved evidence / exact parser/protocol implementation identity |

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

## Explained issues: collection is a pipeline, not a giant live request

### User-time fan-out inherits 100+ failure opportunities

**Meaning:** fetching every vendor during Lin's GET couples response time to external systems.
**Example:** one slow retailer holds an otherwise useful headphone comparison open.
**Impact:** tail latency, per-read costs, and overloaded connector pools.
**Fix:** scheduled/demand-aware ingestion into a current projection;
use bounded refresh requests for missing/stale coverage rather than unrestricted live fan-out.
**Trade-off:** prepared data has lag and needs age/coverage labels; a hard hourly contract may
require rejecting expired entries while refresh continues.

### An hourly timer can create an hourly outage

**Meaning:** aligned expiry makes millions of listings due at once.
**Example:** every vendor/listing refreshes at 11:00 and exhausts source quotas.
**Impact:** backlog makes the very one-hour freshness target impossible.
**Fix:** spread refresh-ahead scheduling, coalesce duplicate tasks, prioritize demand,
and certify feed/bulk capacity where per-host limits cannot cover the listing count.
**Trade-off:** some long-tail refresh goals may need renegotiation; jitter must not extend
the fixed business validity boundary.

### An unchanged response saves bandwidth, not necessarily a paid call

**Meaning:** conditional GET avoids transferring/reparsing unchanged content.
**Example:** vendor returns `304` for P10's stored ETag but still bills/rate-counts the request.
**Impact:** treating `304` as free understates cost and host load.
**Fix:** preserve validators, update verification/freshness on valid `304`, and separately
account for vendor-specific fees and politeness budgets.
**Trade-off:** validators require correct listing/context binding; without them a payload hash
can skip projection writes but cannot avoid fetching the body.

### Similar names do not prove identical variants

**Meaning:** entity matching can confuse model, size, color, or bundle.
**Example:** "P10 Wireless" refers to black headphones in one shop and refurbished white ones in another.
**Impact:** wrong comparisons, inconsistent history, and incorrect source ranking.
**Fix:** use global IDs where available, normalize exact attributes/condition,
retain confidence/match version/provenance, and make remapping reversible.
**Trade-off:** uncertain listings reduce coverage until reviewed; do not silently merge them.

### Parser repair needs original evidence

**Meaning:** normalized output alone may not retain enough information to fix extraction.
**Example:** a vendor changes its schema and every price becomes null.
**Impact:** refetching all historical listings is costly and cannot reconstruct past responses.
**Fix:** save secure immutable raw payloads with connector/source identity,
quarantine parser failures, version the fix, and replay recorded data.
**Trade-off:** raw retention costs storage and may include sensitive fields;
use approved access/retention/redaction rather than retaining everything forever.

### Fetch access and stale ordering are correctness concerns

**Meaning:** source permission and observation order must survive retries/outages.
**Example:** robots.txt becomes unreachable, or an older queued response arrives after a newer one.
**Impact:** unauthorized page fetching or regression of current offers.
**Fix:** prefer licensed APIs/feeds; apply documented robots/terms policy for pages,
backoff with source limits, and conditionally accept newer versions into current.
**Trade-off:** a failed access check may stop refresh and expose staleness;
history can preserve old observations without making them current.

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

### Architecture walkthrough: collection path and read path

The HLD is conceptual, not a mandated infrastructure layout.
Solid arrows along scheduler/stream stages represent asynchronous preparation,
while Product API → Current/Search Index represents synchronous reads of prepared data.

| Component / arrow | Responsibility |
| --- | --- |
| Scheduler → Fetch Tasks | Decide listing refresh timing from expiry, popularity, volatility, and quotas |
| Tasks → Connector Pools | Consume bounded vendor/listing work with per-host/vendor policy |
| Connectors → 100+ Vendors | Execute feed/API/permitted page requests and conditional verification |
| Connectors → Raw Payload Store | Persist original response/reference and source/connector metadata |
| Raw → Normalize/Entity Resolve | Parse schema, currency/terms, and exact product/variant identity |
| Normalize → Observation Stream | Publish versioned normalized observations for downstream consumers |
| Stream → Current Projection | Apply only eligible newer observations into the serving model |
| Stream → History/Analytics | Preserve audit/trends and collection quality/cost signals |
| Product API → Current Projection | Retrieve already aggregated P10 details/offers with source age/confidence |
| Product API → Search Index | Discover products/attributes; index is derived, not source truth |

The diagram does not draw the stream-to-index updater or a hot cache:
indexing is a derived consumer responsibility, and optional caches must preserve projection freshness.
Vendor data owns source content; raw storage is replay evidence;
canonical identity/config stores own mapping decisions, and current/index are rebuildable views.

**Happy path:**

1. Scheduler chooses P10's vendor listing before its freshness boundary.
2. A task claims bounded permitted source capacity and carries listing/connector identity.
3. Connector sends validators if available; a new body is saved to raw storage,
   while a valid `304` records successful verification without reparsing.
4. Normalizer emits typed facts and match/version metadata for new/changed content.
5. Stream consumers idempotently update current/history and the discovery index.
6. Lin's GET reads current data and returns provenance, age, variant, and confidence.
7. A demand refresh signal can prioritize missing coverage without turning GET into 100-way fetch.

**Update/expiry:** `304` verification refreshes the verified listing boundary;
merely rebuilding an aggregate or search index does not make its underlying observations new.
New vendor bodies create new normalized versions. Expired entries are labeled/withheld according
to clarified policy; a queue delay cannot silently extend validity.

**Failure recovery:** durable raw save plus normalization work needs a recoverable handoff
(recorded job/reference, event intent, or periodic scan), not an unprotected "save then notify".
Duplicate tasks/events use source identity/version; current rejects stale arrivals.
Parser failure quarantines the raw reference; fixed versions replay it without extra vendor calls.
Backlog prioritizes hot products and reports age; unreachable source access checks stop disallowed page work.

**Trade-offs:** raw/history and independent projections add storage/consumer lag but enable replay
and low-latency reads during vendor outages. Collection feasibility depends on licensed
feed capacity and source policy; more workers cannot solve a host's contractual limit.
Checkout, if added elsewhere, must revalidate prices/inventory rather than treat P10's projection as stock truth.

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

## Learning resources

Question evidence: [original prompt](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda)
and [specific audit](../../14-browser-source-audit.md#10-product-data-aggregator).
**Technical learning, not question evidence:**

- [RFC 9110 conditional requests](https://www.rfc-editor.org/rfc/rfc9110#section-13.1.3): learn validator precedence and unchanged-content verification.
- [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309): learn robots caching, unavailable versus unreachable handling, and crawler access limits.
- [Kafka consumer configuration](https://kafka.apache.org/documentation/#consumerconfigs_isolation.level): understand observation consumer visibility and replay boundaries.
- [Transactional Outbox](https://microservices.io/patterns/data/transactional-outbox.html): learn the durable-handoff idea needed between saved work and event publication.

## Spoken close

> With 100+ vendors I move collection off the user path. A quota-aware scheduler drives connector pools into immutable raw storage; versioned normalization/entity resolution builds current and historical projections. The API serves low-latency age-labeled data while outages, parser fixes, and reprocessing remain isolated and replayable.

