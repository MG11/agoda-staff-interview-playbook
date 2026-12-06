# Round 2 — Supplier Platform, APIs, and Existing-System Review

This is the highest-value Round 2 preparation. It covers the reported supplier-bookings API, flight search/booking review, vendor search with one-hour validity, product collector, vendor-specific bookings, and internal/external hotel inventory.

**These are separate interview scenarios, not successive stages of one system.** Each part below links its respective source and restates what was asked. The solutions are practice synthesis, not Agoda's internal architecture; estimates, SLOs, and technology choices are assumptions unless explicitly identified as reported constraints.

## Start here: understand the story before the terminology

Read **Part A only** on your first pass. Parts B-E are different questions, not extra steps you must add to Part A.

Imagine Sunrise Hotels sells rooms through Agoda:

1. A customer books a Sunrise room on Agoda. Agoda saves booking **B101**.
2. Sunrise's own reservation system needs B101 so the hotel can prepare for the guest.
3. Sunrise periodically calls Agoda's API to download its bookings and changes.
4. The customer later changes the dates or cancels. Sunrise must receive that change too.

**We are designing the supplier's access to booking records, not a room-search engine and not the entire payment/checkout system.** In this scenario, Sunrise asks Agoda for information; Agoda is not querying Sunrise for room offers.

### The original problem in everyday language

Supplier requests use the same internal booking service and database as customer checkout. Think of customer bookings and partner downloads competing at the same service counter. A huge partner download can use resources needed to create customer bookings.

The improved design keeps the original booking database as the trusted record and builds a separate supplier-facing copy for downloads. This is a copy of booking information, **not a second independently managed room inventory**.

### Four questions explain most of the design

| Everyday question | Simple answer | Technical name you will encounter |
| --- | --- | --- |
| Can Sunrise see another hotel's bookings? | Check who is calling and restrict every read to that partner | Authentication, authorization, tenant isolation |
| Can a partner download slow customer checkout? | Bound expensive requests and move partner reads to a separate serving path | Rate/query limits, read replica, read model |
| Can Sunrise miss a cancellation or date change? | Keep a numbered history of changes and let it resume from its last saved place | Change feed, cursor, checkpoint, tombstone |
| What if the copy is late or a process crashes? | Track progress, replay unfinished work, and compare the copy with the trusted records | Freshness, retry, reconciliation |

### Small glossary: translate the terms instead of memorizing them

| Term | Plain meaning in this question |
| --- | --- |
| Supplier / partner / tenant | The external business whose bookings we are serving; Sunrise is one tenant |
| Source of truth / primary | The authoritative booking database; the supplier copy does not override it |
| OLTP | Online transaction processing: the database workload that creates and updates bookings |
| Invariant | A rule that must always hold, such as "one supplier cannot read another's bookings" |
| Read replica | A database-maintained copy used for reads; it usually follows the primary's schema |
| Projection / read model | A deliberately shaped, supplier-safe copy built from booking changes |
| Event / change feed | A record that something changed, such as "B101 is now cancelled"; a feed orders those records |
| Outbox | A table storing messages to publish, saved in the same database transaction as the booking change |
| CDC | Change Data Capture: reading committed database changes from its log and forwarding them |
| Cursor / checkpoint | A bookmark for continuing; the API cursor and the background worker's checkpoint serve different readers |
| Tombstone | An explicit deletion marker so a supplier knows to remove a previously downloaded record |
| Idempotent | Repeating an operation has no additional effect, such as applying B101 version 3 twice |
| Eventual consistency | The supplier copy catches up after a delay; it is not guaranteed to show a write immediately |
| SLO | Service Level Objective: a measurable target for success rate, response time, or freshness |
| Reconciliation | Checking whether the supplier copy matches the authoritative booking records and repairing differences |

### Suggested first reading

Start with this story, then read [the detailed architecture walkthrough](#read-the-hld-as-two-flows-not-one-long-request). Return to the prioritized findings afterward: each one protects part of the story you now understand. Leave bootstrap, partitioning, and detailed capacity estimates until the basic flows are clear.

Do not assume every box is required on day one. At the reported traffic, a bounded, authorized API with a monitored replica may be a practical first improvement. The full diagram explains a stronger isolation/recovery design and its additional complexity.

---

# Part A — Master answer: external supplier bookings API

**What was asked:** Let external suppliers retrieve their own Agoda bookings and changes without exposing another supplier's data or disrupting checkout writes. Review the existing external API → internal booking API → primary database path, improve its HTTP contract, pagination, authentication, rate limits, read isolation, and production testing.

| Respective source | What that report contributes | Individual solution |
| --- | --- | --- |
| [Supplier bookings API review — LeetCode 8577055](https://leetcode.com/discuss/post/8577055/agoda-interview-experience-staff-softwar-2rqj/) | Existing supplier-pull path, `POST /getBookings`, API improvements, and production testing | [API review and testing](individual-solutions/round2/01-supplier-bookings-api-production-testing.md) |
| [Supplier booking API and Java review — LeetCode 8292630](https://leetcode.com/discuss/post/8292630) | 10–20 suppliers, roughly 100 peak requests/minute, recent-booking/future-check-in windows, incremental sync, and Java review | [Supplier API and Java review](individual-solutions/round2/08-supplier-booking-api-java-review.md) |
| [Vendor bookings API — Jointaro](https://www.jointaro.com/interviews/companies/agoda/experiences/senior-software-engineer-bangkok-july-16-2025-no-offer-negative-01bd1ff6/) | Each vendor retrieves its own bookings; no scale or detailed filters stated | [Vendor bookings API](individual-solutions/round2/13-vendor-bookings-api.md) |

**Source boundary:** This master answer combines those related prompts. The 10–20 suppliers and request rate come specifically from LeetCode 8292630, not all three reports. See the respective [source audit](14-browser-source-audit.md#8-supplier-booking-api-and-java-review) and [source index](sources.md#round-2).

## 1. Clarify and establish invariants

Assume:

- 10–20 external suppliers.
- Approximately 100 API requests/minute, with bursts.
- A supplier can retrieve only its own bookings.
- Filters include bookings changed in a time range and check-ins in a date range.
- Suppliers perform incremental synchronization.
- Booking writes are performed by internal checkout/booking systems.
- Seconds-to-minutes freshness is acceptable unless the interviewer says otherwise.

Core invariants:

1. No supplier can read another supplier's data.
2. The external API must not endanger checkout or the transactional booking store.
3. Incremental synchronization must not silently lose an update.
4. Duplicate delivery is acceptable; inconsistent or missing delivery is not.
5. The contract must remain backward compatible for external clients.

Say explicitly:

> At roughly 1.7 requests/second, raw request scale is modest. The important problems are isolation, a stable synchronization contract, protecting the transactional path, and operating safely when CDC or replicas lag. I would not start with database sharding solely because it was mentioned in the prompt.

## 2. Identify problems in the intentionally weak design

Suppose the supplied design is:

```text
Supplier -> External API -> Internal Booking API -> Primary Booking DB
```

Prioritize findings by business impact, not by how many technologies are missing. Use a fictional supplier, Sunrise Hotels (`S17`), throughout the examples below.

**Evidence boundary:** The supplier-pull path, shared internal booking path, and `POST /getBookings` are reported. The source does not reproduce the complete original diagram, implementation, schema, or controls. Missing controls, offset pagination, direct schema exposure, and single-instance deployment below are **risks to investigate**, not confirmed properties of the supplied system. In an interview, say "If this control is absent..." and ask for evidence before declaring a defect.

### Critical

#### 1. A caller-provided `supplier_id` may enable cross-tenant access

**Meaning:** A request parameter is an assertion from the caller, not proof of ownership. Sunrise may legitimately request `supplier_id=S17`, but it can also change the parameter to another supplier's ID.

```http
GET /bookings?supplier_id=S18
Authorization: Bearer <token belonging to S17>
```

**Impact:** If the API trusts that parameter, Sunrise can read another partner's bookings or guest information. Authentication alone does not prevent this: a valid token proves who the caller is, not that it owns every requested record.

**Fix:** Derive the allowed supplier identity from the validated token or trusted partner mapping. If the URL retains a supplier ID, authorize it against that identity. Include the authorized supplier in every database predicate, cache key, and cursor validation; apply the same check when retrieving a single booking by ID. Test with an S17 token requesting an S18 booking and an S18 cursor.

**What to investigate:** Where is the tenant identity established, and can any query, cache lookup, or cursor bypass it? A supplier ID in a URL is not itself a vulnerability; trusting it without authorization is.

#### 2. `POST /getBookings` does not communicate a safe read

**Meaning:** "Give me my bookings" retrieves state rather than intentionally creating, cancelling, or changing a booking. HTTP calls this a safe operation; incidental access logging is fine.

```http
GET /v1/bookings?checkin_from=2026-12-01&checkin_to=2026-12-31
```

**Impact:** GET communicates safe, idempotent retrieval to clients and intermediaries. Generic tooling cannot assume an arbitrary POST is retry-safe because POST may create something. GET also fits conventional caching, conditional requests, and read/write traffic classification. POST can still be logged and monitored, and its responses can be cacheable under specific HTTP rules, but common cache support is less straightforward, especially with body-based filters.

**Fix:** Use GET for ordinary bounded retrieval. POST is reasonable for complex search criteria or creating an asynchronous search/export job, with an explicit contract. Do not put authenticated booking responses into an unsafe shared cache just because the method is GET; use private/no-store policies or a deliberately tenant-isolated application cache as appropriate.

**Severity nuance:** Method choice alone is usually a contract-quality issue, not as severe as data leakage or lost bookings. It belongs in the early API review, but do not claim POST automatically corrupts data, prevents caching, or makes observability impossible.

#### 3. External reads share the checkout API/database path

**Meaning:** Both the supplier's booking-list request and the customer's booking creation use the same internal service and database resources.

```text
Supplier reads -> Internal Booking API -> shared database
Checkout writes -> Internal Booking API -> shared database
```

**Example:** Sunrise repeatedly downloads a large historical window. Its reads consume connection-pool slots, CPU, I/O, and service threads. Even with MVCC reducing read/write locking, those resources are still shared.

**Impact:** Customer bookings may slow down or fail because of an external client's traffic. This is revenue-critical failure coupling, not merely a slow supplier API. Modest request counts are not reassuring if individual queries are expensive.

**Fix:** Immediately bound queries, reserve capacity, and isolate external request/concurrency pools. A monitored read replica can offload reads as an initial step; a dedicated supplier read model provides stronger workload and schema separation. Both require an explicit freshness contract. A replica alone does not remove internal API coupling or every shared failure domain.

**What to investigate:** Which pools and resources are shared? What happens to checkout latency during a supplier load spike? Never silently fail over all external reads to the primary during a replica outage.

#### 4. An unstable synchronization contract can lose booking changes

**Meaning:** Pagination asks "How do I get the next page?" Synchronization additionally asks "How do I know I have processed every change through a checkpoint?" A moving list of current bookings does not automatically answer the second question.

**Example:** Sunrise downloads page 1, a booking changes before page 2, and its position moves across the page boundary. A simple timestamp checkpoint can also miss a later-visible change with the same timestamp or a transaction that commits after the client advances its checkpoint.

**Impact:** Sunrise can miss a new reservation, date amendment, or cancellation. A guest may arrive without a corresponding hotel reservation, or a cancelled room may remain blocked. Duplicate delivery is acceptable only when the client can identify and apply it safely.

**Fix:** Use an immutable, commit-ordered change feed for incremental sync, with a fixed upper watermark for each pass and an opaque tenant-bound cursor. Include booking identity, version, and operation. The client applies a page durably before advancing its checkpoint and deduplicates replayed changes. Define retention, cursor expiration, and snapshot/resync recovery.

**What to investigate:** Can a committed change appear behind an already-issued checkpoint? What happens after a timeout or cancellation? A signed cursor protects token integrity; it does not by itself make the underlying traversal stable. Section 4 covers the sequence/commit-order trap in detail.

#### 5. Missing identity, permissions, field filtering, audit, or rate limits

These are different controls, not synonyms:

| Control | Question it answers | Example failure if absent | Minimal response |
| --- | --- | --- | --- |
| Authentication | Who is calling? | An anonymous or forged client requests bookings | Validate partner credentials/tokens, issuer, audience, expiry, and revocation policy |
| Authorization | What may this caller do/read? | An authenticated supplier reads another supplier's records or invokes an ungranted operation | Enforce tenant ownership and operation scopes on every access |
| Field filtering | Which fields may leave the platform? | A valid partner receives internal fraud data or unnecessary guest information | Explicitly allowlist external response fields and approved guest data |
| Audit | Can we trace access and investigate misuse? | Nobody can establish which partner retrieved a sensitive booking | Record partner identity, operation, outcome, time, and correlation ID; avoid logging tokens or full guest payloads |
| Rate limits | How much load may this caller impose? | A buggy poller floods the service or monopolizes capacity | Enforce per-partner request/concurrency limits and return `429` with a documented retry policy |

**Impact:** Depending on the missing control, the consequence is unauthorized disclosure, untraceable access, or service disruption. Rate limits alone do not cap query cost, so also apply range, page-size, and execution limits.

**What to investigate:** Ask where each control is enforced and how it is tested. The starting diagram does not prove that all five are absent.

### High

#### 6. Unbounded queries over large date ranges

**Meaning:** The API accepts a date window, page size, or execution cost without meaningful bounds.

```http
GET /v1/bookings?updated_after=2010-01-01&updated_before=2026-12-31
```

**Impact:** A 16-year request can scan, join, or sort a large history; returning all matches also consumes network bandwidth and application memory. Long queries occupy connections and can interfere with checkout on a shared store. A `LIMIT 100` response is not sufficient if the database must inspect millions of entries to find or sort those 100.

**Fix:** Validate ordered date ranges, maximum windows, and page sizes; enforce database timeouts and bounded concurrency. Use indexes aligned with the tenant predicate and traversal, such as `(supplier_id, updated_at, booking_id)` for matching queries. Require an asynchronous export for legitimate large historical downloads. Example limits such as a 24-hour update window and 500-row page are policy choices, not source-stated requirements.

**What to investigate:** Inspect query plans and representative worst-case ranges, not just response size. Do filters permit selective indexed access, and can cancellation propagate to the database?

#### 7. Offset pagination becomes expensive and shifts under writes

**Meaning:** Offset pagination skips a number of matching rows before returning the next page.

```sql
SELECT booking_id
FROM bookings
WHERE supplier_id = :authorized_supplier
ORDER BY booking_id
LIMIT 100 OFFSET 1000000;
```

**Depth problem:** The database commonly traverses/discards about one million matching entries to return 100. An index helps access and ordering but generally does not make arbitrary offsets a direct jump.

**Concurrent-write example:** The ordered list is `B1, B2, B3, B4, B5, B6`. Page 1 returns `B1, B2, B3`. If B2 is deleted before page 2, the list becomes `B1, B3, B4, B5, B6`; `OFFSET 3` now returns `B5, B6`, silently skipping B4. An insertion before the boundary can instead cause a duplicate.

**Fix:** For ordinary browsing, use indexed keyset pagination: "continue after the last ordered key," with a unique tie-breaker.

```sql
SELECT booking_id
FROM bookings
WHERE supplier_id = :authorized_supplier
  AND booking_id > :last_booking_id
ORDER BY booking_id
LIMIT 100;
```

**Boundary:** Keyset pagination avoids the positional shift above with stable keys, but is not automatically a snapshot when records or filter membership change. Use a real snapshot for strict browse consistency, or the immutable change feed for synchronization. This is a specific pagination mechanism behind finding 4's broader sync-contract risk.

#### 8. Direct schema coupling exposes internal changes to partners

**Meaning:** The API directly serializes internal database/entity objects rather than translating them into a stable external response model.

**Example:** A supplier depends on `status_code: 2`. An internal refactor changes it to `booking_state: "CONFIRMED"`. If the response mirrors that refactor, the supplier's parser breaks even though the business meaning did not change. Automatically serialized objects can also reveal newly added internal-only fields.

**Impact:** Internal migrations become partner-breaking changes; accidental data exposure and partner upgrade coordination make routine refactoring risky.

**Fix:** Define an explicit supplier-safe DTO/serializer and map internal values into it:

```json
{
  "booking_id": "B101",
  "status": "CONFIRMED"
}
```

Allowlist fields, define stable status meanings, and test the published contract against internal schema changes. Version intentional incompatible external changes rather than leaking them through automatically.

**What to investigate:** Does the response use a deliberately maintained contract or an internal entity serializer? A separate database is not required to create this boundary; a DTO can solve schema coupling, while a dedicated read store additionally isolates workload.

#### 9. No freshness signal, tombstones, retry contract, or reconciliation

These address four different ways a supplier's local copy can become wrong:

| Mechanism | Example problem | Required behavior |
| --- | --- | --- |
| Lag/freshness signal | A booking was confirmed at 10:00, but a delayed read model still shows older state at 10:05 | Expose a meaningful projection watermark/time, monitor lag, and serve or reject according to the stated freshness contract; HTTP `200` alone does not prove freshness |
| Tombstones/change operations | A cancelled/deleted booking simply vanishes, so the supplier never removes its local reservation | Emit an explicit cancellation state or deletion operation with booking identity/version; preserve it through the supported replay window |
| Retry contract | The response is lost, leaving the supplier unsure which page was received/applied | Permit replay from the last durable checkpoint, document retryable errors/backoff, and provide stable identifiers for deduplication |
| Reconciliation | A projector bug or prolonged outage leaves missing records despite successful API calls | Periodically compare authoritative and derived state using consistent cutoffs, identities, versions, and checksums; investigate and repair discrepancies |

**Impact:** A service can appear healthy while supplying stale or incomplete business data. Cancellation is not necessarily physical deletion: keep the auditable cancelled state and notify the supplier explicitly.

**Fix:** Make freshness and recovery part of the external contract, not just internal dashboards. Retain tombstones long enough for supported offline clients; when a client falls behind retention, require a documented resync instead of silently presenting an incomplete feed.

#### 10. A single API instance or unprotected database is a failure bottleneck

**Meaning:** If the supplier API has one serving instance, its process or host failure can stop all partner reads. If the database has no suitable availability/failover arrangement, its failure can stop reads and booking writes.

**Impact:** Deployments, host failures, and resource saturation become outages. One instance also has a finite request/concurrency capacity, but the reported request rate alone does not prove it is undersized.

**Fix:** Run stateless API instances behind a load balancer, use health/readiness checks and bounded graceful shutdown, and provide database redundancy, backups, and tested recovery appropriate to the SLO. Keep cursors portable across instances. Document failover lag, recovery time, and any allowed data loss; prevent two primaries from accepting conflicting writes.

**What to investigate:** A diagram with one database icon may represent a highly available cluster, not one physical server. Verify deployment topology first. Replication addresses availability/read capacity, while sharding addresses distribution of data/write load; do not prescribe sharding merely because a database is drawn as one box.

### Medium

#### 11. Missing cache, quota, operational, and evolution policies

These omissions often cause slower-moving reliability problems rather than an immediate correctness failure, although unsafe caching or an incompatible rollout can become critical.

| Policy | Why it matters in this scenario | Concrete response |
| --- | --- | --- |
| Cache policy | An unspecified cache may return stale cancellations or reuse one supplier's response for another | Define whether caching is needed, tenant/filter-complete keys, freshness/invalidation, retention, stampede protection, and outage behavior; no cache is a valid initial choice |
| Request quotas | A partner can stay below a short-term rate limit yet consume disproportionate daily service capacity | Define contractual per-period budgets and per-partner fairness; distinguish daily caps from per-second rate smoothing and coordinate enforcement across instances |
| SLOs | "Fast and reliable" does not tell us when a stale feed is unacceptable | Set measurable availability, latency, and change-freshness objectives with the owning team and partners |
| Dashboards/alerts | Low HTTP error rates can hide feed lag, missing cancellations, or one supplier monopolizing resources | Track per-partner latency/errors, throttling, pool saturation, projection lag, sync failures, reconciliation discrepancies, and checkout impact; alert on actionable symptoms |
| Versioning | Partners cannot necessarily upgrade at the same time as internal services | Keep compatible changes additive where safe, document field/status semantics, and publish deprecation/migration plans for incompatible changes |
| Rollout strategy | A new read model can serve wrong results immediately if everyone switches at once | Shadow/compare responses with freshness accounted for, reconcile data, canary selected partners, define stop/rollback gates, and expand gradually |

**What to investigate:** Which policies already exist at the gateway, service, database, or partner-contract level? Do not add Redis or another API version just to tick a box. Address measured needs and define ownership.

#### 12. Missing data lifecycle, partitioning, or archive policy

**Meaning:** Booking history and change events grow continuously, but the system has no explicit rules for active retention, older data, deletion, replay, or recovery.

**Example:** Years of change history stay in the hot serving tables. Indexes, backups, maintenance, and historical scans grow, even though normal supplier sync only needs a recent replay window.

**Impact:** Storage costs, query latency, maintenance time, and recovery time increase. Deleting history indiscriminately creates a different risk: offline suppliers can lose changes, while retaining personal data indefinitely can violate approved retention requirements.

**Fix:** Define hot-feed retention, supported offline/resync windows, archival access, audit retention, and approved personal-data deletion rules. Consider time partitions when data volume and access patterns justify them; partitioning is not mandatory at the reported QPS. Keep indexes aligned with tenant queries and ensure retention jobs do not remove changes or tombstones still promised to clients.

**Recovery boundary:** An expired checkpoint must trigger an explicit resync from a consistent snapshot plus subsequent changes. Cold storage is not a backup unless its recovery guarantees meet that role; test backup restoration and archive retrieval separately.

**What to investigate:** How long can a supplier be offline, which old records must remain accessible, and how do those promises interact with privacy and disaster recovery? Choose retention before promising unlimited replay.

## 3. External API contract

Prefer deriving the supplier from the authenticated principal:

```http
GET /v1/bookings?updated_after=2026-11-29T10:00:00Z
                 &updated_before=2026-11-29T11:00:00Z
                 &checkin_from=2026-12-01
                 &checkin_to=2026-12-31
                 &status=CONFIRMED
                 &limit=200
                 &cursor=eyJ...
Authorization: Bearer <OAuth2 client-credentials token>
X-Correlation-Id: ...
```

Do not trust `supplier_id` in the URL or query. If business requirements retain `/suppliers/{supplier_id}/bookings`, authorize that path value against the token and include it in every storage predicate.

Example response:

```json
{
  "data": [
    {
      "booking_id": "bkg_123",
      "version": 17,
      "status": "CONFIRMED",
      "checkin_date": "2026-12-03",
      "updated_at": "2026-11-29T10:13:42.381Z",
      "property": {
        "supplier_property_id": "P-908"
      }
    }
  ],
  "page": {
    "next_cursor": "opaque-signed-token",
    "watermark_feed_seq": 918273,
    "has_more": true
  },
  "freshness": {
    "projection_as_of": "2026-11-29T10:59:57.125Z"
  }
}
```

Errors:

| Status | Meaning |
| --- | --- |
| `400` | Invalid range/filter/limit |
| `401` | Missing or invalid client identity |
| `403` | Valid identity lacks booking scope |
| `410` | Sync cursor older than feed retention (resync from a snapshot, then replay from its `as_of_feed_seq`), or browse cursor expired (restart the pass) |
| `429` | Quota exceeded, with `Retry-After` |
| `503` | Serving projection unavailable, or staler than the request's `max_staleness` (documented default); otherwise serve `200` with `projection_as_of` |

Use bounded ranges, for example:

- `limit`: 1–500.
- `updated` range: maximum 24 hours.
- `checkin` range: maximum 90 days.
- Cursor lifetime: a browse cursor long enough to finish a pass, for example 24 hours; a change-feed checkpoint as long as the feed retains its position, for example 30 days (section 4).

## 4. Cursor pagination and incremental synchronization

Offset pagination is incorrect for a changing data set and becomes increasingly expensive.

For **incremental synchronization**, page an immutable per-supplier change feed in **commit order**, not a mutable current-state table and not an insert-time sequence.

**Why an insert-time sequence skips changes:** a sequence/identity value is assigned at insert, not at commit. Transaction A gets 101, B gets 102, and B commits first. A reader returns 102 and the client checkpoints it; when A commits, 101 is behind the cursor and is never delivered. Fixing an upper bound on the first page does not prevent this.

**Preferred: commit-ordered `feed_seq`.** CDC (logical decoding or the binlog) delivers transactions in commit order; partition the CDC topic by `supplier_id` (or let the projector read the commit-ordered log directly). A single serial projector per partition assigns a contiguous `feed_seq` with `UNIQUE(supplier_id, feed_seq)` and commits batches serially, storing its source position (LSN/binlog offset) and last `feed_seq` in the same transaction as the batch. The unique constraint also fences a zombie projector after a rebalance. Because `feed_seq` N commits only after every lower value, nothing can appear behind a reader.

The opaque, signed cursor contains:

```json
{
  "tenant": "supplier-17",
  "filter_hash": "...",
  "after_feed_seq": 918000,
  "key_id": "cursor-key-2026-11"
}
```

Sign or encrypt the cursor. Validate tenant and filter hash on every page.

Query:

```sql
SELECT ...
FROM supplier_booking_change
WHERE supplier_id = :supplier_id
  AND feed_seq > :after_feed_seq
ORDER BY feed_seq
LIMIT :limit_plus_one;
```

Each response returns `watermark_feed_seq`, the supplier's last committed `feed_seq`: a closed watermark, so nothing at or below it can appear later. Each record includes `booking_id`, `version`, operation (`UPSERT`/`DELETE`), and current supplier-safe payload. Cancellations/deletions are explicit tombstones. The client stores the returned checkpoint only after applying the whole page. Delivery is at-least-once; clients dedupe by `(booking_id, version)`.

**Cursor expiry is separate from retention.** Token validity (signature, key rotation) is one clock; feed retention (for example 30 days) is another, and a checkpoint stays valid while its position is retained. A cursor older than retention returns `410 Gone`: the client resynchronizes from a snapshot export, whose `as_of_feed_seq` is read in the same database snapshot as its rows, then replays the feed from that watermark. Existing insert-sequence cursors cannot be mapped exactly; at cutover, answer them with `410` and stagger the resyncs by supplier.

**Alternative without CDC — PostgreSQL 13+ direct polling.** Add `txid xid8 NOT NULL DEFAULT pg_current_xact_id()`, index `(txid, sequence)`, and use `(txid, sequence)` as the cursor:

```sql
WHERE (txid, sequence) > (:txid, :seq)
  AND txid < pg_snapshot_xmin(pg_current_snapshot())
ORDER BY txid, sequence
LIMIT :n
```

- Ordering by `(txid, sequence)` is required; filtering by xmin while ordering only by `sequence` still skips. Counterexample: F (xid 700) inserts sequence 90 and stays open; G (xid 540) inserts 95 and commits; with xmin 550, the reader returns 95, and when F commits, 90 is behind the cursor.
- A long-running write transaction on the same server stalls the feed. Bound it with `idle_in_transaction_session_timeout` and, in PostgreSQL 17+, `transaction_timeout`; alert on the oldest transaction age. A stall is visible and recoverable; a skip is silent.
- `xid8` values survive physical replication and failover, but not logical migration or replatforming; then force a resync and re-baseline cursors.
- Sources: Tom Wang, "Transactional Outbox in Postgres: Polling vs CDC," https://tomcn.uk/news/2026-11-06-transactional-outbox-postgres-polling-vs-cdc (November 6, 2026), which also notes that Watermill's Postgres adapter keys on `(transaction_id, offset)`; PostgreSQL documentation for `pg_current_xact_id` and `pg_snapshot_xmin` (13+) and `transaction_timeout` (17+).

**Kafka-backed alternative:** the cursor is a vector of per-partition offsets read with `isolation.level=read_committed`, so consumers read only up to the last stable offset (LSO) and never pass an open transaction.

For a **current-state browse** such as future check-ins, keyset pagination on a unique indexed tuple such as `(checkin_date, booking_id)` is efficient, but do not call it a snapshot while rows can change. If strict snapshot semantics are required, persist a server-side/materialized snapshot or use a database snapshot token that remains valid across pages. Otherwise document weak traversal semantics and direct synchronization clients to the change feed. A client that bootstraps by browsing starts the feed from the first page's `watermark_feed_seq`, so any row that changed during the traversal still arrives through the feed.

Preferred external synchronization model:

```http
GET /v1/booking-changes?after=<opaque-cursor>&limit=500
```

Do not promise exactly-once delivery over HTTP. Promise ordered, replayable, at-least-once delivery and give clients stable deduplication identifiers (`booking_id`, `version`).

## 5. Target architecture

### Read the HLD as two flows, not one long request

**HLD means High-Level Design:** the major components, their responsibilities, and how information moves between them. The diagram below is a proposed solution, not a reproduction of Agoda's internal architecture.

There are two separate activities:

**Flow A: maintain the supplier copy in the background.** Customer checkout saves a booking and an outbox message together. CDC forwards committed messages into Kafka. A projector reads them and updates the supplier copy plus its progress checkpoint.

**Flow B: answer a supplier request.** Sunrise passes gateway and identity checks. The supplier API enforces its quota and reads the already-built copy. It does **not** run checkout, CDC, Kafka, or the projector as part of each request.

This distinction is the most important way to read the diagram. The background flow prepares the data; the request flow retrieves it.

### Diagram legend

- Boxes represent services/workers; cylinder-shaped nodes represent data stores.
- Solid arrows show calls or database access. A read arrow points from the caller to the store, even though the data comes back in the response.
- Dashed arrows show background change propagation; the customer and supplier do not wait for the entire propagation pipeline.
- A grouped database boundary marks writes that must commit together. It does not mean every component belongs to one giant transaction.
- The quota branch is a check: the API must receive permission before executing the serving-store query. It is not an optional side activity.

```mermaid
flowchart LR
    subgraph BookingDB[Booking OLTP transactional boundary]
        Primary[(Booking tables)]
        Outbox[(Outbox table)]
    end
    Checkout[Checkout / Internal Booking API] -->|same local transaction| Primary
    Checkout -->|same local transaction| Outbox
    Outbox -. CDC in commit order .-> Kafka[("Booking Change Log, partitioned by supplier_id")]
    Kafka -. booking events .-> Projector["Serial projector per partition (assigns feed_seq)"]
    subgraph ReadDB["Supplier read store (batch + checkpoint in one transaction)"]
        Serving[("Projection + change feed")]
        Checkpoints[("Checkpoint: source LSN + last feed_seq")]
    end
    Projector --> Serving
    Projector --> Checkpoints

    Supplier[External Supplier] --> Edge[WAF / API Gateway]
    Edge --> Auth[OAuth2 + mTLS / Policy]
    Auth --> API[Supplier Booking API]
    API --> Limiter[Per-supplier Quota]
    API --> Serving
    API --> Config[(Partner Config Cache)]

    Reconciler[Reconciliation Job] --> Primary
    Reconciler --> Serving
```

### Every component, in plain language

| Diagram component | What it does | Why it exists |
| --- | --- | --- |
| Checkout / Internal Booking API | Creates, changes, and cancels authoritative bookings | This is the existing business write path; suppliers do not write through the read API |
| Booking tables / Primary | Stores the trusted booking state, such as B101 being confirmed or cancelled | All derived copies must agree with these committed records |
| Outbox table | Stores a message about the booking change in the same local transaction | Prevents the gap where a booking saves but its change message is never durably recorded |
| CDC | Reads committed outbox changes from the database log and forwards them | Moves changes out of the primary without making checkout synchronously call every downstream component |
| Kafka booking change log | Retains change messages for consumers and replay; groups related messages by supplier | Buffers temporary consumer outages and provides an ordered processing path within each partition |
| Serial projector per partition | Reads events one at a time within its assigned partition, maps allowed fields, and updates the supplier store | Builds the partner-facing model and assigns safe feed sequence numbers |
| Projection + change feed | Stores both the latest supplier-safe booking view and immutable ordered changes | Latest state answers browse queries; change history lets a partner learn what changed since its last sync |
| Projection checkpoint | Records how far the worker has processed the source and assigned feed sequences | After a crash, the worker can resume safely rather than guess which changes it saved |
| External supplier | Sunrise's reservation software, which calls the API | This is the client whose local records must stay aligned with Agoda |
| WAF / API Gateway | Receives external traffic, routes it, and applies configured edge protections | Creates an external entry boundary; WAF means Web Application Firewall, not booking-level authorization |
| OAuth2 + mTLS / Policy | Validates client identity and permissions; mTLS can additionally validate a partner's certificate | Establishes which supplier and operations are allowed; OAuth2 client credentials suits machine-to-machine access |
| Supplier Booking API | Validates filters/cursors, applies tenant restrictions, and returns the external response contract | Keeps partner-facing behavior separate from internal booking implementation |
| Per-supplier quota | Decides whether this partner may make another request under its configured limits | Prevents one partner from consuming disproportionate capacity; range and execution limits still apply |
| Partner Config Cache | Holds frequently used partner settings, such as enabled status, quota plan, and schema policy | Avoids repeated configuration lookups; it is not the booking store and its refresh/revocation policy must be defined |
| Reconciliation job | Periodically compares source and derived records at meaningful cutoffs and repairs discrepancies | Detects missing/wrong data that transport retries alone cannot detect |

The authentication box represents a logical stage; it can be implemented at the gateway or service rather than requiring a separately deployed service. The worker checkpoint and serving data should share a transactional boundary, even if drawn as separate storage nodes.

### Walkthrough 1: a new booking reaches Sunrise

1. **Customer creates B101.** Checkout prepares the booking record and an event containing booking identity, supplier S17, version 1, and the change operation.
2. **Booking and outbox commit together.** Both save, or neither saves. If the booking transaction fails, do not emit a successful-booking event.
3. **The customer receives the checkout result.** For this propagation design, checkout does not wait for Kafka or Sunrise to download the record. Supplier-side reservation/payment steps belonging to checkout are outside this read-model discussion.
4. **CDC forwards the committed outbox event.** Database log position, or LSN, means "where this change is in the source log." LSN stands for Log Sequence Number.
5. **Kafka retains the message.** Using `supplier_id` as a partition key routes that supplier's changes to its assigned ordered stream. The source pipeline must preserve the intended source order; choosing a Kafka key alone cannot repair upstream reordering.
6. **The projector builds the supplier record.** It copies allowed fields and applies B101 version 1. It also appends a feed entry, for example sequence 101 for S17.
7. **The projector saves data and progress together.** The projection update, feed entry, and checkpoint commit atomically in the read store. Source-event deduplication and version checks make replay safe.
8. **Sunrise asks for its next changes.** The supplier API returns B101 from the read store after identity, quota, tenant, and cursor checks.
9. **Sunrise applies the result and saves its bookmark.** It must save the checkpoint only after the returned page has been applied durably.

**Why the delay?** Steps 4-7 run asynchronously. Immediately after checkout, the supplier copy may still show the previous state. This is the eventual-consistency trade-off, not proof that the booking failed.

### Walkthrough 2: Sunrise fetches a page

Suppose Sunrise has applied changes through sequence 100:

```http
GET /v1/booking-changes?after=<S17-checkpoint-for-100>&limit=200
Authorization: Bearer <Sunrise-token>
```

1. The gateway receives the request and routes it.
2. Authentication validates the token; policy establishes that the caller is S17 and may read bookings.
3. The API validates limits and the cursor. It must not accept an S18 cursor with an S17 token.
4. The quota check allows or rejects the request before the expensive read.
5. On the first page, the API captures the highest fully published sequence for S17, for example 120. It reads changes after 100 through 120 and keeps that upper bound in subsequent page cursors.
6. The response contains partner-safe changes, the next bookmark, and meaningful freshness information. New changes 121 onward wait for the next sync pass, keeping this pass bounded.
7. Sunrise applies each change using booking identity/version and then saves the returned checkpoint.

**No primary-database access is needed for this normal read.** The gateway, identity stage, and API are the request path; the background pipeline has already prepared the records.

### Walkthrough 3: a cancellation must not disappear

Checkout changes B101 to `CANCELLED`, version 2, and saves its outbox message. The pipeline updates the latest-state projection and appends a new feed record, for example S17 sequence 121.

Sunrise's next sync receives B101 version 2 and cancels its local reservation. It does not need to download all bookings and guess why B101 disappeared.

**Cancellation and deletion are different.** A cancellation normally remains an auditable booking with cancelled status. A permitted physical deletion requires a deletion marker, or tombstone, in the change feed so Sunrise can remove its old local copy. Both need identity/version and a documented retention policy.

### Two bookmarks that are easy to confuse

| Bookmark | Who uses it? | What it means |
| --- | --- | --- |
| Projector checkpoint | Agoda's background worker | "I have saved source events through this position into the read store" |
| Supplier sync checkpoint / cursor | Sunrise's API client | "I have applied supplier feed changes through this sequence" |

Sunrise does not consume the worker's raw database LSN as its public API contract. The API exposes its own opaque, tenant-bound feed bookmark.

The source pipeline must retain enough history for worker recovery, and the supplier feed must retain enough history for the supported partner-offline window. These are separate retention promises.

### Walkthrough 4: what happens when something fails?

| Failure | What the user or supplier sees | How recovery works |
| --- | --- | --- |
| Primary booking transaction fails | No successful booking commit for this operation | Booking and outbox roll back together; checkout handles the failure |
| CDC or Kafka delivery is unavailable | New supplier data becomes delayed while committed booking changes remain in the source | Recover from retained source history; watch lag and source-log storage pressure |
| Projector crashes before its read-store transaction commits | That batch is not published | Restart from the stored checkpoint and replay the batch |
| Projector commits but crashes before acknowledging Kafka | Messages may be delivered again | Event deduplication, booking-version checks, and atomic checkpoint updates prevent duplicate feed publication |
| Supplier API response is lost | Sunrise cannot assume it received/applied the page | Retry from its last durable checkpoint and deduplicate repeated booking versions |
| Read store is unavailable or too stale | A documented unavailable/too-stale response when the freshness contract cannot be met | Recover the serving path; do not silently send all supplier reads to checkout's primary |
| A mapping bug produces wrong supplier records | HTTP may still return success despite incorrect data | Fix the mapper, reconcile, and replay/backfill with controlled versioning; retries alone do not fix a deterministic bug |

The outbox and Kafka are not unlimited safety nets. If delivery remains broken long enough to exceed log retention or exhaust storage, intervention and coordinated recovery are required.

### Why the boxes are separate

**Outbox versus Kafka:** The outbox makes recording a booking and its pending message atomic inside one database. Kafka distributes and retains published events. A normal database transaction cannot also guarantee an independent Kafka write without additional coordination; that is why simply "save the booking, then publish" has a failure gap.

**Latest projection versus change feed:** The projection answers "What is B101 now?" The feed answers "What changed since my last download?" Overwriting the current row is not enough to guarantee that a supplier sees intermediate changes or deletions.

**Projector versus supplier API:** The projector prepares data continuously; the API reads it when requested. Separating them keeps partner request latency independent of processing every source event on demand.

**Reconciliation versus retry:** Retry repeats interrupted work. Reconciliation checks whether the result is actually right, including omissions or mapping bugs.

### The trade-off and the simplest way to explain it

The full design adds workers, logs, a read store, checkpoints, and operational work. In return, suppliers get an independent, recoverable reading path and a stable external schema. It does not eliminate every checkout risk: outbox writes and source-log retention still consume primary resources and must be monitored.

At roughly 100 requests/minute, explain a simpler first phase before proposing the full pipeline: tenant-safe API, bounded indexed queries, quotas, and a monitored read replica where freshness permits. Introduce the dedicated read model when stronger isolation, change-feed guarantees, or contract independence justify its cost.

**Plain-language interview explanation:**

> Customer bookings stay in the main database. Every committed booking change also records a message. Background workers use those messages to maintain a supplier-safe copy and a numbered change history. Suppliers read only that copy, using their own identity and a bookmark. We monitor how far behind the copy is and reconcile it against the main records. This protects the checkout read workload and makes supplier sync recoverable, at the cost of some delay and more components.

### Why a CDC-fed read model

- Protects booking writes from external reads.
- Gives the external contract an independent schema and retention policy.
- Precomputes supplier-safe fields and redaction.
- Enables replay, backfill, and reconciliation.
- Scales reads independently.
- Makes lag observable as a product contract.

The cost is eventual consistency and extra operational components. That is acceptable if the freshness SLA allows it.

### CDC bootstrap and cutover

Do not start CDC after an uncoordinated backfill; that creates a missing or duplicated handoff window.

1. Capture a source log position/LSN and start retaining changes from it.
2. Take a database-consistent snapshot at that position.
3. Load the projection idempotently, preserving booking versions and tombstones.
4. Replay CDC from the captured position and catch up to the live head.
5. Reconcile counts, versions, and checksums before shadow/canary reads.
6. Retain source logs and deletion tombstones until every backfill partition is complete and verified.

Repeatable backfill checkpoints and version-conditional upserts make restart safe.

## 6. Read replica versus dedicated read model

### Read replica

Good first phase when:

- Traffic and query complexity are low.
- External schema closely matches internal data.
- Seconds of lag are acceptable.
- The team needs a fast, low-risk migration away from the primary.

Risks:

- Still shares schema, database cluster, and operational failure domain.
- External query/index needs can burden replication.
- Replica lag can become unbounded during incidents.
- Internal schema changes leak into an external contract.
- Redaction and denormalization become awkward.

### CDC-fed projection

Prefer for the durable target when:

- External clients require stable contracts.
- Retention/query shape differs from OLTP.
- Tenant-safe denormalization is needed.
- External availability should not follow checkout database availability.
- Replay and reconciliation matter.

Staff-level recommendation:

> I would migrate traffic from the primary to a read replica first if time-to-safety is urgent, then build the CDC projection as the stable boundary. The migration trigger is not API QPS alone; it is query impact, schema coupling, lag incidents, or external-SLA requirements.

## 7. Data model and indexes

Current-state projection:

```sql
CREATE TABLE supplier_booking_projection (
    supplier_id         BIGINT      NOT NULL,
    booking_id          UUID        NOT NULL,
    booking_version     BIGINT      NOT NULL,
    status              TEXT        NOT NULL,
    checkin_date        DATE        NOT NULL,
    checkout_date       DATE        NOT NULL,
    updated_at          TIMESTAMPTZ NOT NULL,
    source_event_id     UUID        NOT NULL,
    deleted             BOOLEAN     NOT NULL DEFAULT FALSE,
    payload             JSONB       NOT NULL,
    PRIMARY KEY (supplier_id, booking_id)
);

CREATE INDEX supplier_booking_updated_idx
    ON supplier_booking_projection
       (supplier_id, updated_at, booking_id);

CREATE INDEX supplier_booking_checkin_idx
    ON supplier_booking_projection
       (supplier_id, checkin_date, booking_id)
    WHERE deleted = FALSE;
```

Idempotent projection update:

```sql
INSERT INTO supplier_booking_projection (...)
VALUES (...)
ON CONFLICT (supplier_id, booking_id) DO UPDATE
SET ...
WHERE EXCLUDED.booking_version >
      supplier_booking_projection.booking_version;
```

For immutable changes:

```text
supplier_booking_change(
  supplier_id,
  feed_seq,          -- UNIQUE(supplier_id, feed_seq); contiguous, commit-ordered
  booking_id,
  booking_version,
  operation,
  changed_at,
  payload
)
```

Partition large change history by time, optionally subpartition/hash by `supplier_id`. PostgreSQL unique indexes on a partitioned table must include the partition key, so with time partitions also fence the projector with a conditional checkpoint update (`WHERE last_feed_seq = :expected`). Archive old immutable changes to object storage according to contract.

Use database row-level security only as defense in depth. Correct tenant predicates and service authorization remain mandatory.

## 8. Replication, partitioning, and sharding

At 100 requests/minute:

- One multi-AZ relational primary plus replicas is enough for the serving store in most cases.
- Use connection pooling and stateless API replicas.
- Partition history by month if retention and maintenance justify it.
- A supplier-leading index provides tenant locality.

Define sharding triggers:

- Working set no longer fits the chosen database/IO budget.
- Write or compaction throughput saturates despite vertical tuning.
- A single tenant causes unacceptable noisy-neighbor impact.
- Recovery/maintenance windows exceed SLO.
- Geographic/data-residency requirements demand placement.

If needed, shard by `hash(supplier_id)` for isolation and routing. A supplier with disproportionately large volume may require dedicated placement or a composite shard key. Do not shard by booking ID if the primary query always starts with supplier.

Replication policy:

- Synchronous multi-AZ replication for the serving primary where supported.
- Asynchronous read replicas for scale.
- Route reads only to replicas whose lag is within the API freshness budget.
- On excessive lag, either route to the serving primary, return a declared stale response, or fail with `503`; never silently violate the contract.
- RPO/RTO by data class: the booking OLTP needs RPO ≈ 0 through synchronous/quorum replication and RTO in minutes; the supplier read store is derived, so recovery is a snapshot plus CDC replay and RTO is the catch-up time.

## 9. Authentication and tenant isolation

Recommended:

- OAuth 2.0 client credentials for scoped API authorization.
- mTLS for partner identity and transport-level trust where operationally feasible.
- Short-lived access tokens, rotated client credentials/certificates, and a revocation process.
- Scopes such as `bookings.read`, field-level policy, and supplier identity bound to the token.
- WAF, request-size/range limits, audit logs, and per-client anomaly alerts.
- Encrypt data in transit and at rest; tokenize or omit unnecessary guest PII.

Every cache key, query, metric label policy, audit record, and cursor must preserve the tenant boundary. Avoid high-cardinality raw supplier/booking IDs in general metrics; use controlled labels and trace attributes.

## 10. Rate limiting and overload

A token bucket admits up to `B + r·T` requests over a window `T` (burst plus refill) and is not aligned to a billing day, so it cannot enforce a hard daily quota. Layer the controls:

1. Hard daily quota, where the contract has one: an atomic counter per `(supplier_id, billing_day)`, with the day computed in the contract's timezone. Reserve before executing, commit on success, release on our own failure; lease budget chunks to instances/regions (unused leases expire or return to the pool) to avoid a hot counter; reconcile against metered usage.
2. Token buckets only for per-second smoothing: global API capacity, per-supplier contract rate, per-endpoint cost.
3. Per-supplier concurrency limit for expensive exports/ranges.

Return:

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 10
X-RateLimit-Limit: 120
X-RateLimit-Remaining: 0
```

When the daily quota is exhausted, `Retry-After` points to the start of the next billing day.

Protect the database with:

- Maximum page/range size.
- Query timeout.
- Bounded API worker/connections.
- Admission control before the database.
- Load shedding for noncritical export operations.

## 11. Caching

For incremental booking queries, a response cache often has low value because cursors and time windows are high-cardinality and freshness-sensitive.

Cache:

- Partner configuration and policy.
- Token introspection/JWKs with safe expiry.
- Schema/reference data.
- Possibly common first-page future check-in queries for 15–60 seconds if measured hit rate justifies it.

Cache key must include:

```text
API version
supplier identity
normalized filters
authorization/data-shape version
cursor or snapshot watermark
```

Never omit supplier identity. Add TTL jitter to avoid synchronized expiry. Use single-flight/request coalescing for expensive misses. Treat Redis loss as a performance event, not a correctness event.

## 12. Critical flows

### Booking update to external availability

1. Internal booking transaction commits booking and outbox row atomically.
2. CDC publishes an event with booking ID, version, supplier, and operation.
3. Projector validates schema and applies only a newer version.
4. In the same transaction, the projector appends the change with the next `feed_seq` and advances its checkpoint (source position + last `feed_seq`).
5. API reports `projection_as_of` so freshness is observable.
6. Reconciliation compares authoritative and projected counts/versions and repairs gaps.

### Supplier incremental sync

1. Gateway authenticates client and derives supplier.
2. Rate limiter admits request.
3. API verifies cursor signature, tenant, and filter hash, and that the position is still retained (otherwise `410`).
4. API queries by `(supplier_id, feed_seq)` for sync or by a keyset tuple for browse.
5. API returns records, next cursor, `watermark_feed_seq`, and `projection_as_of`.
6. Supplier applies records idempotently and persists checkpoint.

## 13. Failure scenarios

| Failure | Behavior |
| --- | --- |
| Booking DB unavailable | Existing projected reads continue; new changes pause. Freshness alerts fire. |
| CDC/Kafka lag | API exposes lag; alert before SLA breach; scale/recover consumers; do not fabricate freshness. |
| Poison event | Quarantine to DLQ with event identity, alert, continue partition only if ordering/correctness policy permits; repair/replay after fix. |
| Projector crashes after DB write before acknowledgment | Event redelivers; version check makes it idempotent. |
| Serving replica lags | Remove it from eligible reads; route or fail according to freshness policy. |
| Cache unavailable | Bypass with bounded load; rate-limit to protect store. |
| Supplier retries page | The same `after_feed_seq` returns the same records in the same order, possibly followed by newer ones; duplicates are safe because clients dedupe by `(booking_id, version)`. Current-state browse follows its separately documented consistency contract. |
| Zombie projector after rebalance | `UNIQUE(supplier_id, feed_seq)` or the conditional checkpoint update rejects its batch; only the current owner advances the feed. |
| Cursor tampered or reused by another tenant | Signature/tenant validation rejects it. |
| Deployment changes event schema | Compatibility check in CI; dual-read/write or tolerant consumer; canary and rollback. |

## 14. Production-readiness tests

Give a layered answer, not just “unit and integration tests.”

### Unit

- Filter/range validation.
- Cursor encode/decode, expiry, tenant and filter binding.
- Authorization policy.
- Version comparison and tombstones.
- Rate-limit cost calculation.

### Component/integration

- API plus real database/container.
- Keyset pagination under concurrent inserts/updates.
- Commit-order feed: transaction A gets the lower insert sequence but commits after B has been read and checkpointed; A's change is still delivered (an insert-time sequence fails this test).
- Outbox/CDC/projector replay and duplicate events.
- Replica-lag routing.
- OAuth/mTLS and cross-tenant negative tests.

### Contract

- OpenAPI compatibility checks.
- Consumer-driven contracts with representative suppliers.
- Event schema compatibility and fixtures from production-like payloads.

### End-to-end

- Create/update/cancel a booking, observe it through the external API, and verify PII redaction.
- Restart components at each step and prove recovery.
- Backfill/rebuild a projection and compare checksums.

### Performance and resilience

- Burst beyond 100 requests/minute and verify `429`, latency, and database protection.
- Large but valid ranges/pages.
- CDC backlog catch-up.
- Database failover, replica lag, cache loss, Kafka partition movement, and poison events.
- Soak tests for connection and memory leaks.

### Security

- Supplier A attempts Supplier B's ID/cursor.
- Expired/revoked token and certificate.
- Cursor tampering, injection, excessive ranges, PII/log leakage.
- Dependency and secret-rotation tests.

### Release

- Shadow reads from old and new paths.
- Compare payloads/checksums and lag.
- Canary by internal partner, then low-risk suppliers.
- Feature flag with immediate rollback.
- SLO/error-budget gates and a reconciliation report before full cutover.

## 15. Metrics and SLOs

Example:

- Availability: 99.9% monthly.
- p95/p99 API latency: <200/<500 ms for ordinary pages.
- Projection freshness: 99% of changes visible within 30 seconds.
- Zero cross-tenant access.
- Reconciliation divergence below an explicit threshold and repaired within an hour.

Metrics:

- Requests, latency, status and throttles by endpoint/client tier.
- Projection end-to-end lag and oldest unprocessed event.
- Event duplicate, out-of-order, DLQ, and replay counts.
- Replica lag, connection pool, query latency, and rows scanned.
- Cursor invalidity and `410` resyncs (cursors older than retention).
- Reconciliation mismatch age/count.

---

# Part B — Variant: vendor search service with one-hour validity

**What was asked:** Improve a service that calls multiple vendors, aggregates/stores their results, and returns data valid for one hour. Discuss caching and database fallback, expiration stampedes, vendor separation, indexes, authentication, and vendor-specific code.

**Respective source:** [Vendor search service — LeetCode 8540150](https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h). [Individual solution](individual-solutions/round2/03-vendor-search-one-hour-cache.md) · [Source audit](14-browser-source-audit.md#3-vendor-search-service).

**Source boundary:** One-hour validity is reported. Exact vendor count, traffic, stale-serving permission, and architecture below are design assumptions. Unlike Part A, the platform fetches results **from vendors**, rather than vendors fetching bookings from the platform.

## 1. Requirements and semantics

A service calls several vendors, normalizes and aggregates results, stores them, and returns them. Results remain valid for one hour.

### Beginner story: reuse an answer, not its age

Nila searches Bangkok–Singapore. V1 answered at 10:00 and V2 at 10:10. At 10:55,
the API combines both answers. V1 still expires at 11:00: combining or copying it
does not restart its one-hour clock.

**Actors:** Nila, Search API/orchestrator, refresh workers, vendor connectors,
independent vendors, and operators. **Scope:** collection, caching, fallback,
refresh, and supplier-specific code. **Excluded:** owning airline seats and
implementing all of checkout. Revalidation is the handoff to that separate system.
The source describes review topics, not the complete original code/diagram; ask
whether each suspected flaw is actually present.

| Term | Meaning here |
| --- | --- |
| Canonical key | Normalized identity of every input that changes the search answer |
| Snapshot / provenance | Saved answers / the vendor and observation that produced each answer |
| TTL / freshness | Cache retention setting / whether the business still permits reuse |
| Single-flight / lease | Share one refresh / temporary permission to perform that work |
| Fencing | Reject writes from an old refresher after its ownership expires |
| Bulkhead / circuit breaker | Bound one vendor's resource use / temporarily stop calls to a failing vendor |

### Understand the risks before choosing Redis

| Issue: meaning and example | Impact | Fix and trade-off |
| --- | --- | --- |
| Incomplete key: omit passenger ages, then reuse an adult fare for a child | Wrong price or private-fare disclosure | Include all answer/visibility dimensions; larger keys reduce reuse but preserve correctness |
| Stampede: many requests see the same expiry and all refresh | Vendor overload and quota waste | One leased refresher per key, bounded waiters, refresh-ahead; requires coordination |
| Stale owner: worker A pauses, B refreshes, then A overwrites B | Apparently fresh cache contains older answers | Conditional write by observation/version and ownership epoch; a lease alone is insufficient |
| Fallback hides age: an old DB row is presented as live availability | Misleading choices and failed bookings | Read freshness metadata on both cache and DB paths; stale fallback needs explicit product permission |
| Vendor-specific branches and one shared connection pool | A new vendor breaks unrelated logic; one hung vendor blocks all | Inject connectors with separate budgets/pools; more adapters and tests to maintain |
| Timeout treated as “no results” | Outage becomes a cached empty answer | Classify valid empty responses separately from errors; negative cache only the former |

Clarify:

- Does “valid for one hour” mean a hard business guarantee or maximum cache age?
- May stale results be shown with a warning if suppliers fail?
- Are partial results acceptable?
- Is price/availability revalidated before booking? It should be.

Invariant:

> Cached search data is advisory. Booking must revalidate price and inventory against the authoritative owner.

## 2. Cache key

Canonicalize all result-affecting dimensions:

```text
search:v3:
  market
  origin/destination or property/destination
  check-in/check-out or departure/return dates
  occupancy/passenger mix and ages
  cabin/room criteria
  currency
  locale if content differs
  membership/eligibility segment
  normalized filters
  supplier-set/config version
```

Sort unordered filters, normalize case/time zones/airport aliases, and hash the canonical representation. A missing dimension creates data leakage or incorrect reuse.

## 3. Cache and persistent fallback

Use:

- Redis for hot aggregated results.
- Durable result/snapshot store for recovery, analytics, and stale fallback.
- Explicit `fetched_at`, `fresh_until`, and `stale_until`.

Policy example:

- Fresh: 0–60 minutes.
- Stale-while-revalidate: 60–90 minutes if business permits.
- Beyond 90 minutes: do not present as live availability.
- Booking always reprices/revalidates.

Keep the logical freshness boundary fixed: for a hard one-hour contract, `fresh_until = fetched_at + 60 minutes`. Spread refresh work with jittered **refresh-ahead scheduling**, and keep physical cache retention separately through `stale_until`; never extend “fresh” validity to 65 minutes by randomizing the business TTL.

For a merged answer, preserve per-vendor observation times. Its whole-snapshot
fresh boundary cannot exceed the earliest included offer/vendor boundary unless
the API explicitly filters or marks expired constituents. A database read at
11:05 does not make V1's 10:00 answer fresh. Below, “TTL jitter” means refresh
scheduling or physical retention jitter, not extending the hard validity limit.

Persistent fallback is not automatically safe. Return stale data only with:

- Data age in the response.
- A product-approved stale limit.
- Supplier/status indication where relevant.
- No claim that inventory is bookable.

## 4. Prevent cache stampedes

- In-process or distributed single-flight per canonical key.
- Short lease around refresh; lease expiration prevents deadlock.
- Serve stale while one owner refreshes.
- Add TTL jitter.
- Proactively refresh high-demand keys before expiry.
- Bound refresh concurrency globally and per supplier.
- Negative-cache valid “no results” responses briefly, but not transient failures.

## 5. Vendor connector boundary

```text
SearchOrchestrator
  -> SupplierRegistry
      -> SupplierConnector interface
          -> VendorAConnector
          -> VendorBConnector
```

Each connector owns:

- Authentication/signing.
- Protocol and payload translation.
- Supplier-specific timeout/retry/quota policy.
- Normalization and error classification.
- Supplier observability.

The orchestrator owns:

- Search plan and deadline.
- Parallel execution.
- Partial-results policy.
- Aggregation/deduplication.
- Cache/persistence.

Do not let connectors write directly to the shared cache or booking database.

Each connector also publishes a versioned **capability manifest** — holds, cancellation, revalidation, push/webhooks, rate and daily caps, timeouts, currencies, idempotency support — so the orchestrator and booking flow read capabilities instead of hard-coding supplier branches. A new connector or manifest change passes sandbox certification (contract tests against the supplier sandbox, including error, timeout, and duplicate cases) before a production canary.

### Read this HLD as a request path plus a refresh path

The text tree above describes code responsibilities, not a compulsory separate
service for every box. The following walkthrough connects it to the stores in
section 3 and the durable model in section 7:

| Component / arrow | Responsibility and authority |
| --- | --- |
| Client → orchestrator | Synchronous authenticated search; validate inputs and form the canonical key |
| Orchestrator → Redis | Read a hot snapshot and its age/coverage; Redis is a replaceable serving copy |
| Orchestrator → persistent snapshot store | On cache loss/miss, read saved vendor observations; this is recovery evidence, not authoritative inventory |
| Orchestrator → registry → connectors | Resolve enabled vendors and call their protocol adapters under deadlines/quotas; the registry describes capabilities, not fares |
| Connector → vendor → orchestrator | Fetch source offers, translate errors, return normalized answers with source identity/time; vendors own live price/stock |
| Orchestrator → snapshot store → cache | Persist an identified refresh result, then publish a version-checked cache copy; a failed cache write can be repaired from storage |
| Refresh owner → background work | Refresh ahead or continue useful late tasks; client response need not wait for every vendor |

**Happy path:** authenticate Nila, find a fresh snapshot, and return it
synchronously. Near expiry, one worker refreshes it in the background. On a cold
miss, admitted parallel connector calls build a snapshot; section 6's asynchronous
contract lets Nila poll partial results rather than wait indefinitely.

**Failure/recovery:** if Redis disappears, load a still-valid durable snapshot
under admission limits. If none qualifies, run one bounded refresh or return
unavailable/partial according to policy. If a refresher dies, its lease expires;
another resumes, while fencing rejects the old worker's later write. If one vendor
times out, preserve missing-vendor metadata and allow healthy vendors to finish.
Do not blindly reissue every vendor call for every cache miss during recovery.

**Consistency trade-off:** search copies may lag and coverage may be partial;
only the vendor can establish bookability at checkout. Durable snapshots improve
recovery but require a retention/repair policy; Redis alone is simpler but loses
recoverable state when it is the only copy.

## 6. Call pattern

- Fan out in parallel, not sequentially.
- Set a total client deadline and smaller per-supplier budgets.
- Use per-supplier bulkheads, concurrency caps, and circuit breakers.
- Enforce a supplier's hard daily cap with an atomic counter per `(supplier_id, billing_day)` in the supplier's contractual timezone: reserve → commit/release, lease budget chunks to instances/regions, and reconcile against supplier-reported usage. Token buckets only smooth the per-second rate. Keep reserved capacity for booking revalidation, which is more valuable than speculative search.
- Return useful partial results by the client deadline.
- Let selected background tasks finish if late results have value and store them for later reads.
- Cancel work that no longer has business value.

### Asynchronous search contract

```http
POST /v1/searches                         # 202 Accepted + search_id + Location
GET  /v1/searches/{search_id}?cursor=...  # 200: results since the cursor + completeness
```

```json
{
  "status": "PARTIAL",
  "suppliers_total": 20,
  "suppliers_responded": 17,
  "missing": [
    {"supplier_id": "sup-4", "reason": "TIMEOUT"},
    {"supplier_id": "sup-9", "reason": "CIRCUIT_OPEN"},
    {"supplier_id": "sup-12", "reason": "QUOTA_EXHAUSTED"}
  ],
  "results": ["..."],
  "next_cursor": "opaque-signed-token"
}
```

Clients poll with `next_cursor` until `status` is `COMPLETE` or the search deadline passes. While results are partial, label prices "from" or "cheapest found", never "lowest".

## 7. Indexing durable results

Possible normalized model:

```text
search_snapshot(search_key, version, created_at, fresh_until, completeness)
offer(snapshot_id, canonical_item_id, supplier_id, total_price, currency,
      availability, attributes, supplier_offer_token, observed_at)
```

Indexes:

- `(search_key, created_at DESC)`.
- `(snapshot_id, canonical_item_id, total_price)`.
- Supplier-offer identity for idempotent upsert.

For high-volume search, object storage or a document/wide-column store may hold complete snapshots while Redis/search indexes serve hot reads.

## 8. Vendor outage

- Open circuit after a measured threshold.
- Use the last valid snapshot within the stale policy.
- Return `200` with `status: "PARTIAL"` and completeness metadata, for example `suppliers_total: 20`, `suppliers_responded: 17`, and `missing[]` with reasons such as `CIRCUIT_OPEN`.
- Avoid retry storms.
- Continue probing with limited half-open requests.
- Alert on business coverage, not only HTTP errors.

## 9. Learn this family

The [original vendor-search report](https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h)
is prompt evidence. These recorded implementation references are **learning,
not proof that the interviewer required these technologies**:

- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): why a paused lease owner must not overwrite a newer refresh.
- [RFC 9110 §15.3.7](https://www.rfc-editor.org/rfc/rfc9110#section-15.3.7): why partial vendor coverage uses metadata with `200`, not range-response `206`.
- [SRE alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): how to alert on freshness/coverage impact rather than merely successful HTTP responses.

---

# Part C — Variant: review a flight search and booking platform

**What was asked:** Improve an existing flight search/booking design and its API, addressing freshness, supplier failures, pagination, downstream-call reduction, deduplication, and booking correctness. Explain QA and review the supplied code; this is not one uniquely specified greenfield architecture.

| Respective source | What that report contributes | Individual solution |
| --- | --- | --- |
| [Flight platform review — LeetCode 8576144](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) | Round 2 existing-HLD/contracts review, external failures, QA, and supplier/HTTP code review | [Flight platform review](individual-solutions/round2/02-flight-search-booking-platform-review.md) |
| [Improve a flight aggregator — LeetCode 8487700](https://leetcode.com/discuss/post/8487700) | Freshness, caching, pagination, batching, deduplication, authentication, and double-booking prevention | [Improve flight aggregator](individual-solutions/round2/09-improve-flight-aggregator.md) |
| [Flight booking platform — Reddit](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) | Contention, payments, failures, and synchronization with aggregators | [Flight booking system](individual-solutions/round2/11-flight-booking-system.md) |
| [Booking/data-fetching review — LeetCode 7082771](https://leetcode.com/discuss/interview-experience/7082771) | Existing architecture, REST/authentication, code review, and QA | [Booking/data-fetching review](individual-solutions/round2/12-booking-data-fetching-design-code-review.md) |

**Source boundary:** These are related review prompts with different emphasis. The 20–200 suppliers and one-hour validity in LeetCode 8576144 belong to its separate Round 3 question, covered in [the flight aggregation solution](individual-solutions/round3/01-flight-search-20-200-suppliers.md), not mandatory constraints for every review here. See the [source audit](14-browser-source-audit.md#2-ic5-flight-platform-and-20200-supplier-architecture).

## Beginner story and review boundaries

Maya sees two Bangkok–Tokyo offers for the same itinerary. One includes baggage;
the other does not. A clean-looking search list is not yet a safe purchase:
after selection, the supplier may change the fare, or ticketing may succeed while
its response disappears.

**Actors:** customer, Search API/planner, supplier adapters, airlines/aggregators,
booking workflow, payment provider, and QA/recovery operators. **Scope:** review
contracts, search correctness, booking contention, failures, and supplied code.
**Excluded:** building airline inventory or assuming a complete original artifact
is available. For the booking/data-fetching report, first ask who retrieves the
data and whether they browse or synchronize; do not assume it is flight discovery.

| Term | Translation |
| --- | --- |
| Itinerary / fare terms | Journey segments / baggage, refund, change and other purchase conditions |
| Offer token / PNR | Supplier reference to an offer / supplier reservation locator |
| Revalidation | Ask the selected supplier whether price and stock still hold |
| Idempotency / request hash | One operation identity across retries / proof it is the same request |
| Authorization / capture | Reserve spending capacity / collect the money |
| Saga / unknown / reconciliation | Durable cross-service steps / unresolved external result / establish and repair it |
| DTO / DI / Strategy | Stable response model / supplied dependencies / replaceable vendor behavior |

### Each review variant has a different first question

- **8576144, platform review:** trace existing search and purchase calls, then test
  dependency failures and contract behavior. The source reports QA and code review,
  not a prescribed target deployment.
- **8487700, incomplete aggregator:** inspect stale offers, shifting pages, redundant
  downstream calls, comparable-fare grouping, and duplicate purchase identities.
  Its 10M DAU belongs to payment Round 3, not this search.
- **Reddit flight booking:** trace contention and supplier/payment synchronization.
  A local lock prevents duplicate local work, not two supplier reservations.
- **7082771, data-fetching/code review:** trace an authorized bounded read and one
  dependency failure. A timeout must not become an empty successful page; batch
  enrichment avoids N+1 calls (one extra call per returned row).

### Key issues: example, consequence, remedy

| Meaning / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Same flight number, different baggage/refund terms merged | Customer sees a false cheapest comparison | Group by itinerary **and** terms; keep provenance, at the cost of more visible groups |
| Mutable ranked results paged by offsets | A cheaper late arrival shifts records and skips a page entry | Pin a result snapshot/version with a stable tie-breaker; retained versions use storage |
| Cached offer accepted as inventory | Fare changed or stock sold before purchase | Revalidate and obtain explicit consent for a new price; adds checkout latency |
| New supplier reference after a confirmation timeout | Two real bookings or charges | Persist one attempt/ref, resolve unknown before a new attempt; user may wait in Processing |
| Catch-all exception returns `[]` | Supplier outage appears to be no availability/bookings | Typed failures and completeness metadata; caller must handle partial/unavailable outcomes |
| Repository created in handler and supplier branches mixed with orchestration | Hard to inject faults or safely add a vendor | DI, explicit DTOs, connector Strategy, contract/failure tests; do not invent defects without inspecting code |

## HLD walkthrough: search and purchase are separate flows

Use this **practice sketch**, not a reconstruction of any supplied interview diagram:

```text
Customer -> Search API -> cache / bounded planner -> connectors -> suppliers
                            <- comparable normalized offers <-
Customer -> Booking API -> durable booking steps -> supplier + payment APIs
                            -> booking state + outbox -> downstream readers
Recovery workers -> known supplier/payment references -> conditional step updates
```

Search API owns validation and result/session access; cache stores derived answers.
The planner chooses useful calls; connectors translate/authenticate each vendor.
Suppliers own live fares/reservations. Normalization preserves commercial terms
before deduplication/ranking; it does not manufacture inventory.

Booking API binds retry identity and loads a server-held offer. Its durable store
owns local progress; supplier confirmation owns the external reservation, and
the PSP owns its reported payment effect. Outbox is written with local state;
asynchronous consumers synchronize views or notify users. Recovery workers query
known references and apply version-checked transitions, rather than starting
another purchase.

**Happy path:** search returns cached/live comparable offers; Maya selects one;
booking reprices, holds if supported, authorizes, confirms, and captures according
to contract. Section “Booking path” details the policy choices. A supplier
reservation/PNR is not always an issued ticket: track ticketing deadlines/status
when the supplier distinguishes them.

**Failure/recovery:** a failed search supplier yields explicit partial coverage.
A booking timeout yields supplier/payment unknown, not a retryable new purchase.
After local confirmation, event delivery may wait because the outbox survives
the crash. Reconciliation compares supplier confirmations with local state.
Search is advisory/eventually consistent; each local booking transition is atomic,
but supplier, payment, and local state are not one global transaction.

## Search path

- Normalize request and form a canonical key.
- Read recent aggregated cache/search index.
- Query selected suppliers in parallel for missing/stale coverage.
- Normalize, deduplicate, and rank comparable offers.
- Return partial/incremental results if allowed.
- Retain supplier offer tokens and timestamps for revalidation.

## Booking path

Never book directly from cached search state:

1. Client selects an offer and sends `POST /bookings` with an idempotency key; the server binds the key to a canonical request hash before any external call.
2. Booking service loads the offer snapshot and validates ownership/expiry.
3. Supplier connector reprices/revalidates inventory. On `PRICE_CHANGED`, never auto-accept: return the new quote (`quote_id`, total, `expires_at`) and require explicit customer consent (the client resubmits with the new `quote_id`). A Product/Finance honor-or-reprice policy decides when a change within tolerance is absorbed instead.
4. Create supplier hold/reservation if supported.
5. Authorize payment.
6. Confirm with supplier and persist the local booking state.
7. Publish through an outbox.
8. Reconcile `UNKNOWN` supplier/payment outcomes asynchronously.

Exact ordering depends on supplier capabilities (the capability manifest in Part B) and financial policy. State the trade-off:

- Payment first risks refund/void if supplier confirmation fails.
- Supplier first risks an unpaid reservation or hold expiry.
- A supplier hold plus payment authorization before final confirmation is ideal when supported.

Prevent duplicate booking through:

- Client idempotency key scoped to customer/operation and bound to a canonical request hash. Missing key: `400 IDEMPOTENCY_KEY_MISSING`; same key with a different payload: `422 IDEMPOTENCY_KEY_REUSED`; original still running: `409 REQUEST_IN_PROGRESS` with `Retry-After`; same key and payload after completion: replay the stored response. These codes align with `draft-ietf-httpapi-idempotency-key-header-09` (IETF Internet-Draft, published November 21, 2026, expires May 25, 2027; a draft, not a standard).
- Stable downstream idempotency key reused on retry.
- Unique local constraint on `(customer_id, idempotency_key)`.
- Durable booking state machine; no blind retry after an unknown downstream outcome.
- Domain conflicts use separate problem+json codes, such as `409 OFFER_STALE`, `409 INVALID_STATE_TRANSITION`, and `422 NO_VALID_PRICE`; clients branch on `code`, not on the HTTP status alone.

## HTTP corrections

```http
POST /v1/searches                 # asynchronous search: 202 + search_id (Part B, section 6)
GET  /v1/searches/{id}            # partial or final results + completeness metadata
GET  /v1/searches/{id}/events     # SSE incremental result stream
POST /v1/bookings                 # create booking, Idempotency-Key required
GET  /v1/bookings/{id}
POST /v1/bookings/{id}/cancellations
```

## Existing-HLD review checklist

- Is the search cache incorrectly treated as authoritative inventory?
- Can two booking workers confirm the same local inventory?
- Does every downstream call have a timeout and idempotency policy?
- Is supplier-specific logic isolated?
- Are payment and supplier unknown states represented?
- Are events emitted atomically with state through an outbox?
- Is PII/payment data minimized?
- Can workflows resume after process loss?
- Is there reconciliation against supplier confirmations?

## Learn the flight-platform review family

The four original reports above are evidence of their respective review emphases.
These implementation references are **not source diagrams or required technologies**:

- [Saga pattern](https://microservices.io/patterns/data/saga.html): connect booking/payment partial success to compensation and forward recovery.
- [Stripe payment holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): distinguish authorization, capture, and expiry; airline ticket deadlines remain separate.
- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests): understand retry response replay; supplier retry guarantees must be checked separately.
- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): reason about reads, mutations, and truthful failure/partial-result contracts.

---

# Part D — Variant: e-commerce product collector for 100+ vendors

**What was asked:** Given a product ID, fetch and aggregate product information from 100+ vendors; the data expires every hour.

**Respective source:** [Product information collector — Hello Interview](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda). [Individual solution](individual-solutions/round2/10-ecommerce-product-collector.md) · [Source audit](14-browser-source-audit.md#10-product-data-aggregator).

**Source boundary:** The vendor count and hourly expiry are stated. Scheduled ingestion, entity resolution, crawling policies, and storage choices below are proposed implementation decisions, not additional source requirements.

The connector, freshness, and isolation ideas carry over from Part B, but this is
its own product-data collection problem, not Part A's supplier-pull booking API.

## Beginner story and vocabulary

Lin opens headphones P10. Vendors use different listing IDs and may describe
different colors or bundles. Lin needs one prepared comparison with visible
coverage/age, not 100+ live connections launched by every page view.

**Actors:** Lin, Product API, scheduler, connector workers, vendors, entity resolver,
and projection/operations teams. **Scope:** fetch and aggregate details with hourly
expiry. **Excluded:** checkout/payment and assumed unrestricted scraping.

| Term | Meaning |
| --- | --- |
| GTIN / variant | Global item identifier / exact model, color, size or bundle |
| Entity resolution | Establish which vendor listings represent the same product |
| Raw payload / projection | Original response / normalized serving copy |
| Conditional GET / `304` | Check a source validator / source says representation is unchanged |
| `observed_at` / `last_verified_at` | When content was observed / last successful verification of that content |
| Provenance / replay | Link back to source evidence / process that evidence again after a parser fix |

### Risks that differ from a flight search

| Meaning / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Match red headphones to black headphones using name alone | False comparison | Use global IDs and exact variants; quarantine uncertain matches, reducing coverage |
| Refresh 100+ vendors for every read or all keys at the hour | Fan-out and retry burst | Scheduled/bulk/demand-aware collection and per-vendor quotas; prepared data may lag |
| Overwrite raw response with normalized output | Parser bug cannot be diagnosed/repaired | Retain controlled raw evidence and parser version; storage/privacy cost |
| Cache hourly expiry is the only age record | Cache reload silently extends validity | Persist verification/freshness metadata and enforce it on every path; more explicit API states |
| Assume publicly reachable means authorized to crawl | Contract/legal and source-load risk | Prefer official feeds, approved access and polite conditional reads; some sources stay unavailable |


## Key differences

- Fan-out of 100+ on every user read is too expensive and slow.
- Prefer scheduled/bulk ingestion, supplier feeds/webhooks, and demand-aware refresh.
- Prefer official APIs/feeds; crawl only where none exists, and then obey robots.txt (RFC 9309) and the terms of service; apply per-host politeness and rate limits; send an identifiable User-Agent; use conditional GET (`ETag`/`If-None-Match`, `Last-Modified`/`If-Modified-Since`); get legal review first.
- Product identity matching is a hard problem: UPC/GTIN/ISBN when available; otherwise normalized brand/model/variant with confidence scoring.
- Separate immutable raw supplier payload from normalized product/offer projection.
- One-hour expiry should be expressed as `observed_at`/`fresh_until`, not hidden inside a cache.

## Architecture

```text
Scheduler / demand signal
  -> supplier task queue
  -> connector workers with per-vendor quotas
  -> raw payload store
  -> normalization/entity-resolution
  -> product + offer projection
  -> Redis/search index
  -> Product API
```

Use adaptive refresh:

- Hot products and volatile prices: frequent.
- Cold products: near expiry or on demand.
- Failed vendors: backoff; do not synchronize retry storms at the hourly boundary.

### Every arrow in the collector

1. **Scheduler/demand → queue:** choose products due for refresh; persist identified,
   deadline-bound tasks. This happens asynchronously, not for every API read.
2. **Queue → connector workers:** dispatch retryable work under vendor quotas;
   workers translate protocols, credentials and valid-empty versus failure outcomes.
3. **Workers → raw store:** save original responses with vendor/listing/time and
   task identity before acknowledging completion. Saved raw data needs a durable
   processing handoff (log/outbox or repair scanner), not an unprotected second write.
4. **Raw → normalization/entity resolution:** map units/attributes and match exact
   variants, preserving confidence and parser version. A parser outage can replay
   saved raw evidence without recalling every vendor.
5. **Normalizer → product/offer projection:** conditionally advance only newer
   source observations. This is the platform's current collected view; vendors
   remain authoritative for their own product data and purchasable offers.
6. **Projection → Redis/search index:** asynchronously publish hot lookups and
   discovery indexes; these are rebuildable, not the only evidence.
7. **Index/cache → Product API:** the sketch shows prepared data reaching serving.
   At request time the API actually reads those stores and returns to Lin
   synchronously with source freshness and coverage.

**Happy path:** a scheduled fetch verifies P10, normalization matches the exact
variant, the current view advances, and Lin reads it quickly. A valid conditional
`304` can advance `last_verified_at` under the source's verification contract
without inventing a new content change.

**Failure/recovery:** a timeout does not advance verification or mean deletion.
Mark that vendor stale/missing. A worker crash redelivers an identified task;
idempotent writes suppress duplication. Cache loss rebuilds from the durable
projection; parser fixes replay raw payloads. If hourly expiry forbids stale
serving, omit expired data or return unavailable rather than quietly extending it.

## Correctness

- Idempotency key: `(vendor_id, product_id, source_version/observed_at)`.
- Preserve provenance and raw payload for audit/reprocessing.
- Version normalization logic so historical data can be reprocessed.
- Report per-vendor freshness and coverage.

## Learn the product-collector family

The [product-collector prompt](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda)
is evidence of 100+ vendors/hourly expiry. These are implementation learning:

- [RFC 9110 conditional requests](https://www.rfc-editor.org/rfc/rfc9110#section-13.1.3): validators and unchanged-content checks, including ETag precedence.
- [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309): robots access/caching rules; robots permission alone is not contractual authorization.
- [Kafka consumer isolation](https://kafka.apache.org/documentation/#consumerconfigs_isolation.level): committed observation visibility and replay, not exactly-once collection.

---

# Part E — Variant: hotel inventory aggregation

**What was asked:** Design a scalable, fault-tolerant hotel inventory lookup combining internal Agoda data and external hotel providers.

**Respective source:** [Hotel inventory aggregation — LeetCode 6859065](https://leetcode.com/discuss/interview-experience/6859065). [Individual solution](individual-solutions/round2/14-hotel-inventory-aggregation.md) · [Source audit](14-browser-source-audit.md#14-hotel-inventory-aggregation).

**Source boundary:** This was a Senior platform-round report; its Round 3 was culture fit. No vendor count or refresh interval was stated. Authoritative owned-inventory reservation below is a clarifying variant, not an explicitly reported requirement.

## Beginner story: three nights, more than one seller

Sofia wants Lotus Hotel from December 10–13: nights 10, 11 and 12.
Agoda's internal source and two providers may expose the same room pool.
One rate includes breakfast/free cancellation, another does not. Adding their
displayed quantities together could invent rooms that do not exist.

**Actors:** Sofia, Hotel Search API, internal inventory owner, external providers,
hotel/channel-manager systems, normalizer, booking and repair teams.
**Scope:** scalable, fault-tolerant combined lookup. **Excluded:** assuming platform
ownership of every pool or making owned-inventory booking a reported requirement.

| Term | Meaning |
| --- | --- |
| Property / room type / rate plan | Hotel / room category / price and commercial terms |
| ARI / channel manager | Availability-rates-inventory updates / hotel distribution intermediary |
| Allotment / provenance | Contracted capacity / which owner and contract supplied the offer |
| Stay-date row | Owned capacity for one room type on one night |
| Hold / fenced release | Temporary claim / release succeeds only for the still-active owning hold |

### Risks and fixes

| Meaning / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Sum quantities from two channels selling the same rooms | False availability/oversell | Preserve pool/contract provenance and aggregate offers, not unproven independent stock |
| Merge breakfast/refundable with room-only/nonrefundable | Wrong price comparison | Match room/rate/occupancy/tax terms; more groups but truthful choices |
| Check only arrival-night stock for a three-night stay | One night cannot be fulfilled | Check every occupied night; owned all-night transaction costs more than a single-row check |
| Lock local provider-copy rows to “reserve” external rooms | Local success without provider reservation | Revalidate/book with owner and stable reference; external uncertainty requires reconciliation |
| Expiry releases after a late confirmation | Confirmed capacity becomes available again | Conditional hold-state/owner checks and protected payment state; more lifecycle management |

## Practice HLD: two kinds of authority

```text
Sofia -> Hotel Search API -> internal lookup + provider connectors
                          -> normalize comparable offers -> cache / search view
Sofia -> Booking workflow -> selected inventory owner
                         -> owned all-night transaction OR provider reservation
Updates / approved ARI feeds -> versioned projection -> search view
Recovery workers -> owner confirmations + local workflow -> repair
```

Search API validates stay/occupancy and reads cached data or calls bounded
connectors. Internal lookup speaks to the internal owner; provider connectors
translate each external contract. Normalization maps property/room/rate identity,
retains terms and provenance, and publishes a derived search view. ARI feeds are
an optional implementation extension, not source-required messages.

The **owned inventory store** is authoritative only for contracted owned capacity;
its all-night hold transaction must be local. The **provider** remains authoritative
for its pool. Booking workflow persists progress and calls the selected owner,
not every seller of a visually similar room. Background projection arrows update
advisory search state; synchronous booking owner calls establish a reservation.

**Happy path:** Sofia reads comparable offers, selects one, and revalidates its
room/rate for all three nights. Owned stock is held all-or-none; external stock is
reserved through its provider. **Failure/recovery:** a provider outage yields
partial/stale-labeled lookup; unknown booking status stays Processing until a
known reference is resolved. A local crash retries the same hold/step; expiry
cannot release confirmed/protected capacity. The extra workflow complexity is the
cost of coordinating separate owners rather than pretending they share a database.

Clarify whether this is **search availability** or **authoritative inventory management**.

For aggregation:

- Internal inventory and external provider inventory remain separate sources with provenance.
- Normalize property, room type, meal plan, cancellation, occupancy, taxes, and currency.
- Deduplicate only comparable products; do not collapse materially different conditions.
- Cache/search projection may be eventually consistent.
- Before booking, revalidate the selected provider's room/rate plan for every stay night.

For owned inventory:

- Model inventory by `(property_id, room_type_id, stay_date)`.
- Availability for a multi-night stay is the minimum available quantity over all nights.
- Atomic reservation must decrement every night or none. In a relational database, lock/update all required rows in stable date order within one transaction.
- Colocate a property's required stay-date rows on the same property/property-group shard; use date only as a local partitioning dimension so one stay does not require a distributed transaction.
- Use an expiring hold and a guarded release job, so a release can never undo a confirmation:

  ```sql
  UPDATE holds
  SET status = 'RELEASED'
  WHERE hold_id = ?
    AND status = 'HELD'
    AND expires_at < now()
  ```

  Confirmation is the mirror conditional update and requires `status='HELD' AND expires_at > now()`; whichever commits first wins, and the other updates zero rows. The release returns the per-night units in the same transaction, and supplier-side releases are idempotent by `hold_id`. If payment follows, move the hold to `PAYMENT_PENDING` before the provider call so the release job skips it (as in `07-round3-booking-and-flash-sales.md`).
- Partition by property or property group; a hot property can receive dedicated placement.

See `07-round3-booking-and-flash-sales.md` for the full availability/booking deep dive.
Jump to [hotel availability and booking](07-round3-booking-and-flash-sales.md#part-d--hotel-inventory-availability)
for further depth; the ownership and multi-night guarantees above stand on their own.

## Learn the hotel family

The [hotel lookup report](https://leetcode.com/discuss/interview-experience/6859065)
is question evidence, not a specification for these booking extensions:

- [OpenTravel specifications](https://opentravel.org/): learn hotel availability/rate message vocabulary and validate each partner's actual capabilities.
- [PostgreSQL explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html): understand short, ordered all-night transactions.
- [Saga pattern](https://microservices.io/patterns/data/saga.html): recover provider/payment partial success without claiming global rollback.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): why old hold workers must not change newer committed ownership.

---

# Part F — Evolution and migration answer

**Practice synthesis:** This is a proposed migration strategy for the preceding scenarios, not a separate reported interview prompt or a source-prescribed rollout.

An interviewer may reward a safe sequence more than a perfect final diagram.

1. **Immediate guardrails:** authentication/authorization, correct GET contract, bounded filters, quotas, timeouts, audit, and indexes.
2. **Protect checkout:** route external reads to a monitored read replica.
3. **Introduce contract boundary:** build supplier-safe schema and CDC projection in shadow mode.
4. **Verify:** compare old/new responses, freshness, and reconciliation counts.
5. **Canary:** migrate one internal/test supplier, then low-risk suppliers.
6. **Scale:** add cache only for measured hot queries; partition history; add shards only at defined thresholds.
7. **Retire coupling:** remove external access to the internal API/schema after all clients migrate.

**Decision rights:** Partner/Supplier management owns contracts and quotas; Product owns UX, freshness disclosure, and honor-or-reprice (with Finance); Legal/Compliance owns regulatory text, consent, and crawler review; the owning engineering team owns SLOs, on-call, and the canary and rollback gates.

This demonstrates Staff-level judgment: fix the largest risk now, avoid a big bang, and preserve rollback.

