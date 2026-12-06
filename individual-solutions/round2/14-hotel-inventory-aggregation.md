# Hotel Inventory Aggregation

> **Source:** [LeetCode — Agoda Senior Software Engineer Interview Experience](https://leetcode.com/discuss/interview-experience/6859065) — browser-verified June 19, 2025 platform-round report combining internal inventory with external hotel providers.

## What was asked

Design a scalable, fault-tolerant hotel inventory lookup that combines internal Agoda data with external provider data. Clarify whether you are only aggregating availability or also managing authoritative inventory: those are different responsibilities.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#14-hotel-inventory-aggregation); [original-source index](../../sources.md#round-2). This was a Senior platform-round prompt; that report's Round 3 was culture fit. Vendor counts, refresh intervals, and owned-inventory reservation mechanisms below are practice extensions.

## Beginner guide: Sofia needs the same room for three nights

Sofia searches Lotus Hotel for December 10–13: nights 10, 11, and 12.
Agoda's internal source and two providers list rooms, but they may sell the same physical pool.
One offer has breakfast and free cancellation; another is non-refundable.
Sofia needs a truthful comparison and a reservation covering every night.

**Actors:** Sofia, Hotel Search API, internal inventory owner, external providers,
channel managers/property-management systems, normalizer, and booking/recovery teams.
**Scope:** scalable, fault-tolerant internal/external inventory lookup.
**Excluded:** assuming all external pools are platform-owned or redesigning hotel operations.
The source reports combined lookup in a Senior platform round, not a supplied initial diagram,
provider count, refresh interval, ARI format, owned allotment, or full booking protocol.
ARI push, restrictions, local owned-inventory transactions, and capacity numbers below are practice extensions.

**Simple goal:** combine comparable offers without inventing stock, then check the selected stay with its owner.
Read the explained issues and section 8 walkthrough before the property-day model.
Return to restrictions/cancellation time zones and owned-versus-provider consistency after understanding the two paths.

| Term | Meaning for Sofia's stay |
| --- | --- |
| Property / room type / rate plan | Hotel / room category / price and commercial conditions |
| PMS / channel manager / ARI | Property software / distribution intermediary / availability, rates, inventory updates |
| Stop-sell / MinLOS / MaxLOS | Do not sell / minimum stay / maximum stay |
| CTA / CTD | Closed to arrival / closed to departure on the applicable date |
| Allotment / provenance | Contracted owned capacity / which inventory owner supplied the offer |
| Hold / fenced release | Temporary capacity claim / expired-worker release cannot undo a confirmed claim |
| Parity / cancellation window | Comparable channel-price comparison / time-based penalty rule |
| Projection / DST / shard | Derived search view / daylight-saving changes / owned data partition |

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

## Explained issues: one search view does not create one inventory owner

### Two channels can expose the same rooms

**Meaning:** provider count is not independent stock count.
**Example:** Lotus has two remaining rooms; both providers report those same two.
**Impact:** summing to four creates fictitious availability and oversell.
**Fix:** preserve inventory owner/provenance and independent offers;
sum capacity only where contractual pool independence is proven.
**Trade-off:** search may show several alternatives for the same underlying pool;
unified presentation cannot remove the need to book through its actual owner.

### A room name does not establish comparable conditions

**Meaning:** room type, occupancy, meal, cancellation, mandatory fees, and rate plan all affect product identity.
**Example:** Lotus's breakfast/free-cancel offer is collapsed with a cheaper non-refundable room.
**Impact:** Sofia selects conditions the provider will not honor.
**Fix:** canonical property/room matching plus normalized terms and confidence,
retain raw cancellation text and snapshot revalidated conditions onto the booking.
**Trade-off:** incomplete provider semantics may prevent confident dedup;
separate uncertain offers rather than inventing equivalence.

### A multi-night stay succeeds only if every required night qualifies

**Meaning:** average or total room-days do not prove continuous availability.
**Example:** Lotus has capacity on the 10th and 12th but none on the 11th.
**Impact:** a three-night booking is impossible despite a positive aggregate count.
**Fix:** check each night, arrival/departure restrictions, occupancy, and length of stay.
For truly owned inventory, lock/update all required rows all-or-none in stable order.
**Trade-off:** property-colocated transactions restrict shard placement but avoid a
distributed transaction across stay dates; external providers remain responsible for their own atomic reservation.

### Lost or reordered ARI can reopen a closed room

**Meaning:** pushing updates is not automatically exactly-once/in-order delivery.
**Example:** a new stop-sell is applied, then an older availability message arrives.
**Impact:** search advertises closed inventory and booking attempts fail or oversell.
**Fix:** durable acknowledgment, per-key source version/timestamp checks,
invalidate affected search keys and periodically full-sync for drift.
**Trade-off:** version semantics and OpenTravel field usage vary by certified partner;
do not assume all counts/restrictions arrive in one universal message.

### Cached availability must not bypass the booking check

**Meaning:** search copies are eventually consistent and include changing prices/restrictions.
**Example:** Sofia clicks after another guest takes the last room or Lotus changes MinLOS.
**Impact:** charging from cache without revalidation can produce an invalid stay.
**Fix:** server-owned offer references, owner-side revalidation/hold, idempotent booking,
and explicit sold-out/reprice/Processing outcomes.
**Trade-off:** live checks add latency and dependence on providers;
favor partial search availability, but not invented booking success.

### Hold release and cancellation time need guarded semantics

**Meaning:** expiry/payment/confirmation can race, and property-local deadlines are not fixed UTC offsets.
**Example:** a release worker returns Sofia's units after confirmation, or a DST shift changes free-cancel cutoff.
**Impact:** oversell or an incorrect refund penalty.
**Fix:** conditional owned-hold state transitions with transactional capacity changes,
skip payment-pending holds as policy requires, and convert local cancellation windows with DST-aware time rules.
**Trade-off:** release scanners/reconciliation add operational work;
financial unknowns must be resolved before refunding a provider booking presumed absent.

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

### Architecture walkthrough: unify reads, keep reservation ownership separate

This conceptual HLD includes practice extensions beyond the reported lookup.
It is not a physical deployment prescription.
The ingestion arrows describe background/push propagation; Search → Index is a synchronous read,
while Booking → owners is live reservation work.

| Component / arrow | Responsibility |
| --- | --- |
| Channel Managers/PMS → ARI Ingest | Receive partner-certified availability/rate/restriction updates |
| ARI → Internal Inventory | Durably validate/apply appropriate versioned internal partner state |
| Internal Inventory → Normalize | Supply internal offers/capacity with provenance |
| External Providers → Connectors | Fetch/receive provider data through authenticated protocol adapters |
| Connectors → Normalize/Property Match | Extract external offers and canonical property/room/terms identity |
| Normalize → Search Index/Cache | Publish derived discoverable, age-labeled offers and restrictions |
| Client → Hotel Search API → Index | Query prepared destination/date/guest/filter results |
| Client → Booking Workflow | Claim authenticated/idempotent selected offer and coordinate reservation |
| Booking → Internal Inventory | Reserve owned/allotted capacity only where contract grants ownership |
| Booking → Connectors | Revalidate/hold/confirm external provider inventory through its owner |
| Booking → Booking DB + Outbox | Persist workflow/hold references and committed event intent |

The provider-facing arrow direction abstracts data exchange: connectors call for pull data,
providers send push data where supported, and both paths preserve source identity/version.
An Internal Inventory box can hold both authoritative owned capacity and partner-supplied
facts; those must have explicit ownership semantics rather than treating every ARI count as owned stock.
Payment/reconciliation are discussed and in the sequence but omitted from this HLD:
they remain durable workflow dependencies, not transactional effects of writing the search index.

**Happy path:**

1. Internal/partner updates arrive; ARI ingest acknowledges only after durable acceptance.
2. Connectors obtain external offers under provider budgets and retain source terms/time.
3. Normalizer matches Lotus and comparable room/rate products without summing shared pools.
4. Search index/cache serves Sofia's three-night context with price/terms/provenance/age.
5. Sofia posts a booking; Workflow validates identity and server-owned offer.
6. For owned stock, one local transaction checks every night/restriction and holds all required units;
   for provider stock, its adapter revalidates and requests a provider hold/reservation.
7. The payment/confirmation policy proceeds with persisted outcomes and stable identities.
8. Booking state/outbox commit; Sofia receives Confirmed or Processing if an external outcome remains unknown.

**Update/cancellation:** stop-sell/rate/restriction updates apply only if eligible newer source
versions, then invalidate/version affected search keys.
Cancellation uses the revalidated snapshotted policy; provider reversal and payment reversal
are separate tracked operations. Owned units are released atomically with a guarded hold/booking state change.

**Failure recovery:** old ARI cannot overwrite newer facts; full sync repairs missing messages.
Provider outage yields partial or permitted stale search, not fictional inventory.
An unknown reservation/payment is queried/reconciled before retry/refund; API timeout alone is not proof it failed.
Owned expiry and confirmation race through conditional states, so only the winning transition changes capacity.
Rebuild index/cache from durable sources without converting rebuild time into new observation freshness.

**Trade-offs:** one search projection simplifies UX but cannot make distributed provider capacity atomic.
Property-colocated owned inventory supports all-night transactions, while external booking correctness
depends on certified provider capabilities. ARI reduces polling lag/cost but adds version/gap/reconciliation duties.
The lookup-only version can stop at search/provenance if reservation management is outside the agreed scope.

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

## Learning resources

Question evidence: [original report](https://leetcode.com/discuss/interview-experience/6859065)
and [specific audit](../../14-browser-source-audit.md#14-hotel-inventory-aggregation) establish the lookup prompt and round-placement caveat.
**Technical learning, not evidence that ARI/booking extensions were asked:**

- [OpenTravel specifications](https://opentravel.org/): learn hotel availability/rate message vocabulary; validate actual fields with each partner.
- [PostgreSQL explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html): understand all-night row locking, stable lock order, and local hold transactions.
- [Saga pattern](https://microservices.io/patterns/data/saga.html): learn provider/payment partial-failure recovery without a global ACID transaction.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): learn why an expired owner must not release or overwrite newer committed state.

## Spoken close

> I unify internal and external offers only in the read/search layer, preserving provenance and terms. Owned property-day inventory is strongly transacted and colocated across stay nights; provider inventory is revalidated through adapters. Cached search remains fast and partial, while booking uses holds, idempotency, payment compensation, and reconciliation.

