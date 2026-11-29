# Hotel Inventory Aggregation

> **Source:** [LeetCode — Agoda Senior Software Engineer Interview Experience](https://leetcode.com/discuss/interview-experience/6859065) — browser-verified June 19, 2025 platform-round report combining internal inventory with external hotel providers.

## 1. Clarifying questions

- Internal inventory owner versus external providers?
- Search availability only, or authoritative reservation/allotment management?
- Property/room identity quality and rate-plan semantics?
- Freshness, provider count, traffic, and geography?
- Overbooking policy and provider hold/idempotency support?

## 2. Functional requirements

- Combine internal and provider hotel offers.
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

For owned inventory, lock all stay-date rows in ascending order and increment held all-or-none.

## 11. Scaling and partitioning

- Search stateless/cache/index horizontally.
- Colocate all stay nights for one property/property-group shard.
- Date can be a local partition, not an independent distributed shard key.
- Hot destination/property cache and dedicated shard if needed.
- Provider connector bulkheads.

## 12. Cache and queues

- Cache normalized search snapshots with fixed freshness metadata.
- Event-driven/internal inventory updates invalidate/version keys.
- Queue provider ingestion and long refresh.
- Search cache never guarantees bookability; booking revalidates.

## 13. Failures

- Provider down: partial/stale age-labeled results.
- Duplicate property match: confidence/provenance and correction.
- Cache shows room but booking fails: explicit sold-out/reprice.
- Payment succeeds/provider unknown: processing, status lookup, refund if absent.
- Owned hold expiry: fenced release and idempotent workflow.

## 14. Consistency/availability

- Search is eventual and highly available.
- Owned inventory uses strong local transactions.
- External provider inventory remains supplier-authoritative.
- Do not sum capacities across channels unless proven independent; they may expose the same pool.

## 15. Trade-offs

Unified search projection improves UX but cannot create one authoritative inventory across providers. Overbooking is an explicit versioned business buffer:

```text
sellable_capacity = physical_capacity + approved_overbooking_buffer
```

## Testing/metrics

Multi-night all-or-none races, hold expiry/payment race, provider timeout, property match errors, stale cache, overbooking invariant, partition hot spot, and reconciliation. Measure search p99, freshness/coverage, provider error, booking reprice/sold-out, owned inventory conflicts, unknown booking age, and oversell/divergence.

## Follow-ups

**Availability for five nights?** Minimum remaining capacity across every stay night.  
**Can capacities be summed?** Only independent pools; otherwise preserve offers/provenance.  
**How avoid distributed transaction across dates?** Colocate property horizon rows.

## Spoken close

> I unify internal and external offers only in the read/search layer, preserving provenance and terms. Owned property-day inventory is strongly transacted and colocated across stay nights; provider inventory is revalidated through adapters. Cached search remains fast and partial, while booking uses holds, idempotency, payment compensation, and reconciliation.

