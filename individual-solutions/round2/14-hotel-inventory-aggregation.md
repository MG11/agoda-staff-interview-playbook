# Hotel Inventory Aggregation

> **Source:** [LeetCode — Agoda Senior Software Engineer Interview Experience](https://leetcode.com/discuss/interview-experience/6859065) — browser-verified June 19, 2025 platform-round report combining internal inventory with external hotel providers.

## What was asked

Design a scalable, fault-tolerant hotel inventory lookup that combines internal Agoda data with external provider data. Clarify whether you are only aggregating availability or also managing authoritative inventory: those are different responsibilities.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#14-hotel-inventory-aggregation); [original-source index](../../sources.md#round-2). This was a Senior platform-round prompt; that report's Round 3 was culture fit. Vendor counts, refresh intervals, and owned-inventory reservation mechanisms below are practice extensions.

## 1. Clarifying questions

- Internal inventory owner versus external providers?
- Search availability only, or authoritative reservation/allotment management?
- Property/room identity quality and rate-plan semantics?
- Freshness, provider count, traffic, and geography?
- Overbooking policy and provider hold/idempotency support?

## 2. Functional requirements

- Combine internal and provider hotel offers.
- Ingest pushed ARI (availability, rates, inventory) and restrictions (stop-sell, `MinLOS`/`MaxLOS`, `CTA`/`CTD`) from channel managers/PMS.
- Normalize property, room type, occupancy, meal, cancellation, tax/fee, and currency.
- Search date range/guests/filters.
- Deduplicate comparable offers while preserving provenance.
- Revalidate/hold/book/cancel selected inventory.

## 3. Nonfunctional requirements

- Search low latency and partial availability.
- No oversell of owned inventory beyond explicit policy.
- Provider failures isolated.
- Multi-night booking all-or-none for owned inventory.
- Freshness, provenance, and reconciliation visible.

## 4. Capacity

Assume 1 million properties, 20 room/rate combinations, 365 days:

```text
7.3 billion logical property-room-date cells before sparsity/compression
```

Store only active sellable horizons/combinations and partition by property group/date. Search QPS/fan-out drives cache/index.

## 5. Entities

```text
property, room_type, rate_plan, provider_listing,
inventory_day, allotment, normalized_offer,
search_snapshot, hold, booking
```

Owned `inventory_day`:

```text
(property_id, room_type_id, stay_date,
 physical_capacity, approved_overbooking_buffer,
 sellable_capacity, held, sold, version)
```

Rates and restrictions per rate plan and date:

```text
rate_day(property_id, room_type_id, rate_plan_id, stay_date, occupancy,
         amount_minor, currency, stop_sell, min_los, max_los, cta, ctd,
         source_ts, version)
```

A stay from check-in `d` for `N` nights is sellable only if every night `d … d+N−1` has `stop_sell = false` and enough remaining capacity, `cta = false` on `d`, `ctd = false` on check-out `d+N`, and `min_los ≤ N ≤ max_los`, read on the arrival date (arrival-based) or as the strictest value across the nights (stay-through), per partner semantics.

## 6. API

```http
POST /v1/hotel-searches
GET  /v1/hotel-searches/{id}/results?cursor=...
POST /v1/hotel-bookings  # Idempotency-Key
GET  /v1/hotel-bookings/{id}
```

Search response exposes provider, terms, total price, and observed age. Booking references server-owned offer.

## 7. Database/indexes

- Search index/document store for denormalized property/offer discovery.
- Relational inventory store for owned capacity and multi-night transactions.
- Provider result/cache store for external offers.
- Inventory primary `(property_id, room_type_id, stay_date)`.
- Availability/search indexes by destination/geospatial/property attributes.

## 8. Architecture

```mermaid
flowchart LR
    CM["Channel Managers / PMS (ARI push)"] --> ARI["ARI Ingest (OpenTravel)"]
    ARI --> Internal
    Internal[(Internal Inventory)] --> Normalize
    Providers[External Providers] --> Connectors
    Connectors --> Normalize[Normalize / Property Match]
    Normalize --> Index[(Search Index / Cache)]
    Client --> Search[Hotel Search API]
    Search --> Index
    Client --> Booking[Booking Workflow]
    Booking --> Internal
    Booking --> Connectors
    Booking --> BDB[(Booking DB + Outbox)]
```

## 9. Components

- Property/entity resolver maps provider IDs to canonical property/room products.
- Normalizer preserves materially different terms.
- Search index serves range/guest/filter queries.
- Owned inventory service enforces capacity.
- Provider adapters revalidate and reconcile external bookings.
- ARI ingest: channel managers/PMS push OpenTravel `OTA_HotelAvailNotifRQ` (availability counts, stop-sell, `MinLOS`/`MaxLOS`, `CTA`/`CTD`) and `OTA_HotelRateAmountNotifRQ` (rates per room, rate plan, date range, and occupancy); field usage varies by partner (some send counts in `OTA_HotelInvCountNotifRQ`), so confirm it in certification. Acknowledge only after a durable write; apply idempotently per `(property, room, rate plan, date)` by source timestamp/version so an older message never overwrites a newer one; a periodic full sync repairs lost messages.
- Stop-sell or restriction changes invalidate affected search keys at once; booking still revalidates every night.
- Rate parity monitor compares the same comparable offer (room, rate plan, occupancy, meal, cancellation, total with taxes/fees) across channels and flags gaps to Partner management rather than auto-repricing; parity clauses are contract- and jurisdiction-specific, owned by Partner management with Legal.
- Cancellation normalizer converts provider text/codes into ordered windows `{deadline_utc, penalty NONE|NIGHTS|PERCENT|AMOUNT, value}` computed from property-local time (DST-aware), classifies `NON_REFUNDABLE | FREE_UNTIL | PARTIAL` for filters and dedup, keeps the raw text, and snapshots the policy onto the booking after revalidation.

## 10. Booking flow

```mermaid
sequenceDiagram
    participant C as Client
    participant B as Booking
    participant I as Inventory/Provider
    participant P as Payment
    C->>B: Book selected offer
    B->>I: Revalidate all stay nights/terms
    I-->>B: Hold
    B->>P: Authorize
    B->>I: Confirm
    B-->>C: Confirmed or Processing
```

For owned inventory, lock all stay-date rows in ascending order, re-check stop-sell/`MinLOS`/`CTA`/`CTD` in the same transaction, and increment held all-or-none.

## 11. Scaling and partitioning

- Search stateless/cache/index horizontally.
- Colocate all stay nights for one property/property-group shard.
- Date can be a local partition, not an independent distributed shard key.
- Hot destination/property cache and dedicated shard if needed.
- Provider connector bulkheads.

## 12. Cache and queues

- Cache normalized search snapshots with fixed freshness metadata.
- Event-driven ARI/internal inventory updates, including stop-sell and restriction changes, invalidate/version affected keys.
- Queue provider ingestion and long refresh.
- Search cache never guarantees bookability; booking revalidates.

## 13. Failures

- Provider down: partial/stale age-labeled results.
- Duplicate property match: confidence/provenance and correction.
- Cache shows room but booking fails: explicit sold-out/reprice.
- Payment succeeds/provider unknown: processing, status lookup, refund if absent.
- Owned hold expiry: fenced release and idempotent workflow.
- Out-of-order or lost ARI: per-key source timestamp/version rejects stale updates; gap alerts plus periodic full sync repair drift; booking revalidation is the safety net.

## 14. Consistency/availability

- Search is eventual and highly available.
- Owned inventory uses strong local transactions.
- External provider inventory remains supplier-authoritative.
- Do not sum capacities across channels unless proven independent; they may expose the same pool.
- RPO/RTO: bookings, holds, and owned inventory need RPO ≈ 0 (synchronous/quorum replication) and RTO in minutes; ARI is replicated durably too (a lost stop-sell can oversell) and repaired by partner full sync; search index and caches are rebuildable (RTO = warm-up).

## 15. Trade-offs

Unified search projection improves UX but cannot create one authoritative inventory across providers. Overbooking is an explicit versioned business buffer:

```text
sellable_capacity = physical_capacity + approved_overbooking_buffer
```

## Testing/metrics

Multi-night all-or-none races, hold expiry/payment race, provider timeout, property match errors, stale cache, overbooking invariant, partition hot spot, out-of-order ARI, stop-sell propagation, `MinLOS`/`CTA`/`CTD` boundaries, cancellation deadlines across DST, and reconciliation. Measure search p99, freshness/coverage, ARI apply lag, parity gaps, provider error, booking reprice/sold-out, owned inventory conflicts, unknown booking age, and oversell/divergence.

**Migration/rollback:** move a partner from pull to ARI push by dual-running both, comparing pushed state with pulled availability, cutting over per partner behind a flag, and keeping pull as the rollback path.

## Follow-ups

**Availability for five nights?** Every night open (no stop-sell) with capacity, taking the minimum remaining across nights; `CTA` clear on check-in, `CTD` clear on check-out, and five nights within `MinLOS`/`MaxLOS`.\
**Can capacities be summed?** Only independent pools; otherwise preserve offers/provenance.  
**How avoid distributed transaction across dates?** Colocate property horizon rows.

**Interviewer checkpoint:** After clarifying inventory ownership, pause: "Do hotels push ARI to us through channel managers with allotments we must enforce, or do we pull free-sale availability from providers? That decides whether we own capacity and restrictions or only cache them."

## Spoken close

> I unify internal and external offers only in the read/search layer, preserving provenance and terms. Owned property-day inventory is strongly transacted and colocated across stay nights; provider inventory is revalidated through adapters. Cached search remains fast and partial, while booking uses holds, idempotency, payment compensation, and reconciliation.

