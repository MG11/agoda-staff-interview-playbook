# Concert Booking / Flash Sale

> **Source:** [LeetCode — Agoda Bangkok Staff Software Engineer, July–August 2025](https://leetcode.com/discuss/interview-experience/7082771) — browser-verified architecture-round report emphasizing flash-sale bottlenecks, trade-offs, scale, metrics, and telemetry.

## What was asked

Design a concert-booking system resembling a flash sale. Discuss bottlenecks, architectural trade-offs, scale, metrics, and telemetry when many customers compete for limited tickets.

**Source boundary:** [Audit of this report's architecture-round prompt](../../14-browser-source-audit.md#12-booking-review-and-concert-flash-sale); [original-source index](../../sources.md#round-3). No traffic count or hold duration was stated. The waiting room, inventory model, payment ordering, and numerical estimates below are proposed practice decisions.

## Beginner guide: the queue protects the sale, not just the website

Imagine the fictional Aurora concert opens at noon. Jae joins before launch and
five million other fans arrive nearly together for 100,000 tickets. Even if every
fan can load the page, only a controlled number should attempt inventory writes.

**Actors:** fans, organizer/Product, bot-defense team, waiting room/admission,
inventory owner, payment provider, ticket workers, and sale operators.
**Simple goal:** preserve scarce-ticket correctness and an auditable access policy
while the demand burst is far larger than the number of possible winners.

**Scope:** launch overload, fairness, approximate status, holds/payment, operational
pause/resume, recovery, and telemetry. Resale, artist management, and a full entry
scanning system are excluded unless asked. This variant emphasizes sale operation,
not just the generic ticket database.

**Original versus practice:** concert/flash-sale architecture and bottleneck discussion
are reported, but no starting diagram, traffic number, or hold duration is disclosed.
Aurora, the five-million burst, queue algorithm, and admission rate are practice
assumptions. Do not present them as Agoda's actual scale or queue policy.

Read this guide, the issue stories, and HLD walkthrough first. Then study capacity
and status broadcast together; read inventory/payment state and game-day tests last.
The 15 numbered sections retain the detailed design and all assumption labels.

### Small glossary

| Term | Meaning during Aurora's launch |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| Pre-queue / waiting room | Pre-sale ranking / buffer before checkout admission |
| Rank / admitted cursor / epoch | Queue position identity / admitted boundary / sale-generation identity |
| Headroom | Capacity minus sold tickets and currently active holds |
| Admission token / nonce | Bounded permission to try buying / one-use identity |
| GA / shard | Quantity-based standing inventory / disjoint ownership partition |
| Hold / capture | Temporary inventory claim / collection of authorized money |
| Fencing / idempotency | Rejecting stale owners / safe repeat of one operation |
| CDN / coalescing | Edge-cached reads / sharing identical origin work |
| SLO / p99 / RPO / RTO | Target / tail latency / tolerated loss / recovery time |

### Issues explained: a fair queue can still fail if the sale path is wrong

These are implementation risks to evaluate, not source-disclosed defects.

#### Waiting-room polling becomes the next overload

**Meaning:** placing buyers in a queue does not help if each status poll hits origin.
**Example:** five million fans poll every five seconds: one million requests/sec.
**Impact:** queue APIs and data stores fail before inventory admission even begins.
**Fix:** publish a small CDN-cached event admission cursor; signed ranks let clients
estimate their position locally. Protect personalized token issuance separately.
**Tradeoff:** estimates are approximate and edge content lags briefly. Personalized
queue data must not leak through a shared CDN cache.

#### Confusing “all held” with “all sold”

**Meaning:** a temporary reservation can expire or its payment can fail.
**Example:** 100,000 tickets become held in about 50 seconds, but many buyers abandon.
**Impact:** declaring final sold-out strands fans who could buy reopened inventory;
continuing admission floods the hold path when nothing is currently claimable.
**Fix:** pause admission at zero headroom, broadcast “none now, may reopen,” and resume
on safe hold release; announce final sold-out only when sold equals capacity.
**Tradeoff:** the sale needs continuous state feedback and careful messaging rather
than a single queue-drain timer or cached boolean.

#### Scaling compute after the burst has already arrived

**Meaning:** autoscaling and database provisioning are slower than a synchronized launch.
**Example:** most fans arrive in 60 seconds while new workers take minutes to start.
**Impact:** saturated pools, retries, and failed confirmations occur before scale-up.
**Fix:** pre-scale/warm CDN, queues, pools, and quotas; meter admissions by DB/payment
health and reserve confirmation/reconciliation capacity ahead of new browsing.
**Tradeoff:** idle launch capacity costs money. The documented GMV comparison explains
why a short period of headroom is preferable to a failed sale.

#### Losing fairness state or changing rank during failover

**Meaning:** fairness is durable algorithm state, not merely calling a queue FIFO.
**Example:** a restart assigns new random ranks or accepts old replayed admission tokens.
**Impact:** bots get extra opportunities and fans cannot audit whether ordering was honored.
**Fix:** persist immutable entry rank/seed and epochs, bind tokens to account/event/nonce,
and fence promotion; record policy decisions and retain appeal/accessibility paths.
**Tradeoff:** durable queue state and risk controls add complexity and identity friction.
Random pre-queue versus FIFO is a published product choice, not a universal fairness law.

## 1. Clarifying questions

- Assigned seats, GA, or both?
- Expected concurrent arrivals, tickets, sections, and purchase limits?
- FIFO, lottery, or randomized waiting-room fairness?
- Hold/payment duration and resale/transfer?
- Geographic, anti-bot, and accessibility requirements?

## 2. Functional requirements

- Publish event and static seat map.
- Join pre-queue/waiting room.
- Fairly admit users at bounded rate.
- View approximate availability.
- Hold inventory, purchase (authorize and capture), cancel/refund, issue ticket.
- Support operator pause and incident recovery.

## 3. Nonfunctional requirements

- Never exceed capacity.
- Survive massive synchronized burst.
- Auditable fairness and anti-bot controls.
- Graceful degradation and fast kill switches.
- Durable order/payment recovery.
- Compliance (regulatory summary, not legal advice):
  - FTC Rule on Unfair or Deceptive Fees, 16 CFR Part 464 (published January 10, 2025, 90 FR 2066; effective May 12, 2025): live-event tickets must display the total price including all mandatory fees.
  - BOTS Act, 15 U.S.C. 45c: prohibits circumventing ticket issuers' access controls/purchase limits and reselling tickets obtained that way; our queue, challenges, and purchase limits are such controls, so keep evasion telemetry auditable.

## 4. Capacity

Assume 5 million users arrive in 60 seconds for 100,000 tickets:

```text
arrival burst ≈ 83,333 users/sec
maximum winners = 2%
if inventory safely handles 2,000 hold attempts/sec,
waiting room must absorb and meter the remaining burst

status polling: 5M users polling every 5–10 s ≈ 0.5–1M requests/sec
sell-out: 100,000 tickets ÷ 2,000 holds/sec ≈ 50 s (one ticket per hold)
queue drain: 5,000,000 ÷ 2,000 admissions/sec = 2,500 s ≈ 42 min
```

Static assets may reach millions of requests/sec and belong on CDN. Status polling must never reach the origin per user, and because inventory can be fully held in ~50 s while the queue takes ~42 min to drain, status must be broadcast early (sections 9 and 12).

Illustrative cost (illustrative assumption, not vendor quotes):

```text
CDN status polls: 0.5–1M req/s × 2,500 s ≈ 1.25–2.5B requests
  at $1 per million ≈ $1.25k–2.5k per on-sale (upper bound)
pre-scaled fleet: 300 instances × 3 h × $0.50/h ≈ $450
GMV: 100,000 tickets × $100 ≈ $10M
infrastructure < 0.1% of GMV, so correctness and fairness drive the design
```

## 5. Entities/state

```text
event, queue_entry, admission_token, seat/section_inventory,
hold, hold_item, order, payment_attempt, ticket, fairness_audit

hold/order: HOLD_ACTIVE -> PAYMENT_PENDING (payment_deadline_at)
            -> CONFIRMED (only after capture) | PAYMENT_FAILED | PAYMENT_UNKNOWN
```

Admission token binds event, account/device, admission epoch, expiry, and nonce.

## 6. API

```http
POST /v1/events/{id}/queue-entries
GET  /v1/queue-entries/{id}             # admission token once rank <= admitted_up_to
GET  /v1/events/{id}/admission-cursor   # CDN-cached admitted_up_to, 1–2 s TTL
GET  /v1/events/{id}/availability
POST /v1/holds             # admission token + idempotency key
POST /v1/orders            # idempotency key
GET  /v1/orders/{id}
```

Do not promise exact queue position unless the algorithm can preserve it under failover.

## 7. Database/indexes

- Durable queue/admission store, strongly consistent per event/epoch.
- Inventory relational/consensus-backed partition by event/section.
- Assigned seat key `(event_id, seat_id)`.
- GA aggregate plus owned `hold_item`.
- Unique `(event_id, account_id, purchase_limit_scope)`.
- Hold expiry index, payment-deadline index `(state, payment_deadline_at)`, and transactional outbox.

## 8. Architecture

```mermaid
flowchart LR
    User --> CDN
    User --> Edge[WAF / Bot / Device Signals]
    Edge --> Queue[Pre-Queue / Waiting Room]
    Queue --> Admit[Admission Controller]
    Admit --> Booking[Booking API]
    Booking --> Cache[(Advisory Availability)]
    Booking --> Inv[Inventory Owner]
    Inv --> DB[(Event Shards + Outbox)]
    Booking --> Pay[Payment Workflow]
    DB -. events .-> Bus[(Event Bus)]
    Bus --> Ticket[Ticket / Notification]
    Control[Operator Control Plane] --> Admit
```

### Architecture walkthrough: the admission loop and the purchase loop

This is a **conceptual HLD**, not an actual on-sale deployment. Solid arrows show
calls/access; dotted DB events are background facts. The operator branch controls
intake, not a back door for editing sold seats.

- **User → CDN:** serve event content, seat geometry, and public cached status.
  A cached cursor may estimate admission but cannot authorize a hold by itself.
- **User → WAF/Bot/Device Signals:** filter obvious abuse before expensive queue state.
  Challenges and identity signals inform risk; they are not inventory authority.
- **Edge → Pre-Queue/Waiting Room:** assign/persist queue identity and policy rank.
  This store owns admission ordering, not ticket capacity.
- **Queue → Admission Controller:** examine eligible entries and issue bounded tokens
  at a rate based on downstream health and remaining headroom.
- **Admission → Booking API:** fans present tokens on booking requests. The API validates
  event/account/epoch/expiry/nonce and cannot trust rank alone.
- **Booking → Advisory Availability:** read approximate seats/sections; it is display
  state and can lag a transaction.
- **Booking → Inventory Owner → Event Shards + Outbox:** atomically claim capacity and
  account allowance under one section/event owner. This is inventory truth.
- **Booking → Payment Workflow:** execute durable authorize/capture/confirmation outside
  DB locks. Its PSP calls/status recovery are detailed in the sequence diagram.
- **DB → Event Bus → Ticket/Notification:** committed confirmed facts issue tickets;
  availability/status refresh is another derived consumer even if not drawn.
- **Operator Control Plane → Admission:** versioned controls reduce/pause/resume intake.
  Health and headroom feedback logically feed this loop though arrows are omitted.

Payment operation records and expiry/reconciliation workers are compressed into
the workflow/inventory responsibilities, not omitted correctness requirements.
Queue ordering is strong per policy/event epoch; public estimates can be eventual.

#### Numbered happy path

1. Jae loads warmed static content and joins the durable pre-queue.
2. At launch the published policy orders eligible entries; late arrivals follow it.
3. Admission checks capacity/health and issues Jae a valid bounded token.
4. The booking API verifies it; inventory conditionally creates his owned hold.
5. Payment-pending records a deadline that ordinary expiry cannot override.
6. Authorize/capture succeeds; inventory commits sold and the order becomes confirmed.
7. Outbox facts issue tickets and refresh advisory availability/headroom.
8. Admission slows or pauses as headroom shrinks; status reaches the rest of the queue
   through CDN broadcast rather than millions of origin queries.

#### Abandonment, cancellation, and reopening

1. A safely expired unpaid hold releases its owned capacity with a version check.
2. A definite payment failure voids any authorization and releases the hold.
3. Unknown capture retains the hold for reconciliation; it is not “free” capacity.
4. Reopened headroom resumes paused admission while fans see “may reopen” status.
5. Post-confirmation cancellation follows refund/resale policy; only an authorized
   inventory transition returns the ticket to sale.
6. An operator pause does not cancel already-confirmed purchases or halt payment repair.

#### Recovery and tradeoffs

Queue restart preserves rank and epoch; token replay is rejected on redemption.
Inventory failover fences the old owner while admission pauses. Payment ambiguity
is resolved by provider identity before release. Cache loss rebuilds derived views
under request coalescing and admission limits, not unrestricted DB reads.
The controller must react conservatively to stale health; oscillating admission
would worsen overload. Dynamic admission and audit improve sale resilience at the
cost of a real control plane, rehearsed runbooks, and clear operator decision rights.

## 9. Components

- CDN serves immutable event content.
- Edge blocks obvious automation before queue state.
- Queue absorbs burst; admission uses downstream health feedback.
- Admission controller admits only while `capacity − sold − active_holds > 0`; at 0 it pauses (does not stop) admission, because expiring or failed holds can reopen inventory, and resumes when headroom returns.
- Status broadcast: publish "none available now, may reopen" as soon as headroom reaches 0, and final sold-out only when `capacity − sold = 0`; most of the queue learns this in seconds instead of waiting up to ~42 minutes.
- Inventory enforces capacity.
- Payment/order workflow authorizes and captures, confirms only after capture, and reconciles unknown outcomes (section 10).
- Control plane can reduce admission, pause sale, or disable a section.

## 10. Critical flow

```mermaid
sequenceDiagram
    participant U as User
    participant Q as Waiting Room
    participant A as Admission
    participant I as Inventory
    participant P as Payment
    participant X as PSP
    U->>Q: Join before/on sale
    Q->>A: Eligible entry
    A-->>U: Signed bounded token
    U->>I: Hold exact inventory
    I-->>U: Hold + expiry
    U->>P: Pay (hold_id + idempotency key)
    P->>I: Hold -> PAYMENT_PENDING + payment_deadline_at
    P->>X: Authorize, then capture (stable key per attempt)
    alt Captured
        P->>I: Confirm held units -> SOLD
        P-->>U: CONFIRMED
    else Declined or capture failed
        P->>X: Void authorization if one exists
        P->>I: Release hold
        P-->>U: FAILED
    else Unknown
        P->>I: Keep seats held, extend hold
        P-->>U: PROCESSING (PAYMENT_UNKNOWN)
    end
```

- Confirm only after capture succeeds, or use one immediate-sale call; invariant `Σcaptured ≤ authorized`.
- Capture unknown: the seat stays held under `PAYMENT_UNKNOWN` with an extended hold; reconcile by the known provider ID and retry only with the same idempotency key.
- Capture failed (after soft-decline retries): void the authorization and release the seat, which can reopen inventory and resume paused admission.
- A scanner on `(state, payment_deadline_at)` resolves overdue `PAYMENT_PENDING` holds by these rules; it never releases a seat whose capture may have succeeded.

## 11. Scaling/partitioning

- One logical event home region; shard huge events by disjoint section/block.
- Admission rate dynamically follows inventory DB lock/CPU/p99 and payment health.
- Queue partition may be event/epoch buckets, with a deterministic fairness algorithm.
- Reserve capacity for retries/confirmations over new browsing.
- Avoid per-request global counters in the hottest path.
- Pre-scale before the on-sale: warm the CDN and pre-provision API, queue, and DB capacity, connection pools, and quotas; reactive autoscaling is too slow for a 60-second burst.
- Game day: rehearse the on-sale with synthetic load (including bots), pause/resume, kill switches, and region failover.

## 12. Cache/queues

- CDN and Redis/cache absorb seat-map/approximate availability reads.
- Queue status: the signed queue token carries the user's rank; clients poll one CDN-cached `admitted_up_to` cursor per event (1–2 s TTL) and compute an approximate position locally, so 0.5–1M polls/sec hit the CDN, not the origin. Alternative: SSE from an edge fan-out tier, at the cost of millions of open connections.
- Cache cannot allocate inventory.
- Durable delayed expiry and order event queues.
- Separate priority classes: confirm/reconcile > hold > availability refresh > notification.
- Random TTL jitter/coalescing prevents stampede.

## 13. Failures

- Queue failover: preserve immutable entry rank/random seed and admission epoch.
- Token replay: nonce/account/event binding and one-use redemption.
- Oversubscription: reduce admission automatically; correctness remains in DB.
- Payment or capture timeout: hold fenced in `PAYMENT_PENDING`, then `PAYMENT_UNKNOWN` with an extended hold; reconcile by the known provider ID; void/release only on a definite failure.
- Region loss: fence old inventory writer before promotion.
- Bot adaptation: layered signals, velocity, challenge, purchase limits; support appeal/accessibility.

## 14. Consistency/availability

- Strong inventory/order ownership.
- Queue estimate and availability display can be eventual.
- Prefer rejecting/queuing during partition to selling twice.
- Fairness means a published deterministic policy and auditable execution, not only FIFO wording.
- Notifications/tickets eventually follow confirmed order.
- RPO/RTO: holds, orders, payments, and sold inventory need RPO ≈ 0 (synchronous multi-AZ/quorum replication) and RTO of minutes, with admission paused during fenced failover; queue entries, ranks/seed, and admission epochs also need RPO ≈ 0 so fairness survives failover; availability cache and the CDN cursor are rebuildable (no RPO; RTO = warm-up).

## 15. Trade-offs

FIFO is intuitive but vulnerable to clock/network edge and operational complexity; randomized pre-queue is often fairer for synchronized launches. Pessimistic locks are simple for tiny seat sets but must stay short; conditional version updates reduce lock waits. Strict purchase limits add identity friction but deter concentration.

## Testing/metrics

Property-test `held + sold <= capacity`; millions-to-one burst; fairness distribution and failover; duplicate token/API/webhook; bot flood; hold/payment expiry races; capture failed/unknown after authorization; zero-headroom pause and resume on hold expiry; operator pause/resume and region failover. Track arrivals, admitted rate, queue age/abandonment, token redemption, hold conflict/expiry, inventory DB saturation, purchase conversion, payment and capture unknowns, `PAYMENT_PENDING` past `payment_deadline_at`, confirmed invariant, bot challenge, and fairness distribution.

Migration/rollback: freeze deploys during the on-sale window; control-plane configuration (admission rate, pause flags) is versioned and instantly revertible; new flows ship behind per-event flags, with in-flight orders pinned to the flow version they started with.

Decision rights: Product owns queue policy, sold-out/may-reopen messaging, and, with each organizer, purchase limits; Payments owns capture policy (Finance signs off); Risk owns bot thresholds; Legal/Compliance owns fee-disclosure and BOTS Act text; the owning engineering team owns SLOs, on-call, and pause/resume during the sale.

## Follow-ups

**How protect the DB?** Queue/admission before booking plus read offload and bounded retries.  
**How ensure fairness?** Immutable queue identity/rank or committed random seed, signed admission, and audits.  
**What if Redis loses availability?** Rebuild advisory view; authoritative inventory remains intact.

**Interviewer checkpoint:** After capacity, pause: "With ~50 s to sell out and ~42 min to drain the queue, may I broadcast availability status early and pause—not stop—admission when sellable inventory reaches zero?"

## Learning resources

Evidence: [concert flash-sale report](https://leetcode.com/discuss/interview-experience/7082771)
and [architecture-round audit](../../14-browser-source-audit.md#12-booking-review-and-concert-flash-sale)
state the focus without numeric traffic constraints.
These are **technical learning, not evidence of Aurora or a specific queue policy**:

- [Google SRE handling overload](https://sre.google/sre-book/handling-overload/): admission/load shedding and why retries can amplify a burst.
- [Google SRE alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): measurable health signals and error-budget alerts during a sale.
- [PostgreSQL explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html): short inventory transactions and contention limits.
- [Stripe payment holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method): separate authorization/capture and safe hold lifetimes.

## Spoken close

> The flash-sale problem is overload control before it is storage scale. I absorb the synchronized burst at CDN and a fair durable waiting room, meter signed admissions from live downstream health, and enforce capacity with short atomic inventory transactions, pausing admission and broadcasting status early when sellable inventory hits zero. Confirm-after-capture payment with idempotent recovery, writer fencing, and fairness telemetry make the system both correct and operable.

