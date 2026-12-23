# Agoda Staff Backend Interview Playbook

Last updated: 2026-12-06

This folder is a single preparation resource for the two design-heavy rounds commonly reported for Agoda Staff/Lead backend roles:

- **Round 2 — Platform, API, and code review:** improve an existing design, define integration contracts, discuss production readiness, and review code.
- **Round 3 — Architecture and scale:** design a system end to end, then defend its correctness, scalability, failure handling, and trade-offs.

Public candidate reports are anecdotal and the loop can change by team, location, and interviewer. `01-research-and-question-map.md` distinguishes public evidence, user-supplied reports, and supplemental practice material. Confirm the current format with the recruiter.

**Coverage verified:** all **24 supplied Round 2/3 prompts** have a mapped solution and prompt-specific answer. The folder also covers three supplemental findings: coupon system, hotel inventory availability, and a books REST API exercise that appears to be outside the target rounds.

## How to use this folder

### Preparing for a system design round? Start here

[**Top ten system-design questions, in study order**](system-design-top-10/README.md): each is a complete 60-minute answer with timed steps, two diagrams and follow-up answers. The index shows which of the ten are written so far. The [evidence ledger](system-design-top-10/evidence.md) lists who reported each prompt and when; it is separate from the study order.

### Start here if the technical language feels unfamiliar

Do not begin by memorizing every finding or diagram. Pick one question and understand its story first: who needs what information, who owns the correct records, and what must never go wrong.

For example, a hotel receives a booking made through Agoda, then needs to receive a later cancellation. That story introduces four problems: only the right hotel may read the record, partner downloads must not slow checkout, changes must not be missed, and failures must be recoverable. Authentication, read models, checkpoints, and reconciliation are names for the solutions to those problems.

All shared chapters and the [24 individual solutions](individual-solutions/README.md) now include beginner-oriented explanations appropriate to their purpose. Design chapters explain actors, terminology, components, request/background flows, failures, and trade-offs. Framework, testing, code-review, source, and audit pages explain how to use their material rather than inventing an HLD where none belongs.

Read in this order:

1. Start with the beginner story and **What was asked**; distinguish reported requirements from practice assumptions.
2. Read the HLD walkthrough: identify the source of truth and follow one request, update, and failure.
3. Read issue explanations as **meaning → example → impact → fix → trade-off**.
4. Use the original detailed answer for calculations, APIs, state machines, and interview practice.
5. Open the matching learning resources only when a concept needs more depth. Technical references explain design choices; they do not prove that Agoda uses those choices.

For a first question, use [the supplier-platform story](03-round2-supplier-platform.md#start-here-understand-the-story-before-the-terminology). For an unfamiliar abbreviation, first look for the chapter's glossary or plain-language introduction. You do not need to understand every advanced follow-up before explaining the basic business flow.

| File | Purpose |
| --- | --- |
| `00-complete-interview-framework.md` | Persisted default format for DSA, LLD, HLD, debugging, behavioral, theory, and machine-coding answers |
| `01-research-and-question-map.md` | Evidence, confidence levels, reported format, deduplicated question map, and additional questions found |
| `02-staff-level-answer-framework.md` | Exact 60-minute structure, Staff-level evaluation bar, calculations, diagrams, and speaking guidance |
| `03-round2-supplier-platform.md` | Supplier booking APIs, vendor search/ingestion, hotel inventory, pagination, CDC, caching, auth, testing, and migration |
| `04-round2-pricing-and-tracking.md` | Metered supplier search, external pricing, pricing rules, price history, fairness, and alerting |
| `05-round2-code-review.md` | Python/Java review framework, concrete defects, focused corrections, dependency injection, TTLs, and extensibility |
| `06-round3-flight-aggregation.md` | Flight search across 20–200 suppliers, streaming results, deduplication, late responses, and recovery |
| `07-round3-booking-and-flash-sales.md` | Flight, ticket, concert, and seat booking under contention |
| `08-round3-payments-and-orchestration.md` | Payment gateway, splits, sagas, uncertain outcomes, batches, reconciliation, and order orchestration |
| `09-round3-kv-and-architecture-review.md` | Distributed key-value store and a rigorous compare-two-architectures method |
| `10-production-testing-observability.md` | Unit through chaos testing, launch plans, SLOs, dashboards, alerts, and incident drills |
| `11-mock-interviews-and-follow-ups.md` | Timed mock prompts, interviewer follow-ups, and strong answer outlines |
| `12-last-minute-cheat-sheet.md` | Final-day memory aid and common failure modes |
| `13-three-pass-review-and-coverage.md` | Three independent review passes, the December 3, 2026 correctness and Staff-depth review (E1–E15), and explicit 24/24 question-to-solution verification |
| `14-browser-source-audit.md` | Browser-verified findings from all 19 unique supplied source URLs, including corrected round placement and attribution caveats |
| `individual-solutions/` | One standalone 15-step Staff-level answer for each of the 24 supplied Round 2/3 prompts |
| `sources.md` | Source index with access and confidence caveats |
| `code-review-example/` | Runnable Python refactor and focused tests for a supplier aggregation service |

## The central idea

Do not memorize twenty unrelated diagrams. Most reported prompts reduce to four reusable systems:

1. **Supplier integration platform:** isolate heterogeneous external systems behind connectors; protect them with quotas, deadlines, retries, circuit breakers, normalization, and observability.
2. **Read/search platform:** serve normalized, tenant-safe, paginated data from a cache or dedicated read model instead of coupling external clients to transactional systems.
3. **Correct booking workflow:** treat search results as advisory; revalidate authoritative inventory, create an expiring hold, use idempotent state transitions, and reconcile uncertain supplier/payment outcomes.
4. **Durable orchestration:** persist workflow state, publish through an outbox, make consumers idempotent, and use sagas plus reconciliation instead of claiming distributed atomicity.

Question-specific answers should adapt these foundations, not redraw the whole platform.

## Recommended preparation sequence

### If you have one week

1. Day 1: Read `01-research-and-question-map.md` through `03-round2-supplier-platform.md` and practice the supplier-bookings platform prompt.
2. Day 2: Read `04-round2-pricing-and-tracking.md` and `05-round2-code-review.md`; perform two code reviews aloud.
3. Day 3: Practice the flight aggregation design in `06-round3-flight-aggregation.md`.
4. Day 4: Practice ticket/flight booking in `07-round3-booking-and-flash-sales.md`.
5. Day 5: Practice payment and order orchestration in `08-round3-payments-and-orchestration.md`.
6. Day 6: Run two mocks from `11-mock-interviews-and-follow-ups.md` without notes.
7. Day 7: Review `10-production-testing-observability.md` and `12-last-minute-cheat-sheet.md`, then repeat the weakest mock.

### If you have one day

Read `02-staff-level-answer-framework.md`, `03-round2-supplier-platform.md`, `05-round2-code-review.md`, `06-round3-flight-aggregation.md`, `07-round3-booking-and-flash-sales.md`, `08-round3-payments-and-orchestration.md`, `10-production-testing-observability.md`, and `12-last-minute-cheat-sheet.md`. Skim `04-round2-pricing-and-tracking.md` and `09-round3-kv-and-architecture-review.md`, then use `11-mock-interviews-and-follow-ups.md` to practice one Round 2 answer and one Round 3 answer aloud with a timer.

## Staff-level speaking posture

Speak as the engineer accountable for the system, not as someone listing technologies:

- Start with **business invariants and SLOs**, not products.
- Prioritize **correctness, security, and failure isolation** before optimization.
- Quantify enough to eliminate bad designs; do not manufacture precision.
- Name the **source of truth** and consistency boundary.
- Separate **client deadlines** from background work lifetimes.
- State what happens during dependency timeout, duplicate delivery, process loss, regional failure, and recovery.
- Prefer an evolutionary plan: simplest design that meets today's scale, thresholds for the next step, and a safe migration.
- Include testability, rollout, metrics, ownership, and cost.
- Make a recommendation, then state the trade-off and rejected alternative.

When drawing on your Microsoft background, use only examples that are true. A useful form is: “In a comparable high-throughput service I worked on, the principle that transferred was X; for this travel use case I would adapt it by Y.” Do not imply knowledge of Agoda internals or invent metrics.

