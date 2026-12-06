# Dynamic Pricing Rules System

> **Source:** [Hello Interview — Design a Pricing System](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda) — browser-verified prompt associated with Agoda; no visible round or numeric constraints.

## What was asked

Design a system to define, manage, and apply discounts, tiered prices, and real-time pricing rules. The core problem is rule management and price evaluation, rather than supplier-search aggregation.

**Source boundary:** [Audit of this specific prompt](../../14-browser-source-audit.md#6-pricing-rules); [original-source index](../../sources.md#round-2). No numeric constraints or interview round were visible. Versioning, precedence, APIs, and scale below are proposed solution decisions.

## Beginner guide: a discount needs an unambiguous recipe

Lena manages a room promotion: "10% off weekend stays, but never below the approved floor."
Another author adds a fixed loyalty discount. When a customer qualifies for both,
the engine must know which rule applies first, whether both stack, and how rounding works.

**Actors:** rule author Lena, independent approver, control-plane operators,
quote service, live evaluator, and Product/Finance/Legal reviewing policy outcomes.
**Scope:** manage and apply versioned discounts, tiered prices, and real-time rules.
**Excluded:** full supplier search, payment collection, and a general arbitrary-code execution service.
The source gives the rule-management problem, not a supplied initial architecture or traffic scale.
The DSL, lifecycle, approval/rollout process, and numerical targets below are design choices.

**Simple goal:** approved pricing recipes produce repeatable, explainable results and can be rolled back safely.
Read the explained conflicts and section 8 walkthrough before the lifecycle/API.
Then read the exact evaluation order and tiered-pricing distinction; finish with rollout tests.

| Term | Meaning in Lena's promotion |
| --- | --- |
| DSL / typed facts | Restricted rule language / inputs with declared type and units |
| Precedence / stacking / exclusive group | Which rule wins / whether discounts combine / alternatives that cannot both apply |
| Volume / graduated tier | All units at the reached tier / each quantity band priced separately |
| Control plane / data plane | Manage approved recipes / evaluate live prices |
| Artifact / content hash | Compiled immutable recipe set / identity of its exact contents |
| Atomic swap / pinned version | Replace the whole recipe together / use one exact recipe per evaluation |
| Guardrail / shadow evaluation | Bound final outcomes / compare a new policy without charging its output |
| Version skew / last known good | Workers using different versions / retained approved usable version |

## 1. Clarifying questions

- Rule authors, approval workflow, and regulatory controls?
- Supported conditions/actions and expected rule count?
- Required quote latency/throughput?
- Rule stacking, precedence, exclusivity, and effective scheduling?
- Need experiments, simulation, explanation, and rollback?

## 2. Functional requirements

- Create, validate, approve, version, schedule, and retire rules.
- Conditions over market, channel, product, dates, inventory, customer eligibility, and basket.
- Fixed/percentage discount, markup, fee, floor/cap, and tiered pricing.
- Simulate historical traffic and explain applied rules.
- Roll out gradually and rollback instantly.

## 3. Nonfunctional requirements

- Deterministic evaluation.
- p99 low-millisecond engine latency.
- Control-plane outage does not stop pricing.
- Immutable audit and separation of author/approver.
- Safe DSL with bounded complexity.

## 4. Capacity

Assume 20,000 evaluations/sec and 10,000 active rules. A database query per rule would cause 200 million checks/sec. Compile/index candidate rules in memory so a request evaluates tens, not thousands.

## 5. Entities

```text
rule_set, rule_version, condition, action,
stacking_group, approval, rollout, simulation,
compiled_artifact, evaluation_trace
```

Rule lifecycle:

```text
DRAFT -> VALIDATED -> APPROVED -> SCHEDULED -> ACTIVE -> RETIRED
```

## 6. API

```http
POST /v1/rules
POST /v1/rules/{id}/versions
POST /v1/rule-sets/{version}/simulations
POST /v1/rule-sets/{version}/approvals
POST /v1/rule-sets/{version}/rollouts
POST /v1/rule-sets/{version}/rollback
```

Evaluation is an internal contract receiving normalized typed facts and returning adjustments, rule IDs, a `personalized` flag, and final guardrail result.

## 7. Database and indexes

- Relational control-plane DB for workflow/audit.
- Immutable object/artifact store for compiled snapshots.
- Index rules by status, effective interval, market/channel/product.
- Unique immutable version and content hash.
- Evaluation traces sampled to analytical storage, not hot OLTP.

## Explained issues: ambiguity in rules becomes ambiguity in money

### Discounts do not commute

**Meaning:** applying the same actions in another order can change the total.
**Example:** on a 100-unit base, 10% then 10 units off gives 80; reversing gives 81.
**Impact:** worker order or database retrieval order changes customer prices.
**Fix:** define eligibility, priority, exclusivity, stacking, floors/caps, and rounding order;
reject ambiguous exclusive overlaps rather than rely on arbitrary authoring order.
**Trade-off:** stricter policy reduces flexibility but makes simulations and customer explanations trustworthy.

### "Tiered price" is not one calculation

**Meaning:** volume and graduated tiers have different meanings at boundaries.
**Example:** an order crossing a tier either reprices every unit or only the units in the new band.
**Impact:** invoiced totals differ even when authors believe they configured the same promotion.
**Fix:** encode the tier mode explicitly and test exact boundary quantities with currency rounding.
**Trade-off:** the authoring UI and DSL gain extra concepts; simplifying them away creates hidden ambiguity.

### A remote lookup for every rule makes live evaluation fragile

**Meaning:** storing rules in a DB does not mean evaluating each with a separate live query.
**Example:** 10,000 active rules are checked on every quote at the illustrative 20k evaluations/sec.
**Impact:** database and latency explode; a control-plane incident becomes a pricing outage.
**Fix:** compile immutable indexed candidates locally and bound DSL complexity/remote IO.
**Trade-off:** artifact propagation is not instantaneous and candidate indexing consumes memory;
version readiness and last-known-good policy become operational responsibilities.

### A half-loaded rollout mixes two pricing recipes

**Meaning:** updating individual rule objects in place can expose an inconsistent rule set.
**Example:** the weekend discount is from R8 while its floor remains from R7.
**Impact:** margin protection fails and the original quote cannot be reproduced.
**Fix:** validate/load a full immutable artifact, then atomically swap the active version;
pin each evaluation and quote to one version.
**Trade-off:** retain multiple versions during rollout and route to ready workers;
emergency rollback must separately consider already issued quotes.

### Real-time flexibility can bypass fairness and approvals

**Meaning:** technical permission to reference a field does not make it acceptable pricing policy.
**Example:** an author uses postal code as a proxy for a protected attribute or creates an overly broad fee.
**Impact:** discriminatory/misleading outcomes and revenue changes with a huge blast radius.
**Fix:** allow-listed typed fields, independent approval, impact simulation/distribution checks,
explicit disclosure metadata where applicable, and audit of author/reason/activation.
**Trade-off:** slower publication and legal review are deliberate safeguards; market-specific
regulatory applicability must not be flattened into a universal flight disclosure rule.

### Rolling back a rule cannot rewrite a customer's accepted quote silently

**Meaning:** active policy state and existing price commitments have separate lifecycles.
**Example:** Lena rolls back R8 after a customer receives an unexpired R8 quote.
**Impact:** checkout unexpectedly charges more than the displayed amount.
**Fix:** retain the pinned quote version and apply approved honor/revoke/reprice policy;
if a new price is required, return a new quote and require consent.
**Trade-off:** honoring a bad quote can cost margin; revocation costs trust.
Product/Finance must choose the policy rather than the evaluator improvising it.

## 8. Architecture

```mermaid
flowchart LR
    Author --> Control[Rule Control Plane]
    Control --> Validate[Type / Conflict / Impact Validation]
    Validate --> Registry[(Immutable Registry)]
    Registry --> Compiler[Compiler / Index Builder]
    Compiler --> Artifact[(Signed Rule Artifact)]
    Artifact -. distribute .-> Engine[In-memory Evaluators]
    Quote[Quote Service] --> Engine
    Engine --> Audit[Trace / Metrics]
```

### Architecture walkthrough: publishing a recipe is not pricing a request

This is a conceptual design, not a reported original HLD or fixed deployment topology.
The author branch is control-plane work; the Quote → Engine branch is synchronous evaluation.
Distribution is asynchronous relative to customer requests, despite most other arrows being solid.

| Component / arrow | Responsibility |
| --- | --- |
| Author → Rule Control Plane | Create versions and run lifecycle operations with permission checks |
| Control → Type/Conflict/Impact Validation | Check conditions/actions, units, overlaps, boundedness, and impact |
| Validation → Immutable Registry | Record validated/approved versions and audit; registry is rule truth |
| Registry → Compiler/Index Builder | Turn the selected version into bounded indexed evaluation structures |
| Compiler → Signed Rule Artifact | Publish immutable content with integrity/version identity |
| Artifact → In-memory Evaluators | Distribute, verify, load, and atomically activate a ready version |
| Quote Service → Evaluators | Send normalized facts with one pinned policy identity |
| Evaluator → Trace/Metrics | Record applied rule IDs/guardrails and operational/business outcomes |

Approvals and rollout routing are logical responsibilities of the control plane even though
not separate boxes. Trace storage is not the source of active rules.
Business price commitments belong to the consuming quote service; this engine calculates adjustments.
Audit/trace failures must have an explicit policy: avoid blocking live evaluation on a slow analytics
sink, but retain required governance records durably in the control-plane workflow.

**Happy path — publish R8, then price a room:**

1. Lena drafts typed conditions/actions with explicit tier and stacking semantics.
2. Validation checks types/overlaps/allowed attributes and runs a simulation.
3. An authorized independent approver approves the immutable version.
4. Compiler creates indexed signed R8; rollout waits for selected region/workers to load it.
5. A quote request pins R8 and supplies normalized trusted facts.
6. Evaluator selects candidates, resolves priority/exclusivity, applies compatible actions,
   then floors/caps and currency rounding.
7. It returns adjustments, rule IDs, personalization metadata, and guardrail result.
8. The quote service persists its price/version; trace/metrics describe the evaluation.

**Update/rollback:** R9 is a new artifact, never an in-place mutation of R8.
Canary compares outcomes by market and readiness; a kill switch changes selected activation.
Existing pinned quotes need their own expiry/honor/reprice rules.
Retiring R8 from new traffic does not immediately make it safe to delete its audit/history.

**Failure recovery:** control-plane downtime leaves approved loaded evaluators running.
Corrupt/missing artifacts fail verification and never replace last known good.
Conflicting rules block approval; a bad-but-valid active rule requires rollback and impact review.
Rebuild artifacts from the registry after worker loss; replay simulations from pinned historical facts.

**Trade-offs:** compiled local evaluation buys latency and outage independence at the cost of
artifact/version management. A typed DSL deliberately excludes unbounded scripts and arbitrary IO.
Readiness-aware activation avoids mixed recipes but may delay launch across a slow region.
Approval, audit, and immutable versions are governance boundaries, not a claim that the source mandated them.

## 9. Components

- Typed DSL prevents arbitrary code/remote IO.
- Validator checks type, units, overlap, conflict, margin, blast radius, and the attribute allow-list.
- Compiler builds market/channel/time candidate indexes.
- Evaluator atomically swaps immutable versions.
- Rollout controller maps market/traffic to one version.

## 10. Evaluation flow

```mermaid
sequenceDiagram
    participant Q as Quote Service
    participant E as Rule Engine
    participant R as In-memory Rules
    Q->>E: Normalized facts + pinned version
    E->>R: Select indexed candidates
    E->>E: Evaluate, resolve stacking, apply guardrails
    E-->>Q: Adjustments + explanation
```

Order: eligibility -> priority -> exclusive stacking group -> compatible actions -> floors/caps -> currency rounding.

## 11. Scaling and partitioning

- Stateless evaluators scale horizontally.
- Rule artifacts replicated regionally.
- Partition candidate indexes by market/product/channel.
- Keep one request on one version; no mixed rollout.
- Large simulations run asynchronously on analytical compute.

## 12. Caching and queues

- Entire immutable compiled snapshot stays in memory.
- Cache reference facts only by version.
- Publish approved artifacts asynchronously through signed/versioned events.
- Queue simulations and impact analysis; evaluation remains synchronous.

## 13. Failures

- New artifact invalid/unloadable: remain on last known good.
- Control plane down: existing pricing continues.
- Conflicting rule: block approval or require explicit resolution.
- Bad active rule: kill switch/rollback version; preserve audit.
- Broad rule causes overload: DSL complexity limits and candidate indexes.

## 14. Consistency and availability

- Control plane is strongly consistent for approval/version state.
- Distribution is eventual, but activation references an immutable version and region readiness.
- Data plane favors availability with last known good, never an unknown default.
- Quote pins version for repeatability.
- Honor-or-reprice: a quote keeps its pinned version until `valid_until`; a new version never silently changes it. If the price differs at booking (e.g., after a kill switch), return `PRICE_CHANGED` with a new quote (`quote_id`, total, `valid_until`). Never auto-accept: the customer resubmits with the new `quote_id`, unless the honor-or-reprice policy (Product with Finance) absorbs a within-tolerance change.
- RPO/RTO: rule registry, approvals, and audit log need RPO ≈ 0 (synchronous/quorum replication) and RTO in minutes; compiled artifacts are rebuildable from the registry, and evaluators keep pricing on last known good meanwhile.

## 15. Trade-offs

- Generic script: flexible but unsafe/non-deterministic.
- Hard-coded logic: fast initially but unmaintainable. Migration: shadow-evaluate the DSL against the legacy path on live traffic, cut over per market behind a flag, and keep the legacy path as rollback until differential results match.
- Typed DSL: recommended balance.
- Precedence simplicity may reject some business flexibility; explicit policy beats ambiguous stacking.

## Tiered pricing

Encode whether pricing is **volume** (all units use reached tier) or **graduated** (each band priced separately). Test exact boundaries and currency rounding.

## Compliance and fairness (regulatory summary, not legal advice)

- **Allowed facts:** conditions may use only allow-listed fields; protected attributes and their proxies (e.g., a postal code standing in for ethnicity) are excluded. The validator rejects other fields, and distribution analysis on simulations checks outcomes for proxy effects.
- **Personalized prices (EU):** Directive (EU) 2019/2161 (Omnibus) inserted CRD Article 6(1)(ea): disclose when a price is personalized through automated decision-making. Demand-based dynamic pricing without personalization is not covered, and CRD Article 3(3)(k) excludes passenger transport services from Article 6, so the duty covers in-scope services such as hotel stays but not flight-only contracts. Rules using customer-level facts are tagged at approval, and the evaluator returns `personalized: true` so the UI shows the disclosure.
- **Reference ("was") prices (EU):** the PID Article 6a prior-price rule (lowest price in the prior 30 days for reduction announcements) applies to goods, not services (Commission Notice 2021/C 526/02, snippet-only). Misleading reference prices for services such as rooms and flights fall under the UCPD; see also CJEU C-330/23 (September 26, 2024) on reduction announcements. Store price history and the reference-price basis per rule version so every strike-through price is provable.
- **US lodging:** FTC Rule on Unfair or Deceptive Fees, 16 CFR Part 464 (published January 10, 2025, 90 FR 2066; effective May 12, 2025): short-term lodging and live-event tickets must display the total price including all mandatory fees. A `fee` action declares `mandatory` or `optional`, and mandatory fees are in the displayed total, never added at checkout.
- **Decision rights:** Product owns disclosure UX and honor-or-reprice (tolerance with Finance); Legal/Compliance owns regulatory text and reviews the allow-list; the owning engineering team owns the engine SLOs and on-call.

## Testing/metrics

Golden tests, property tests, conflict/overlap tests, differential old/new traffic, shadow evaluation, historical simulation, canary, artifact corruption, and rollback. Measure engine p99, candidates evaluated, guardrail triggers, rule coverage, business impact, and version skew.

## Follow-ups

**How resolve same-priority rules?** Stable rule ID only as deterministic tie-breaker; preferably reject ambiguous exclusive overlap.  
**Database per request?** No; compile immutable snapshots.  
**How audit?** Immutable versions, author/approver, reason/ticket, simulation, rollout, and applied rule IDs.

**Interviewer checkpoint:** After the rule model, pause: "May rules use customer-level attributes (personalization, which triggers EU disclosure and fairness review), or only market, channel, inventory, and demand signals?"

## Learning resources

Question evidence: [original prompt](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda)
and [specific audit](../../14-browser-source-audit.md#6-pricing-rules).
**Technical learning, not question evidence:**

- [ISO 4217](https://www.iso.org/iso-4217-currency-codes.html): understand currency exponents when testing rounding and tiers.
- [PostgreSQL transactions](https://www.postgresql.org/docs/current/tutorial-transactions.html): learn atomic lifecycle/audit updates for version approval and activation metadata.
- [SRE: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): learn operational signals for evaluator latency and rollout incidents.
- [EU Consumer Rights Directive](https://eur-lex.europa.eu/eli/dir/2011/83/2026-09-27/eng): study the scope/exclusions behind personalization disclosure rather than assuming all dynamic prices trigger it.

## Spoken close

> I separate a governed relational control plane from a high-availability in-memory data plane. A constrained typed DSL is validated, compiled, signed, versioned, simulated, canaried, and atomically swapped. Every quote pins one version and returns an explanation, while last known good rules survive control-plane failure.

