# Dynamic Pricing Rules System

> **Source:** [Hello Interview — Design a Pricing System](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda) — browser-verified prompt associated with Agoda; no visible round or numeric constraints.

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

Evaluation is an internal contract receiving normalized typed facts and returning adjustments, rule IDs, and final guardrail result.

## 7. Database and indexes

- Relational control-plane DB for workflow/audit.
- Immutable object/artifact store for compiled snapshots.
- Index rules by status, effective interval, market/channel/product.
- Unique immutable version and content hash.
- Evaluation traces sampled to analytical storage, not hot OLTP.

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

## 9. Components

- Typed DSL prevents arbitrary code/remote IO.
- Validator checks type, units, overlap, conflict, margin, and blast radius.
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

## 15. Trade-offs

- Generic script: flexible but unsafe/non-deterministic.
- Hard-coded logic: fast initially but unmaintainable.
- Typed DSL: recommended balance.
- Precedence simplicity may reject some business flexibility; explicit policy beats ambiguous stacking.

## Tiered pricing

Encode whether pricing is **volume** (all units use reached tier) or **graduated** (each band priced separately). Test exact boundaries and currency rounding.

## Testing/metrics

Golden tests, property tests, conflict/overlap tests, differential old/new traffic, shadow evaluation, historical simulation, canary, artifact corruption, and rollback. Measure engine p99, candidates evaluated, guardrail triggers, rule coverage, business impact, and version skew.

## Follow-ups

**How resolve same-priority rules?** Stable rule ID only as deterministic tie-breaker; preferably reject ambiguous exclusive overlap.  
**Database per request?** No; compile immutable snapshots.  
**How audit?** Immutable versions, author/approver, reason/ticket, simulation, rollout, and applied rule IDs.

## Spoken close

> I separate a governed relational control plane from a high-availability in-memory data plane. A constrained typed DSL is validated, compiled, signed, versioned, simulated, canaried, and atomically swapped. Every quote pins one version and returns an explanation, while last known good rules survive control-plane failure.

