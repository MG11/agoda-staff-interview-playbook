# Three-Pass Review and Coverage Verification

Review completed: 2026-11-29; correctness and Staff-depth review: 2026-12-03 (see the final section).

## Beginner entry: use this as a gap checklist, not an evidence certificate

The dated results below record earlier coverage/correctness reviews. “Covered”
means a practice answer exists with the specified topics; it does not mean the
prompt is officially confirmed, that a candidate can already explain it, or that
every production failure has been tested. These explanatory additions do not rerun
the historical external audit or replace its dates/statuses.

| Term | How to read it here |
| --- | --- |
| Coverage | Every supplied question has a mapped answer, including its distinctive constraints |
| Correctness | Reasoning/code/contracts were checked for identified failure modes |
| Usability | A learner can navigate, explain, and rehearse the answer within time |
| Regression | A prior defect that should remain prevented after changes |
| P0 / P1 / P2 | Priority labels in the dated review, not interview scores |
| Validation | Specific checks performed in that recorded review, not an unlimited guarantee |

### A practical three-pass exercise

Take “vendor search valid for one hour”:

1. **Coverage pass:** locate its row and open
   [the individual answer](individual-solutions/round2/03-vendor-search-one-hour-cache.md).
   Check that expiry, persistent fallback, stampede protection, and connector review
   are discussed—not just that “Redis” appears.
2. **Correctness pass:** explain a timeout versus a legitimate empty response.
   Check exact expiry, bounded calls, tenant-safe keys, and whether incomplete results
   can enter the complete-result cache. Use [the code-review explanation](05-round2-code-review.md)
   and [its existing test demonstrations](code-review-example/README.md).
3. **Usability pass:** give a two-minute story, then answer “What happens when every
   vendor is down?” without reading. If you cannot explain freshness versus cache
   retention, revisit the answer; a completed table row does not remove your learning gap.

### What the historical corrections teach

- E1/E4: concurrency and deadlines must cover real blocking work, including the cache.
  Adding threads or timing out a future does not automatically stop socket work.
- E3: publication completeness matters more than a monotonically allocated ID.
  A lower ID may commit late; a client must not checkpoint past invisible committed work.
- E5: captured money cannot become “never moved.” Refunds are new movements,
  while uncertain operation attempts need reconciliation.
- E7: short-term rate smoothing is not a contractual daily hard cap.
  State the billing-day counter and quota reservation policy separately.

**Mistake:** convert 24/24 coverage into “all 24 are verified Agoda Round 2/3 questions.”
**Fix:** consult [the research map](01-research-and-question-map.md) and
[source-by-source audit](14-browser-source-audit.md) for attribution/round caveats.
Preserving all supplied prompts costs some repeated foundations, but makes variants
discoverable; grouping them for study avoids memorizing 24 unrelated architectures.

Use [the source index](sources.md) for the references behind historical corrections,
and [the mock rubric](11-mock-interviews-and-follow-ups.md) to measure your own readiness.
No architecture diagram belongs in this coverage record; the linked solution owns its HLD.

## Final coverage result

- **Round 2 supplied prompts:** 14/14 covered.
- **Round 3 supplied prompts:** 10/10 covered.
- **Total supplied prompts:** 24/24 covered.
- **Standalone 15-step answers:** 24/24 present in `individual-solutions/`.
- **Additional research findings:** coupon system covered; hotel inventory availability covered as an overlapping variant; books REST API retained as an OA exercise outside the target rounds.

“Covered” means the resource includes the prompt's distinctive requirements, a recommended architecture/contract, correctness and failure handling, scaling choices, security, testing/observability, and likely follow-ups. Closely related prompts intentionally share a reusable foundation rather than duplicating the same design.

## Round 2 verification

| # | Supplied question | Solution location | Status |
| --- | --- | --- | --- |
| 1 | Supplier bookings API review and production testing | `03-round2-supplier-platform.md`, `05-round2-code-review.md`, `10-production-testing-observability.md` | Covered |
| 2 | Flight search and booking platform review | `03-round2-supplier-platform.md`, `05-round2-code-review.md`, `10-production-testing-observability.md` | Covered |
| 3 | Improve a vendor search service | `03-round2-supplier-platform.md`, `05-round2-code-review.md` | Covered |
| 4 | Flight pricing for external vendors | `04-round2-pricing-and-tracking.md` | Covered |
| 5 | Flight search with metered vendor APIs | `04-round2-pricing-and-tracking.md` | Covered |
| 6 | Pricing rules system | `04-round2-pricing-and-tracking.md` | Covered |
| 7 | Price tracking and comparison | `04-round2-pricing-and-tracking.md` | Covered |
| 8 | Supplier booking API and Java code review | `03-round2-supplier-platform.md`, `05-round2-code-review.md`, `10-production-testing-observability.md` | Covered |
| 9 | Improve a flight aggregator | `03-round2-supplier-platform.md`, with deeper streaming scale in `06-round3-flight-aggregation.md` | Covered |
| 10 | E-commerce product information collector | `03-round2-supplier-platform.md` | Covered |
| 11 | Design a flight booking system | `07-round3-booking-and-flash-sales.md`; treated as cross-round because it can be framed as review or architecture | Covered |
| 12 | Review a booking/data-fetching design and code | `03-round2-supplier-platform.md`, `05-round2-code-review.md` | Covered |
| 13 | Vendor bookings API | `03-round2-supplier-platform.md` | Covered |
| 14 | Hotel inventory aggregation | `03-round2-supplier-platform.md`, `07-round3-booking-and-flash-sales.md` | Covered |

## Round 3 verification

| # | Supplied question | Solution location | Status |
| --- | --- | --- | --- |
| 1 | Flight search across 20–200 suppliers | `06-round3-flight-aggregation.md` | Covered |
| 2 | Ticket booking system | `07-round3-booking-and-flash-sales.md` | Covered |
| 3 | Order orchestration service | `08-round3-payments-and-orchestration.md` | Covered |
| 4 | Payment orchestration layer | `08-round3-payments-and-orchestration.md` | Covered |
| 5 | Payment gateway for 10M DAU | `08-round3-payments-and-orchestration.md` | Covered |
| 6 | Payment system with daily batches at 10k TPS | `08-round3-payments-and-orchestration.md` | Covered |
| 7 | Compare supplied architectures | `09-round3-kv-and-architecture-review.md` | Covered |
| 8 | Concert booking / flash sale | `07-round3-booking-and-flash-sales.md` | Covered |
| 9 | Distributed key-value store | `09-round3-kv-and-architecture-review.md` | Covered |
| 10 | Movie-seat booking | `07-round3-booking-and-flash-sales.md` | Covered |

## Additional-question verification

| Question | Evidence classification | Solution |
| --- | --- | --- |
| Coupon system | Low-to-medium-confidence public Staff snippet | Full solution in `08-round3-payments-and-orchestration.md` |
| Hotel inventory availability | Medium-confidence secondary listing; overlaps supplied hotel aggregation | Full variant in `07-round3-booking-and-flash-sales.md` |
| Books REST API | Publicly reported OA exercise, not established as Round 2/3 | General API solution in `02-staff-level-answer-framework.md` |

## Review pass 1 — coverage and evidence

Checked every prompt against the question map, detailed solution files, and prompt-by-prompt mock index.

Corrections applied:

- Added explicit 24/24 coverage accounting.
- Added evidence/public-corroboration labels to the question map.
- Marked flight booking as cross-round instead of assigning contradictory round labels.
- Preserved confidence labels for coupon and hotel availability.
- Explicitly marked books REST as an OA/out-of-scope target-round exercise.
- Tightened source wording so secondary summaries are not presented as primary reports.

## Review pass 2 — technical correctness

Audited APIs, calculations, data models, state machines, consistency, cache semantics, failure recovery, payment/booking invariants, diagrams, and runnable code.

Important corrections applied:

- Replaced unsafe mutable-table “snapshot” pagination with an immutable sequence change feed and documented current-state browse semantics.
- Added a correct CDC snapshot/LSN/backfill handoff.
- Closed the SSE reconnect snapshot-to-log race with an atomic high watermark.
- Made payment-batch publication use a transactional outbox and added authorization-expiry handling.
- Added explicit GA `hold_item` ownership and corrected hotel overbooking/shard semantics.
- Added atomic coupon per-account usage and budget-currency handling.
- Corrected AP key-value CAS, quorum availability wording, and tombstone/TTL rebuild safety.
- Corrected the flash-sale percentage calculation.
- Fixed misleading outbox/result-log durability boundaries in diagrams.
- Strengthened the Python example with per-supplier isolation (corrected on December 3, 2026 from one worker per supplier, which serialized same-supplier calls, to a bounded per-supplier bulkhead), absolute monotonic deadlines, cache-failure degradation, alternative/provenance retention, deterministic ranking, and consecutive-request tests.

## Review pass 3 — interview usability

Reviewed the playbook as a resource to use during actual Senior/Staff preparation rather than as an encyclopedia.

Improvements applied:

- Replaced ambiguous file-number navigation with exact filenames.
- Added interactive interviewer checkpoints so answers remain collaborative.
- Added a sanitized Microsoft project-architecture deep-dive format.
- Improved the one-day study path.
- Added explicit cross-round placement guidance and confidence labels in the mock index.
- Kept detailed designs separate from concise prompt-specific answer summaries and the final-day cheat sheet.

## Validation

- All 24 supplied question labels are present.
- All mapped target prompts have substantive solution sections.
- All 14 Round 2 and 10 Round 3 standalone files exist.
- Every standalone answer contains exactly 15 numbered HLD sections, plus question-specific testing, metrics, follow-ups, and a spoken close.
- Local Markdown references resolve.
- Markdown code fences are balanced.
- The runnable Python example compiles.
- Fifteen focused unit tests pass, including cache outages, TTL boundaries, partial/total supplier failure, deterministic grouping, slow-supplier isolation, consecutive requests, the December 3, 2026 E1/E2/E4 regressions (same-supplier concurrency, mixed-currency ranking, and a slow cache bounded by the request deadline), and a full-bulkhead fail-fast test.
- The later plain-text export was readable as HTML and confirmed the exact 24 summaries and their embedded URLs.
- All 19 unique destination pages were subsequently opened through the user-authorized Copilot Browser integration, and their readable main text was audited in `14-browser-source-audit.md`.
- The audit corrected evidence labels for ticket booking and daily-batch payments, and corrected movie-seat booking from Round 3 to a later development-manager round.
- Hidden comments, Premium solutions, private Notion pages, and other gated content are not represented as read.

## December 3, 2026 correctness and Staff-depth review

Scope: every chapter, all 24 standalone answers, and `code-review-example/` at `a18b322`, checked for correctness and Staff-level depth against technical, regulatory, and community sources (`sources.md` items 18–46). Fixes applied:

- **E1 (P0):** one worker per supplier serialized same-supplier calls; the Python example now uses a bounded per-supplier bulkhead (`supplier_concurrency=16`) that skips instead of queueing.
- **E2 (P0):** offers in another currency were ranked against the query currency; such a response now fails closed with `InvalidSupplierResponseError` and is not cached.
- **E3 (P0):** insert-time sequences can commit out of order, so the cursor feed could skip committed changes; feeds now page by a commit-ordered `feed_seq` with a closed watermark and `410 Gone` resync.
- **E4 (P1):** the deadline started after the cache read and cache writes were unbounded; the deadline now starts first and every cache call is budgeted.
- **E5 (P1):** the payment state machine allowed `CAPTURED → FAILED`; money facts, operation attempts, and the review hold are now modeled separately. A post-commit review also corrected same-key retries after definite capture failures: only a resend of an unknown outcome reuses its key, and a retry after a definite failure or soft decline is a new attempt with a new key.
- **E6 (P1):** a new coupon campaign version reset the budget and per-account limits; both are now keyed by `campaign_id` only.
- **E7 (P1):** token buckets were presented as hard daily quotas; hard caps now use an atomic per-billing-day counter with reserve/commit and leased chunks, and buckets only smooth.
- **E8 (P1):** KV writes lacked causal context; `get` returns `{values[], context}` and `put`/`delete` carry it.
- **E9 (P2):** `206` was used for partial results; responses now use `200` with `status: "PARTIAL"` and completeness metadata.
- **E10 (P2):** R3-09 replica load corrected to 2.2M replica operations/s.
- **E11 (P2):** R3-09 storage aligned with ch09: 10 PB logical, about 30 PB replicated, and 43–60 PB provisioned.
- **E12 (P2):** ch05 now names the real cache-poisoning path, an unknown vendor, and its refactor caches only complete results.
- **E13 (P2):** ch07 Part B no longer implies one transaction across the seat-inventory and booking services.
- **E14 (P2):** linearizable reads now cover ReadIndex, lease reads, and why `R + W > N` is not enough.
- **E15 (P2):** idempotency-key errors align with the IETF draft (`400` missing, `422` reused, `409` in progress); domain conflicts keep separate codes.

Staff-gap themes: the payment capture lifecycle (authorization expiry, capture states, cumulative invariants, and failure paths), regulatory price display and personalized-pricing rules, RFC 9309 crawler etiquette, corrected capacity and cost arithmetic, RPO/RTO by data class, migration and rollback, decision rights, burn-rate alerting, and one interviewer checkpoint per standalone answer.

Validation (December 3, 2026): `code-review-example` unit tests passed 15/15 in each of 3 runs (11 existing, 3 E1/E2/E4 regressions, 1 bulkhead fail-fast), and `py_compile` passed. All 60 Mermaid blocks in 43 Markdown files (32 flowchart, 28 sequence) parse with 0 failures, all 5 Markdown Python blocks parse, and all 24 internal links resolve with no unbalanced fences. All 24 standalone answers have exactly 15 numbered sections and one interviewer checkpoint. Leftover greps return only intentional hits: the regression test's single-caller executor, ch14's dated November 29 observations with December 3 updates, the E9 `206` references, and ch07's shard-local transaction. `git diff --check` is clean, and no `.pyc` files are tracked.
