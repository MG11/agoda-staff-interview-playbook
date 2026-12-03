# Research, Reported Format, and Question Map

## Evidence policy

Use three labels throughout this guide:

- **Official:** Agoda careers/interview material. Reliable for broad expectations, not exact questions.
- **Reported:** Public candidate-account or publicly indexed interview-page text. Anecdotal, possibly incomplete, duplicated, or summarized.
- **Practice synthesis:** A technically sound answer created for preparation. It is not a claim about Agoda's internal architecture.

The user-supplied text export exposed its full HTML body, including the exact Round 2/3 summaries and embedded URLs. All 19 unique destinations were later opened through the user-authorized Copilot Browser integration and their readable main text was audited in `14-browser-source-audit.md`. No hidden comments, Premium solutions, private Notion pages, or other gated content are presented as read.

## What appears consistent

Agoda's official material says the process varies by role and seniority and typically contains multiple rounds. Public Staff/Lead backend reports repeatedly describe:

1. Coding.
2. A scenario-based **platform** round: analyze an existing system, improve API/connectivity/quality, and review code.
3. A greenfield **architecture/system-design** round.
4. Culture/impact or behavioral discussion.

Treat that order as a useful preparation model, not a guarantee. Recruiter wording for the actual loop is authoritative.

## What the official role signals imply

Current public Lead Backend role text emphasizes:

- End-to-end ownership of critical systems.
- Architecture plus continuing hands-on coding and code review.
- Scalable, reliable, event-driven backend systems.
- API standards, CI/CD, testing, and operational excellence.
- Cross-team technical direction, migration, and stakeholder alignment.
- Product and business judgment, not technology for its own sake.

Therefore, a Staff answer should include implementation and operational detail while also showing how the design evolves across teams and over time.

## Reported Round 2 pattern

The strongest recurring pattern is not a single memorized problem. It is an intentionally weak supplier-facing platform:

```text
External supplier
    -> thin external API
        -> internal transactional API
            -> primary database
```

Expected discussion commonly includes:

- Correct REST methods and contracts.
- Authentication, supplier isolation, and rate limiting.
- Pagination and incremental synchronization.
- Avoiding direct load on a transactional booking path.
- Read replica versus CDC-fed read model.
- Cache key, TTL, stale-data policy, and stampede protection.
- Horizontal scaling, replication, and when sharding is or is not justified.
- Production testing and quality assurance.
- Code review: hard-coded supplier branches, dependency injection, exception handling, cache semantics, and extensibility.

## Reported Round 3 pattern

The strongest recurring pattern is a travel, booking, or payment system whose hard parts are:

- High fan-out to heterogeneous external systems.
- Limited inventory and concurrent claims.
- Partial/late supplier responses.
- Third-party uncertainty and reconciliation.
- Hot partitions and overload.
- Idempotent state transitions and asynchronous recovery.

## Deduplicated question map

The supplied reports contain many variants of the same underlying design. This map preserves each prompt while avoiding duplicated memorization.

Coverage check: **24 of 24 supplied Round 2/3 prompts are mapped below.** They occupy 23 rows because the two supplied ticket/concert flash-sale prompts share one architecture family. “User-supplied” means the prompt came from the question bank in the request; public corroboration refers to numbered entries in `sources.md`.

### Round 2 — supplier platform family

| Supplied prompt | Primary preparation file | Prompt-specific delta | Evidence |
| --- | --- | --- | --- |
| Supplier bookings API review and production testing | `03-round2-supplier-platform.md` | Testing pyramid, GET/cursor pagination, auth, quotas, cache, replicas, sharding | User-supplied; public corroboration: source 9 |
| Flight search and booking platform review | `03-round2-supplier-platform.md` | Improve supplied HLD/contracts; separate search freshness from booking correctness | User-supplied; public corroboration: source 10 |
| Improve a vendor search service | `03-round2-supplier-platform.md` | One-hour validity, persistent fallback, cache stampede, vendor strategy interface | User-supplied; public corroboration: source 8 |
| Supplier booking API and Java code review | `03-round2-supplier-platform.md`, `05-round2-code-review.md` | 10–20 suppliers, ~100 requests/minute, incremental synchronization, tenant isolation | User-supplied; public corroboration: source 7 |
| Improve a flight aggregator | `03-round2-supplier-platform.md` | Refresh, pagination, deduplication, downstream-call reduction, double-booking prevention | User-supplied; related public reports: sources 6 and 10 |
| E-commerce product information collector | `03-round2-supplier-platform.md` | 100+ vendors, product-key fan-out, hourly expiry, schema normalization | User-supplied |
| Review booking/data-fetching design and code | `03-round2-supplier-platform.md`, `05-round2-code-review.md` | REST/auth fixes and exception handling | User-supplied; related public report: source 12 |
| Vendor bookings API | `03-round2-supplier-platform.md` | Vendor may retrieve only its own bookings | User-supplied |
| Hotel inventory aggregation | `03-round2-supplier-platform.md` | Internal plus provider inventory and ownership/freshness semantics | User-supplied |

### Round 2 — pricing family

| Supplied prompt | Primary preparation file | Prompt-specific delta | Evidence |
| --- | --- | --- | --- |
| Flight pricing for external vendors | `04-round2-pricing-and-tracking.md` | Dynamic pricing, fairness, comparable totals, access control | User-supplied |
| Flight search with metered vendor APIs | `04-round2-pricing-and-tracking.md` | Cost-aware supplier selection, quotas, coalescing, adaptive refresh | User-supplied |
| Pricing rules system | `04-round2-pricing-and-tracking.md` | Versioned rule model, precedence, conflict detection, deterministic evaluation | User-supplied |
| Price tracking and comparison | `04-round2-pricing-and-tracking.md` | Time-series history, price-drop alerts, normalization and deduplication | User-supplied |

### Cross-round / reported placement varies

| Supplied prompt | Primary preparation file | Prompt-specific delta | Evidence |
| --- | --- | --- | --- |
| Design a flight booking system | `07-round3-booking-and-flash-sales.md` | Contention, supplier synchronization, payment failure, holds, and uncertain outcomes; practice as a full architecture even if presented as a platform review | User-supplied; exact round placement is not independently verified |

### Round 3 — flight and booking family

| Supplied prompt | Primary preparation file | Prompt-specific delta | Evidence |
| --- | --- | --- | --- |
| Flight search across 20–200 suppliers | `06-round3-flight-aggregation.md` | Incremental results, durable late responses, reconnect, connector recovery | User-supplied; public corroboration: source 10 |
| Ticket booking / concert flash sale | `07-round3-booking-and-flash-sales.md` | Admission control, assigned seats versus general admission, hot events | Concert flash sale is directly reported in source 12 (also LeetCode post 7082771). The separate Hello Interview ticket page showed no Agoda attribution in its rendered company list on November 29, 2026; the December 3, 2026 authenticated audit found it in the Agoda-filtered catalog, and its detail timeline lists Agoda Staff reports from late July and late June 2026 (round unspecified; community reports, not official Agoda confirmation) |
| Movie-seat booking | `07-round3-booking-and-flash-sales.md` | Conditional seat claim and payment-to-confirmation flow | Reported in source 19, but in a later development-manager round rather than Round 3 |

### Round 3 — orchestration and payment family

| Supplied prompt | Primary preparation file | Prompt-specific delta | Evidence |
| --- | --- | --- | --- |
| Order orchestration service | `08-round3-payments-and-orchestration.md` | Inventory, payment, vendor, and communication saga | User-supplied |
| Payment orchestration layer | `08-round3-payments-and-orchestration.md` | Multi-party splits and why external atomic transactions are not realistic | User-supplied |
| Payment gateway for 10M DAU | `08-round3-payments-and-orchestration.md` | Provider routing, ledger, webhooks, reconciliation | User-supplied; public corroboration: source 11 |
| Payment system with daily batches at 10k TPS | `08-round3-payments-and-orchestration.md` | Holds, cutoff, deterministic batch files, acknowledgment and repair | Prompt text verified; the rendered company list showed no Agoda attribution on November 29, 2026. The December 3, 2026 authenticated audit found it in the catalog, with a timeline listing a late-November-2025 Agoda Staff report, but that report describes a 10M-DAU payment gateway, not this 10k-TPS daily-batch specification (medium confidence for the association, limited for the exact constraints; community report, not official Agoda confirmation) |

### Round 3 — general architecture family

| Supplied prompt | Primary preparation file | Prompt-specific delta | Evidence |
| --- | --- | --- | --- |
| Compare supplied architectures | `09-round3-kv-and-architecture-review.md` | Structured comparison, bottleneck analysis, migration recommendation | User-supplied |
| Distributed key-value store | `09-round3-kv-and-architecture-review.md` | Partitioning, replication, quorum, repair, CAP trade-offs | User-supplied |

## Additional publicly reported questions found

These were not clearly present as standalone items in the supplied list.

### 1. Coupon system — low-to-medium confidence

A public Glassdoor search snippet for Agoda Staff Software Engineer lists:

> Design — Coupon system

The snippet lacks constraints and does not establish whether this was Round 2 or Round 3. Prepare it as an architecture question because it exercises the expected themes:

- Campaign eligibility and immutable versions.
- Per-user and global redemption limits.
- Monetary budget and inventory reservation.
- Redemption idempotency and race prevention.
- Expiry, cancellation, refund policy, abuse prevention, and audit.

A complete preparation answer is included in `08-round3-payments-and-orchestration.md`.

### 2. Hotel inventory availability — medium confidence, likely overlapping

A secondary interview guide lists Agoda's hotel inventory availability system as a reported prompt. This overlaps the supplied hotel-inventory aggregation question but adds a useful emphasis:

- Inventory by property, room type, occupancy, and date.
- Range queries across stay nights.
- Allotments, overbooking policy, and atomic decrement.
- Supplier/internal inventory reconciliation.

The answer is covered in `07-round3-booking-and-flash-sales.md`.

### 3. Simple books REST API — medium confidence, but reported as an online assessment

A public candidate-report snippet describes CRUD, pagination, and error handling for a books API. This appears to be an OA/API exercise rather than Staff Round 2 or 3. It is not a priority, but the API checklist in `02-staff-level-answer-framework.md` fully covers it.

## Research conclusion

The supplied bank already covers nearly all high-confidence public Staff/Lead backend themes found. The only genuinely new Staff design prompt with a visible public snippet was **coupon system**. Hotel availability is a useful variant rather than a new architecture family. Generic books CRUD is adjacent preparation, not strong evidence for either target round.

The best preparation strategy is therefore depth across the four reusable foundations, not collecting more prompt titles.

