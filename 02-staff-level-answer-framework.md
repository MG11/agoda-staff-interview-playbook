# Staff-Level Answer Framework

## Beginner entry: turn a checklist into a chain of decisions

Use this chapter after [choosing DSA, LLD, HLD, or code review](00-complete-interview-framework.md).
The scripts below primarily guide platform/system design, not algorithm coding or
class implementation. “Staff” depth means defending correctness, operations, and
cross-team decisions; it does not mean choosing the most complicated technology.

**Practice story:** Palm Hotel needs booking B88's cancellation without slowing
customer checkout. The hotel is the **actor** reading data; checkout writes the
authoritative booking; partner/API engineers own the external contract; the on-call
team operates it. Product and partner management agree acceptable freshness.

| Step | Plain-language action | Example reasoning |
| --- | --- | --- |
| Clarify | Ask what changes your design | “May Palm receive a cancellation 30 seconds later, or must it see it immediately?” |
| Establish invariant | State what must never break | “Palm must not read another hotel's guest data.” |
| Estimate | Work out which resource is threatened | “1.7 requests/s is small, but an unlimited export may scan millions of rows.” |
| Define contract | Say exactly what caller and service promise | “Authenticated Palm receives bounded pages and a resumable bookmark.” |
| Draw HLD | Assign component and data ownership | “Booking DB owns truth; the partner read store is a derived copy.” |
| Trace flows | Explain normal work, then interruption | “A cancellation is committed; the projector publishes it; Palm resumes its feed.” |
| Verify and evolve | Prove safety before changing traffic | “Compare old/new results, canary Palm, watch lag, keep a rollback path.” |

Numbers in this story are illustrative unless explicitly reported below. An **SLO**
is a measured target, not a guarantee that every request meets it. **OLTP** is the
transactional booking workload. **CDC** captures committed database changes.
A **projection** reshapes those changes for partner reads; **reconciliation** compares
the copy with authoritative records and repairs divergence.

### Walk an HLD rather than reciting component names

Use the existing [supplier HLD walkthrough](03-round2-supplier-platform.md#read-the-hld-as-two-flows-not-one-long-request).
Read it as two flows: Palm → gateway → API → read store is retrieval;
checkout → booking store/outbox → capture/projector → read store is background propagation.
Palm's request does not trigger checkout or run the whole CDC pipeline.
Explain each box's job, what state survives its crash, and the next recovery action.
In LLD, instead describe class responsibilities and calls; do not turn every class into a deployed service.

### A defensible answer and its rejected alternative

> I recommend bounded, tenant-authorized reads on a monitored replica as an initial
> improvement at this request rate. A separate projection gives stronger schema
> and workload isolation, but introduces lag, replay, and reconciliation operations.
> I would move to it when measured checkout impact or external-schema requirements justify that cost.

That is a recommendation with an alternative and a trigger. “Use microservices
because they scale” is not. Similarly, “retry” is incomplete: for a read it may
restore availability; for a timed-out booking it may duplicate a remote effect.
Use a stable operation identity and status lookup/reconciliation for uncertain writes.

**Practice drill:** speak the first table in two minutes, then ask one useful
checkpoint question. If redirected to code, use observation → impact → minimum fix → test;
do not insist on finishing an HLD monologue. Keep missing controls as questions
until supplied code or contracts establish a defect.

Resources: [HTTP semantics in the audited reference index](sources.md#technical-and-regulatory-references--december-3-2026-review),
[production tests and SLOs](10-production-testing-observability.md), and
[timed mocks with explained follow-ups](11-mock-interviews-and-follow-ups.md).

## 1. What each round is testing

### Round 2: platform, API, and code review

The interviewer is usually testing whether you can take an imperfect production system and improve it without hand-waving or rewriting everything.

Strong signals:

- Finds correctness and security flaws before style issues.
- Clarifies traffic, data ownership, freshness, tenant boundaries, and supplier constraints.
- Defines precise HTTP and integration contracts.
- Separates transactional writes from external read workloads.
- Handles deadlines, retries, duplicate delivery, backpressure, and partial failure.
- Gives a realistic testing and migration plan.
- Reviews code in priority order and proposes focused, testable refactoring.

### Round 3: architecture and scale

The interviewer is testing whether you can build and evolve an end-to-end system under ambiguous requirements.

Strong signals:

- Establishes invariants and explicit SLOs.
- Does enough capacity math to drive partitioning and technology choices.
- Identifies state machines and consistency boundaries.
- Handles hot keys, overload, regional failure, and third-party uncertainty.
- Explains both steady state and recovery.
- Treats security, observability, rollout, and cost as design inputs.

## 2. Round 2: a 60-minute script

| Time | What to do |
| --- | --- |
| 0–4 min | Restate the goal; clarify actors, volume, freshness, source of truth, supplier behavior, security, and change constraints. |
| 4–9 min | Identify current risks in priority order: data leakage/corruption, invalid HTTP semantics, unbounded dependency calls, single points of failure, coupling, and operability gaps. |
| 9–19 min | Define the external contract: resources, filters, pagination, idempotency, errors, auth, quotas, and versioning. |
| 19–30 min | Improve the architecture: read model/cache, connector boundary, replication, asynchronous processing, failure isolation, and scale path. |
| 30–38 min | Walk critical flows and failure cases, including stale data and recovery. |
| 38–46 min | Explain production testing, migration, rollout, SLOs, dashboards, and reconciliation. |
| 46–58 min | Review code by severity: observation → impact → minimal fix → test. |
| 58–60 min | Give a concise recommendation/trade-off summary. |

Reports say platform rounds often end with 10–15 minutes of supplied code (`05-round2-code-review.md`), so protect that block; if code comes first, keep its budget and compress the architecture and flow rows.

Opening:

> I will first establish the data owner, freshness and correctness guarantees, because those determine whether a cache, replica, or separate projection is safe. Then I will fix the API contract and failure isolation, and close with testing and an incremental migration rather than a big-bang rewrite.

Closing:

> The important changes are tenant-safe contracts, bounded supplier interactions, and a dedicated serving path that protects the booking source of truth. At this scale I would not shard prematurely; I would instrument replica/partition limits and evolve when measured thresholds are reached.

## 3. Round 3: a 60-minute script

| Time | What to do |
| --- | --- |
| 0–6 min | Clarify users, core flows, inventory owner, geography, correctness, latency, availability, and exclusions. |
| 6–11 min | Estimate peak requests, write rate, fan-out, storage, and bandwidth. Use round numbers and say which choice each estimate drives. |
| 11–17 min | Define entities, state machines, APIs, idempotency, and error semantics. |
| 17–30 min | Draw the high-level architecture and explain each component. |
| 30–45 min | Deep-dive into the two hardest problems, normally contention/deduplication and dependency failure/recovery. |
| 45–53 min | Cover partitioning, replication, consistency, overload, cache/queue failure, and regional recovery. |
| 53–58 min | Cover security, observability, reconciliation, deployment, and cost. |
| 58–60 min | Summarize trade-offs and the evolution path. |

Opening:

> Before drawing components, I want to lock the business invariant and who owns authoritative state. I will size the peak path, design the simplest correct version, and then evolve it for the stated scale and failure modes.

Closing:

> The design keeps the user-facing path fast but does not confuse a fast cache with authoritative state. Durable workflow state, idempotent transitions, and reconciliation provide correctness; partitioning, admission control, and asynchronous work provide scale.

## 3.1 Keep the interview interactive

This is a collaborative design review, not a memorized monologue. Use brief checkpoints:

- After assumptions: “I will proceed with partial search results and authoritative revalidation at booking unless you want strict completeness.”
- After the API/data model: “Cursor paging, idempotent creation, and these error codes are the contract. Should I build the architecture behind it or tighten the contract first?”
- After the first diagram: “The two hardest areas are supplier failure/recovery and deduplication; I suggest I deep-dive those.”
- Before adding complexity: “The current scale fits one relational cluster. I can show the shard path, but I would not deploy it initially.”
- Near the end: “I have covered correctness and scale; I will use the remaining time for testing, rollout, and metrics.”

Natural pauses: Round 2 at about 4, 19, 30, and 46 minutes (before code); Round 3 at about 6, 17, and 30 minutes (before deep dives). Ask one question with a proposed default, then continue.

If the interviewer redirects, follow that thread and preserve the invariant. Do not try to recite every section in this playbook.

## 3.2 If the interviewer asks about your Microsoft system

Some reports mix the design prompt with a deep dive into the candidate's current architecture, Kafka, or databases. Use a sanitized 8–10 minute structure:

1. Business problem, users, and the one or two governing SLOs/invariants.
2. Scale using nonconfidential rounded orders of magnitude.
3. Simple architecture and your actual ownership boundary.
4. The hardest decision you personally drove, alternatives, and evidence.
5. Failure/incident or migration and how the system recovered.
6. Measurable outcome only if you can support it.
7. What you would change now.

Translate internal Microsoft names into industry concepts, avoid confidential topology/customer/metric details, and distinguish team outcome from your personal contribution. Then connect one principle back to the Agoda prompt rather than forcing the same architecture onto it.

## 4. Clarifying questions that materially change the design

Ask only the highest-value questions; make reasonable assumptions for the rest.

### Supplier/search systems

- Must every supplier be queried, or may we return partial/best-effort results?
- Is one-hour freshness a maximum age, a target, or simply a cache TTL?
- Do suppliers push feeds, support bulk APIs, or only synchronous per-query calls?
- What are their quotas, latency distributions, costs, and idempotency guarantees?
- Is the response final, incrementally streamed, or both?
- Are prices comparable only after taxes, fees, currency, baggage, and cancellation terms are normalized?

### Booking/inventory systems

- Who owns inventory: us, a supplier, or both?
- Does the owner support a hold/reservation API and idempotency keys?
- Is overselling ever acceptable? Usually no for assigned seats and limited inventory.
- What is the hold duration, payment timeout, and cancellation/refund policy?
- What should the user see when supplier/payment outcome is unknown?

### Payment/orchestration systems

- Are we a gateway, merchant of record, ledger, or orchestration layer?
- Authorization only, or authorization and capture? Immediate or delayed capture?
- Which operations can external providers make idempotent?
- What regulatory, PCI, regional, currency, and data-residency constraints apply?
- Is “atomic” a business goal or a literal cross-system transaction requirement?

## 5. Capacity estimation

Use estimates to reject designs, not to perform theater.

### Reusable formulas

```text
average QPS = daily operations / 86,400
peak QPS = average QPS × peak factor (often 5–20)
downstream QPS = incoming QPS × average fan-out × cache-miss ratio
daily storage = writes/day × average record bytes × replication/overhead factor
bandwidth = QPS × average payload bytes
```

### Example: supplier bookings API

Given 100 requests/minute:

```text
100 / 60 = 1.7 requests/second
10× burst allowance ≈ 17 requests/second
```

This does **not** justify sharding by itself. Data volume and retention may still justify time partitioning or a dedicated read model. A Staff answer should explicitly avoid premature distributed complexity.

### Example: flight search

Assume 5 million searches/day and a 10× peak:

```text
average = 5,000,000 / 86,400 ≈ 58 QPS
peak ≈ 580 QPS
naive 200-supplier fan-out = 116,000 downstream QPS
```

The fan-out, not API QPS, is the key problem. It drives caching, supplier selection, query coalescing, asynchronous execution, and per-supplier quotas.

### Example: flash sale

Assume 2 million users arrive over 10 minutes:

```text
average arrivals ≈ 3,333/sec
bursts may exceed 50,000–100,000 requests/sec
inventory may be only 50,000 tickets
```

The system needs admission control before the inventory database. Scaling the database alone is the wrong first move.

### Example: payment gateway

Assume 10 million active users and one payment attempt per user/day:

```text
average ≈ 116 TPS
20× peak ≈ 2,300 TPS
```

This is readily handled by a partitioned relational ledger, but provider latency, duplicate requests, unknown outcomes, and reconciliation dominate the design.

## 6. API contract checklist

For every API, state:

1. Resource and HTTP method.
2. Authentication identity and authorization scope.
3. Request fields and validation.
4. Idempotency behavior.
5. Pagination or streaming behavior.
6. Success response and stable identifiers.
7. Error codes, retryability, and `Retry-After`.
8. Versioning and backward compatibility.
9. Rate limits and quotas.
10. Audit and correlation identifiers.

### HTTP semantics

- `GET`: safe and idempotent read. Never use it to create bookings or trigger durable mutation.
- `POST`: create a server-named resource or start a non-idempotent operation; add an idempotency key for retriable creation.
- `PUT`: full replacement at a client-selected URI; idempotent.
- `PATCH`: partial update with a documented concurrency precondition.
- `DELETE`: remove/cancel when that maps cleanly to the resource; cancellation is often a `POST /cancellations` because it creates an auditable workflow.

For complex search criteria, `POST /searches` is reasonable when a GET URL would be too large or the search is an asynchronous resource. The created search can then be fetched with `GET /searches/{id}`.

## 7. Data and consistency checklist

- Name the **authoritative write store**.
- Name every derived cache/index/projection and its freshness contract.
- State the ordering key and version used for idempotent application.
- Explain deletion/tombstone propagation.
- Use conditional writes or compare-and-set for exclusive inventory.
- Use a durable outbox for state-change publication.
- Make event consumers idempotent with an inbox/deduplication record.
- Explain replica lag and what happens when it exceeds the read SLA.
- Define reconciliation between authoritative and derived/external state.

## 8. External dependency policy

For every supplier or payment provider:

```text
total client deadline
  > local processing budget
  + selected downstream attempt budgets
  + response serialization budget
```

Use:

- Connection and request timeouts.
- A bounded retry budget with exponential backoff and jitter.
- Retries only for transient, retry-safe operations.
- Stable idempotency keys across retries.
- Circuit breakers to stop futile traffic.
- Bulkheads/concurrency limits per supplier.
- Hard daily quotas as an atomic counter per `(supplier_id, billing_day)`, with the billing day in the supplier's contractual timezone: reserve → commit/release, lease budget chunks to instances/regions (unused leases expire or return to the pool), reconcile against supplier-reported usage, and keep a reserved booking-revalidation slice.
- Token buckets only for per-second smoothing: a bucket can admit `B + r·T` calls in a window and ignores the billing day, so it cannot enforce a daily cap.
- Bounded queues and load shedding.
- Per-supplier dashboards and kill switches.

Never say “retry three times” without checking whether the operation is safe and whether those retries fit the caller's deadline.

## 9. Staff-level trade-off language

Prefer:

> I recommend a dedicated CDC-fed read model because it protects the booking OLTP system and gives us an external schema boundary. At the stated 100 requests/minute, a read replica is a viable first phase, but it retains schema and failure-domain coupling. I would use it only as an explicitly temporary step with lag monitoring and a migration trigger.

Avoid:

> We will use Kafka, Redis, Cassandra, Kubernetes, and microservices because they scale.

Prefer:

> We cannot make the payment processor and inventory supplier participate in our database transaction. I will provide the requested atomic business outcome through holds, a durable saga, idempotent steps, compensations, and reconciliation; transient `UNKNOWN` states remain visible until resolved.

Avoid:

> Kafka gives exactly-once, so duplicates cannot happen.

### Name the decision owner

Propose a default and the metric that would change it, then name who decides:

| Decision | Owner |
| --- | --- |
| UX, disclosure, honor-or-reprice | Product |
| Capture policy, PSP routing, retries | Payments |
| Review holds, fraud thresholds | Risk |
| Reconciliation, settlement, accounting sign-off | Finance |
| Regulatory text, consent | Legal/Compliance |
| Supplier contracts, quotas | Partner/Supplier management |
| SLOs, on-call | Owning engineering team |

## 10. Diagram conventions

On the whiteboard:

- Boxes are deployable components or owned data stores.
- Solid arrows are synchronous calls.
- Dashed arrows are asynchronous events.
- Label source of truth, cache, queue, partition key, and consistency.
- Number the critical request flow.
- Mark trust boundaries and third-party systems.
- Add one failure annotation to each important dependency.

Keep the first diagram to 6–9 boxes. Add detail only during deep dives.

