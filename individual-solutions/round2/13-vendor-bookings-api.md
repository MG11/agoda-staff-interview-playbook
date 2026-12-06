# Vendor Bookings API

> **Source:** [Jointaro — Agoda Senior Software Engineer interview, Bangkok](https://www.jointaro.com/interviews/companies/agoda/experiences/senior-software-engineer-bangkok-july-16-2025-no-offer-negative-01bd1ff6/) — browser-verified July 16, 2025 Technical 2 HLD report.

## What was asked

Expose vendor-specific Agoda functionality through an API so each vendor can retrieve its own bookings. The essential boundary is that a vendor must not retrieve another vendor's records.

**Source boundary:** [Audit of this specific report](../../14-browser-source-audit.md#13-vendor-bookings-api); [original-source index](../../sources.md#round-2). This is a Senior Technical 2 HLD report. It gives no supplier count, traffic, date filters, TTL, or detailed follow-ups; those additions below are practice assumptions.

## Beginner guide: Cedar Travel retrieves only Cedar's bookings

Cedar Travel, vendor V13, calls Agoda to download reservation B13.
Harbor Travel's booking B14 may be stored in the same database, but Cedar must never receive it.
If B13 is amended or cancelled, Cedar's saved local copy needs that change too.

**Actors:** Cedar's client software, customer/internal booking writer, gateway/API,
data-copy projector, reconciler, and vendor onboarding/revocation owners.
**Scope:** expose vendor-owned booking functionality through a safe retrieval API.
**Excluded:** querying vendors for travel offers, a complete payment system, and invented source scale.
The source is a Senior Technical 2 HLD report that states vendor-specific retrieval.
It gives no original implementation, traffic, filters, retention, or detailed follow-ups.
The sync API, CDC projection, 20-vendor example, and SLOs below are practice extensions.

**Simple goal:** Cedar gets all and only the booking information it is permitted to receive.
Read the explained issues and section 8 walkthrough first; then current browse versus change feed.
Finish with credential lifecycle, expired cursors, and cross-vendor tests.
Use the scope questions to decide whether the full projection is justified.

| Term | Meaning for Cedar |
| --- | --- |
| Vendor / tenant / principal | External business / its isolation boundary / validated calling identity |
| Authorization / scope | Which records/actions are permitted / granted operation category |
| OLTP / source of truth | Database committing actual booking state |
| CDC / projector / projection | Capture committed changes / copy worker / vendor-safe serving copy |
| `feed_seq` / watermark / cursor | Published number / closed published boundary / client's bookmark |
| Tombstone / at-least-once | Explicit deletion change / replay can deliver duplicates |
| JWK / mTLS | Token-verification key / optional mutual certificate trust |
| Reconciliation / RPO / RTO | Check and repair copies / acceptable data loss / recovery time |

## 1. Clarifying questions

- How many vendors, request rate, booking volume, and retention?
- Current-state list or incremental change feed?
- Date/status/check-in filters and freshness?
- Vendor-specific fields/PII?
- Credential lifecycle and contractual quotas?

## 2. Functional requirements

- Each vendor retrieves only its bookings.
- Filter, paginate, and resume synchronization.
- Deliver cancellations/corrections.
- Version API/schema and audit access.
- Onboard/revoke vendor credentials and quotas.

## 3. Nonfunctional requirements

- Strict tenant isolation.
- Stable, replayable contract.
- External load isolated from checkout.
- 99.9% availability and bounded p99.
- Measurable freshness and reconciliation.

## 4. Capacity

At 20 vendors × 5 requests/minute:

```text
100/minute = 1.7 QPS
```

Use one multi-AZ relational serving cluster initially. Size storage from change volume/retention.

## 5. Entities

```text
vendor, vendor_scope, booking_projection,
booking_change, sync_checkpoint, access_audit
```

## 6. API

Prefer:

```http
GET /v1/bookings?checkin_from=&checkin_to=&cursor=
GET /v1/booking-changes?after=&limit=
```

The token determines vendor; a path `vendor_id` is redundant and potentially dangerous. Cursor is signed and vendor/filter-bound. A cursor older than retention gets `410 Gone`: resync from a snapshot, then replay from its `as_of_feed_seq`.

## 7. Database/indexes

- Dedicated vendor-safe projection from outbox/CDC.
- `booking_projection` primary `(vendor_id, booking_id)`.
- Updated index `(vendor_id, updated_at, booking_id)`.
- Check-in index `(vendor_id, checkin_date, booking_id)`.
- Change log `(vendor_id, feed_seq)`. Page by `feed_seq`, a contiguous per-vendor sequence that a single serial projector assigns in CDC commit order — never by an insert-time sequence, because a lower value can commit after a higher one and land behind the client's checkpoint. `watermark_feed_seq` is a closed watermark (nothing at or below it can appear later). Delivery is at-least-once; clients dedupe by `(booking_id, version)`.

## Explained issues: ownership is the core requirement

These are risks to consider in a proposed design, not disclosed defects in an original artifact.

### A vendor ID is useful routing input, not proof of access

**Meaning:** Cedar cannot gain rights by changing a path or query value.
**Example:** an authenticated V13 caller requests B14 or submits a V14 cursor.
**Impact:** confidential guest/business information crosses the vendor boundary.
**Fix:** derive the allowed vendor set from trusted identity and authorize every ID,
query, cache key, and cursor; explicitly filter response fields.
**Trade-off:** channel managers can legitimately serve several vendors.
A path vendor ID is acceptable when checked against that set; removing the field is not a substitute for authorization.

### A safe read can still overload shared booking resources

**Meaning:** read-only queries consume CPU, connections, memory, and IO.
**Example:** Cedar repeatedly downloads a large history while customers create reservations.
**Impact:** partner activity slows revenue-critical writes.
**Fix:** bound ranges/page size/time/concurrency and isolate serving capacity;
consider replica or projection based on freshness and workload.
**Trade-off:** separate copies add lag and operational cost.
The illustrative 1.7 QPS alone does not justify sharding or prove queries are cheap.

### A current list does not tell Cedar what disappeared

**Meaning:** browsing shows matching state now; synchronization must include changes to old state.
**Example:** B13 changes dates outside Cedar's previous filter, then is cancelled.
**Impact:** Cedar's local reservation remains wrong if it only fetches current matches.
**Fix:** explicit versioned change feed including cancellations and physical-deletion tombstones;
current browse and sync have separate documented consistency semantics.
**Trade-off:** retained history costs storage, and clients must apply/dedupe changes rather than just replace a page.

### A signed token cannot fix an unstable underlying order

**Meaning:** signing prevents tampering, not insert-order versus commit-order loss.
**Example:** an earlier allocated ID commits after Cedar checkpoints a higher one.
**Impact:** the change is silently skipped forever.
**Fix:** assign published `feed_seq` serially after source commit and save worker progress with its batch;
bind cursor vendor/filter and return meaningful watermark/freshness.
**Trade-off:** serial per-partition publication and retained replay add implementation work;
client checkpoints advance only after durable application.

### Credentials, lag, and retention require lifecycle rules

**Meaning:** once-valid access/data positions do not stay valid forever.
**Example:** Cedar is revoked while cached policy remains enabled, or returns after feed history was removed.
**Impact:** access outlives authorization or an old cursor silently misses cancellations.
**Fix:** explicit key/policy refresh and revocation behavior, bounded freshness,
`410` for expired feed retention, and consistent snapshot-plus-replay recovery.
**Trade-off:** shorter policy caches increase authority calls; long replay windows increase storage.
Choose supported guarantees rather than claiming instantaneous revocation or unlimited replay.

### Delivery retries and reconciliation solve different problems

**Meaning:** repeating an interrupted event does not repair a consistently wrong mapping.
**Example:** B13's source version is correct, but a mapper always exposes the wrong status.
**Impact:** vendor synchronization succeeds technically while business state diverges.
**Fix:** source identity/version dedupe for transport replay; compare consistent source/read
versions and repair/reprocess mapper defects with an audit.
**Trade-off:** reconciliation adds source load and must respect privacy and cutoffs;
it should not copy derived mistakes back into booking truth.

## 8. Architecture

```mermaid
flowchart LR
    Booking --> Source[(OLTP + Outbox)]
    Source -. CDC in commit order .-> Projector["Serial projector (assigns feed_seq)"]
    Projector --> VendorDB[(Vendor Read Store)]
    Vendor --> Gateway[OAuth2 / mTLS / Rate Limit]
    Gateway --> API
    API --> VendorDB
    Recon --> Source
    Recon --> VendorDB
```

### Architecture walkthrough: Cedar reads a prepared vendor-safe copy

This is conceptual practice, not a diagram supplied by the report.
The Booking node represents the internal write service, not an external vendor write endpoint.
CDC/projector and reconciliation are asynchronous background work; vendor GET is synchronous.
The sequence diagram's Read Store → Vendor response abbreviates the return through API/gateway.

| Component / arrow | Responsibility |
| --- | --- |
| Booking → OLTP + Outbox | Commit authoritative reservation/change and pending message together |
| Source → CDC → Serial projector | Deliver committed records in intended order; projector assigns feed positions |
| Projector → Vendor Read Store | Save vendor-safe current state, immutable changes, and source/sequence progress |
| Vendor → OAuth2/mTLS/Rate Limit | External identity, permissions, optional certificate trust, and admission |
| Gateway → API | Forward trusted vendor context with validated request bounds |
| API → Vendor Read Store | Query authorized browse or feed data; respond via the request path |
| Reconciler → Source and Vendor Store | Compare meaningful cutoffs/versions and repair the copy |

OLTP is booking truth. Read Store is the published external view/feed,
not independently managed inventory. Checkpoints and dedupe need a shared transaction
with projection publication even though not separately drawn.
The source's narrow prompt does not require a separate change-log broker; if introduced
for buffering/replay, preserve commit order and retained source history across the handoff.

**Happy path:**

1. Customer creates B13; Booking commits its state and outbox in one transaction.
2. CDC forwards committed data; the source retains enough history for recovery.
3. Projector maps allowed fields, assigns the next vendor feed position,
   and atomically saves current/feed/checkpoint state.
4. Cedar GET authenticates; gateway establishes its authorized vendor context and capacity.
5. API validates cursor/vendor/filter/retention, executes bounded read, and returns freshness.
6. Cedar applies B13 durably, dedupes identity/version, and only then saves its bookmark.

**Update/cancellation:** new B13 versions follow the same pipeline.
Cancellation is retained business state; physical deletion uses a feed marker.
For initial bootstrap, take a consistent snapshot with its feed watermark and replay later changes,
not an uncoordinated full download followed by "start from now".

**Failure recovery:** source commit failure emits no successful booking change.
Projector interruption replays from durable progress; duplicate delivery must not duplicate published feed entries.
Lost HTTP response means Cedar retries the last applied bookmark.
Lag is exposed and bounded by policy; unavailable read store must not trigger unlimited primary reads.
Too-old cursors require resync, while mapping divergence requires corrected replay/reconciliation.

**Trade-offs:** a projection isolates external schema/workload and supports replay but adds
lag, checkpoints, retention, and on-call responsibility.
A bounded authorized API with monitored replica may be sufficient initially if only current lists
are required. Introduce feed/projection complexity when synchronization guarantees justify it,
not because the sparse source report secretly required every box.

## 9. Components

Gateway establishes identity and quota; API validates filters/cursor; projection redacts/transforms; reconciler ensures source parity; audit records every vendor access without leaking PII.

## 10. Flow

```mermaid
sequenceDiagram
    participant V as Vendor
    participant G as Gateway
    participant A as API
    participant D as Read Store
    V->>G: GET changes + token
    G->>A: Authenticated vendor identity
    A->>D: vendor_id + after_feed_seq page
    D-->>V: Page + next signed cursor
```

## 11. Scaling/partitioning

Stateless API, pooled DB, time partitions for history. Future shard by vendor hash/dedicated large vendor only when measured limits require it.

## 12. Cache/queues

Cache JWK/policy/reference; response cache only measured common list pages with vendor key. CDC queue at-least-once; version dedup. Cache outage uses bounded store reads.

## 13. Failures

Credential revoked, cross-tenant cursor, lag, replica failure, CDC poison event, retry/page duplicate, and range abuse all have explicit rejection, freshness, replay, or throttling behavior.

## 14. Consistency/availability

Vendor view is eventually consistent; commit-ordered `feed_seq` plus change version provide convergence. Multi-AZ serving DB and stateless API maintain availability. Never read arbitrary external queries from checkout primary. RPO/RTO: booking OLTP RPO ≈ 0, RTO in minutes; the vendor read store is derived and rebuilt from a snapshot plus CDC replay.

## 15. Trade-offs

Current-state browse is convenient; change feed is robust for synchronization. Offer both with separate consistency contracts. A temporary replica is simpler than projection but retains coupling.

## Testing/security/metrics

Cross-vendor access, token/cert rotation, cursor tamper/expiry, late commits (commit order), duplicate/out-of-order changes, PII redaction, lag/failover, burst quota, and shadow migration. Track p99, throttle, auth failure, freshness, rows scanned, cursor errors, DLQ, and reconciliation.

## Follow-ups

**Why no vendor ID in URL?** Identity is already authenticated; avoid confused-deputy bugs.  
**How handle deletes?** Explicit tombstone change.  
**Exactly once?** At-least-once delivery and vendor dedup by booking/version.

**Interviewer checkpoint:** After deriving identity from the token, pause: "Does any credential act for several vendors, such as a channel manager?" If so, keep a path `vendor_id` and authorize it against the token's vendor set.

## Learning resources

Question evidence: [original report](https://www.jointaro.com/interviews/companies/agoda/experiences/senior-software-engineer-bangkok-july-16-2025-no-offer-negative-01bd1ff6/)
and [specific audit](../../14-browser-source-audit.md#13-vendor-bookings-api) show the limited reported requirements.
**Technical learning, not question evidence:**

- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): learn safe retrieval and response contracts.
- [Transactional Outbox](https://microservices.io/patterns/data/transactional-outbox.html): understand committed state plus recoverable change publication.
- [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html): learn tenant defense in depth; API authorization and tenant predicates remain necessary.
- [PostgreSQL transaction information](https://www.postgresql.org/docs/current/functions-info.html): study source transaction/snapshot boundaries for reliable synchronization.

## Spoken close

> The API derives vendor identity from OAuth/mTLS and serves a vendor-safe CDC projection, not the booking primary. A signed `feed_seq` cursor over a commit-ordered feed gives replayable incremental synchronization with tombstones and explicit freshness. The initial relational design is enough for the stated scale, with quota, audit, and reconciliation as first-class features.

