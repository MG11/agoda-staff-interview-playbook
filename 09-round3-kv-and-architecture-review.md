# Round 3 — Distributed Key-Value Store and Architecture Comparison

Two different questions live here. Part A builds a storage contract; Part B
evaluates whatever designs the interviewer supplies. More boxes or an AP store
are not automatically better for a booking/payment invariant.

| Respective source | What was asked and source boundary | Further worked answer |
| --- | --- | --- |
| [2021 KV report](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) | Software Engineer Round 3: distributed KV, CAP/eventual consistency and key-range routing; no PB/QPS figures or original topology, not current Staff-specific evidence | [KV solution](individual-solutions/round3/09-distributed-key-value-store.md) |
| [Architecture comparison report](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) | Round 3: compare supplied designs, pros/cons/use cases, bottlenecks/fixes and another HLD; actual diagrams and new product undisclosed | [Comparison solution](individual-solutions/round3/07-compare-architectures.md) |

See [KV audit](14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow),
[comparison audit](14-browser-source-audit.md#11-staffsse-flight-booking-and-architecture-comparison)
and [source index](sources.md#round-3). Dynamo-style/CP alternatives, capacity
numbers, storage engine and all teaching sketches are synthesis, not reconstructed
Agoda designs. Sources were not externally re-audited for this change.

---

# Part A — Distributed key-value store

## Beginner story: two devices can write before copies agree

Mina stores `traveler:mina:preferences` on A, B and C. During a partition, one
device changes language and another changes seat preference. An available store
may accept both versions. It must say who merges them and what “write succeeded”
guarantees; counting replicas alone cannot decide the business meaning.

**Actors:** application clients, coordinator/smart client, metadata control plane,
replica storage nodes and repair operators. **Scope:** single-key read/write/delete,
routing, replication, repair and membership. **Excluded:** automatic SQL/range
transactions, inventory correctness and strict CAS in AP mode.

| Small glossary | Meaning for Mina's key |
| --- | --- |
| Shard / replica | Portion of keyspace / copy of that portion |
| Hash token / virtual node | Computed key position / smaller placement range assigned to a node |
| N / R / W | Replica count / required read replies / required write acknowledgments |
| Causal context / sibling | Versions the caller has seen / concurrent version not superseded |
| WAL / fsync / memtable | Durable pending-write log / flush to stable storage / recent in-memory writes |
| SSTable / compaction | Immutable sorted on-disk data / background merge and cleanup |
| Tombstone / anti-entropy | Versioned delete marker / comparing and repairing replica divergence |
| AP / CP / linearizable | Prefer availability during partitions / preserve one consistent order / operations behave as one real-time history |

### Key issues: meaning, example, impact and remedy

| Issue / example | Impact | Fix / trade-off |
| --- | --- | --- |
| Assume `R+W>N` makes all operations linearizable | Concurrent/partial/sloppy writes violate promised ordering | Declare causal conflict semantics or use consensus/appropriate register protocol; stronger ordering reduces partition availability |
| Wall-clock “latest wins” silently discards a device's write | Valid preference lost | Return siblings/context or declared merge policy; conflict metadata/client complexity |
| ACK before durable WAL flush | Correlated crash loses “successful” writes | fsync before ACK, possibly group commit; durability costs latency |
| Delete by removing only one row | Offline replica restores deleted value | Replicated tombstone retained through repair window; storage/compaction cost |
| Hashing assumed to cure one extremely hot key | One replica group still saturates | Cache/coalesce reads or type-safe sharded updates; cannot salt arbitrary point writes transparently |
| New owners serve before safe transfer/fencing | Two ownership views or missing data | Versioned routing epoch, checked transfer and fenced cutover; more control-plane work |
| Repair runs at full speed during overload | Foreground latency and recovery both collapse | Reserve headroom and bound background bandwidth; repair takes longer |

## 1. Clarify the contract

The design changes completely based on:

- Value size and total data.
- Read/write QPS and latency.
- Read-after-write, monotonic, eventual, or linearizable consistency.
- Availability during network partition.
- Multi-region behavior.
- Range scans/transactions or only point operations.
- TTL, compare-and-set, and watch support.

Assume a Dynamo-style, highly available point-key store:

- `get`, `put`, `delete` with causal context and optional TTL; strict CAS (`if_version`) only in a consensus-backed keyspace.
- Values up to 1 MB; typical 1 KB.
- 1 million peak operations/second, 80% reads.
- 10 PB logical data.
- p99 under 20 ms in-region.
- Multi-AZ, eventually consistent by default.
- Tunable quorum per request.
- No multi-key transaction or range scan.

State:

> I am choosing an AP-leaning store because the prompt emphasizes availability and eventual consistency. If linearizable writes are required, I would use a leader/consensus group per shard and accept reduced availability or higher latency during partitions.

## 2. API

Causal-context API, following Dynamo (SOSP 2007) §4.1:

```text
get(key, consistency) -> {values[], context}
    # >1 value = siblings (concurrent versions); context covers all of them

put(key, value, context?, ttl?, consistency) -> {context}
    # context from a get: the write supersedes exactly the versions it covers
    # no context: concurrent with existing versions -> adds a sibling
    #   (overwrites only if the keyspace explicitly declares LWW)

delete(key, context?) -> {context}
    # writes a tombstone; same context and consistency rules as put

consistency = ONE | QUORUM | LOCAL_QUORUM | EACH_QUORUM

# consensus-backed keyspaces only; AP keyspaces reject if_version:
put(key, value, if_version, ttl?) -> new_version | CONFLICT    # strict CAS
```

Constraints:

- Key and value size limits.
- Request deadline and idempotency/request ID.
- Read-modify-write is `get` → merge siblings → `put` with the returned context, which resolves exactly the siblings it saw.
- Strict CAS (`if_version`) is routed to a leader/consensus shard; no AP consistency level emulates it.
- `context` and `if_version` are opaque tokens.
- Batch endpoint is bounded and does not imply atomicity across keys.

## 3. Capacity

At 1 million ops/sec and 1 KB average payload:

```text
logical data transfer ≈ 1 GB/sec before replication/protocol
writes = 200,000/sec × N=3 (sent to all replicas, acknowledged at W=2) = 600,000 replica writes/sec
reads  = 800,000/sec × R=2 = 1,600,000 replica reads/sec
total  = 2.2M replica operations/sec, excluding read repair, hinted handoff, and anti-entropy
```

At 10 PB logical and RF=3:

```text
10 PB logical ≈ 10 trillion 1 KB items (or fewer, larger values)
× RF=3 ≈ 30 PB replicated, before compaction/metadata overhead
provisioned raw at 50–70% target utilization = 30/0.7 ≈ 43 PB to 30/0.5 = 60 PB
example: 16 TB usable per node (illustrative assumption) ≈ 2,700–3,750 storage nodes
```

Plan for:

- 50–70% disk utilization to preserve compaction/recovery headroom.
- Network for replication and repair.
- Rebuild bandwidth as a first-class capacity constraint.
- Node count is storage-bound: 2.2M replica ops/sec ÷ 2,700–3,750 nodes ≈ 600–800 replica ops/sec per node.
- Figures are for one region (N=3 across AZs); a full DR region doubles storage.

## 4. Partitioning

Hash the key into a large token space and assign virtual nodes/ranges to physical nodes.

Why:

- Even distribution for unknown key patterns.
- Virtual nodes make heterogeneous capacity and rebalancing easier.
- Add/remove node moves only affected ranges.

Metadata options:

- Strongly consistent small control plane storing ring/range ownership.
- Gossip for liveness and dissemination.

Clients can:

- Send to any coordinator, which routes to replicas.
- Cache partition metadata and route directly, with refresh on stale routing.

## 5. Replication

Replication factor `N=3`, preferably across three availability zones.

Replica placement must account for failure domains, not merely the next three node IDs.

For multi-region:

- Replicate within region for low latency.
- Asynchronous cross-region replication for disaster recovery/eventual global reads, or
- Consensus across regions for linearizability at WAN latency.

Make the chosen consistency explicit.

## 6. Quorum

For `N=3`:

- `W=2`, `R=2` gives quorum intersection under normal assumptions.
- `W=1`, `R=1` gives lowest latency and highest operation availability, but the weakest consistency/durability guarantees; stale reads and lost acknowledged writes after failures are possible.
- `W=3` improves replica durability at higher tail latency/lower availability.

Multi-region levels (Cassandra naming):

- `LOCAL_QUORUM`: quorum in the coordinator's region only. In-region latency, but other regions converge asynchronously: a region loss can drop acknowledged writes not yet shipped (RPO = cross-region lag), and a read in another region may miss them.
- `EACH_QUORUM` (writes): quorum in every region before the ack. Region-loss RPO ≈ 0, but every write pays the slowest region's RTT and fails while any region is unreachable.

`R + W > N` alone does not magically give linearizability if:

- Concurrent writes conflict.
- Sloppy quorum writes to substitute nodes.
- Clock-based last-write-wins is unsafe.
- Failed writes may still have reached some replicas.

Define version/conflict semantics.

## 7. Versions and conflict resolution

Options:

### Last-write-wins

- Simple and compact.
- Wall clocks can skew and silently lose writes.
- Acceptable only where business semantics tolerate it and timestamps use a controlled hybrid logical clock/defined tie-breaker.
- The keyspace must declare LWW explicitly; only then does a context-less `put` overwrite instead of adding a sibling.

### Vector clocks/version vectors

- Detect concurrent versions.
- `get` returns all concurrent versions as siblings plus one context; the client merges and `put`s with that context, superseding exactly the siblings it saw. A `put` without context is concurrent and adds a sibling.
- Metadata grows; pruning is needed.

### CRDT

- Automatic merge for compatible data types such as counters/sets.
- More complex and not suitable for arbitrary overwrite semantics.

### Compare-and-set

- Client supplies `if_version` (opaque).
- One version wins at the key's serialization boundary.
- For strict CAS/linearizability, use a leader/consensus shard rather than AP multi-leader writes.

For a general eventual store, return siblings with their context, or apply a merge policy the keyspace declares (LWW or a CRDT type). Never silently imply all values can be safely merged.

## 8. Write flow

```mermaid
sequenceDiagram
    participant C as Client
    participant K as Coordinator
    participant A as Replica A
    participant B as Replica B
    participant D as Replica C

    C->>K: PUT key/value/context
    K->>A: WAL + memtable
    K->>B: Replicate
    K->>D: Replicate
    A-->>K: Ack
    B-->>K: Ack
    K-->>C: Success after W acknowledgments
    D-->>K: Late ack or repair later
```

### HLD walkthrough around this sequence

This sequence is the write-path diagram, not the entire deployment. Its components
connect to routing, read and repair sections as follows:

| Component / arrow | Responsibility and authority |
| --- | --- |
| Client → coordinator | Authenticate, validate size/deadline and supply causal context/request identity; smart clients may route directly |
| Coordinator → ring/range metadata | Hash key, locate topology-aware N owners and routing epoch; metadata authority decides placement, not value conflict resolution |
| Coordinator → replica A/B/C | Send the same identified version to owners; each replica validates and logs it, not just A despite the abbreviated arrow labels |
| Replica WAL → memtable → SSTables | WAL protects committed writes, memory serves recent data, flush/compaction materializes sorted tables asynchronously |
| Replicas → coordinator → client | Reply after each required WAL durability boundary; coordinator returns after W ACKs, not necessarily all N |
| Coordinator → R replicas on read | Compare returned versions and assemble siblings/context; AP value authority is the versioned replica set, not whichever node replies first |
| Repair/hints → replica owners | Replay missing versions and compare cold ranges asynchronously under bandwidth limits |
| Control plane → routing/owners | Publish fenced epochs during reconfiguration; gossip is suspicion/liveness dissemination, not proof of safe ownership transfer |

**Happy path:** locate A/B/C, derive a causal version, fsync on enough owners and
acknowledge W. A subsequent read compares R replies, returning one dominating
version or all concurrent siblings. Client merge with context supersedes exactly
the versions it saw. Background repair/compaction makes physical copies converge.

**Failure/recovery:** coordinator death after partial writes leaves an unknown
client outcome; retry the same request identity/context rather than fabricate a
new concurrent edit. The implementation must preserve request-to-version
deduplication across coordinator failover for this promise. A temporarily missing
owner catches up through hints/anti-entropy. A node beyond tombstone safety is
fenced and rebuilt, not trusted to resurrect old data.

For the **CP variant**, authority is instead the shard's quorum-committed leader
log: writes/CAS serialize through consensus; ReadIndex/valid lease reads prove
leadership. Minority partitions reject operations rather than create siblings.
This is a distinct contract, not a faster AP “QUORUM” setting. Section 18 details
its read and membership rules.

1. Client/coordinator hashes key and locates replicas.
2. Validate size/auth/quota.
3. Derive the new version from the client's context (the coordinator increments its own version-vector entry) and attach the request ID; no context means a concurrent sibling unless the keyspace is LWW.
4. Append to write-ahead log.
5. Update in-memory memtable.
6. Replicate to `N` owners.
7. Acknowledge after required `W`.
8. Flush immutable SSTables and compact in background.

Ack durability: each replica acks only after its WAL `fsync`; group commit (one fsync per ~1–2 ms batch) amortizes the fsync, so durability costs latency, not throughput, and leaves no loss window. If replicas ack before the flush (e.g., Cassandra's default `commitlog_sync: periodic` with a 10 s `commitlog_sync_period`, per Apache Cassandra `conf/cassandra.yaml`, retrieved December 3, 2026), a correlated crash of the acking replicas loses up to that window, so the flush window defines RPO.

If a replica is down:

- Strict quorum waits/fails according to `W`.
- Sloppy quorum may store a hinted replica on another node for higher availability.
- Hinted handoff later sends it to the proper owner.

Sloppy quorum improves availability but weakens immediate consistency and consumes temporary storage. State that trade-off.

## 9. Read flow

1. Locate replicas.
2. Read from `R` replicas, optionally hedging after a delay.
3. Compare versions.
4. Return `{values[], context}`: one value if a version dominates, otherwise siblings, with a context covering all of them.
5. Perform read repair for stale replicas asynchronously or synchronously when cheap.

Avoid immediate hedging to every replica because it triples normal load. Hedge only after a percentile threshold and enforce a retry budget.

## 10. Storage engine

LSM tree is a reasonable choice for write-heavy workloads:

- WAL for durability.
- Memtable.
- Immutable sorted tables.
- Bloom filters for absent-key checks.
- Block cache.
- Compaction to merge versions/tombstones.

Trade-offs:

- Excellent sequential writes.
- Read amplification across levels.
- Compaction CPU/IO and tail latency.
- Tombstone retention must exceed repair/replication windows or deleted data can resurrect.

For read-heavy, update-in-place/B-tree storage may be a valid alternative. Explain based on workload.

## 11. Deletion and TTL

`delete(key, context?)` writes a versioned tombstone, not immediate physical removal. With context, the tombstone supersedes exactly the versions the client saw, so a concurrent `put` it did not see survives as a sibling; without context, it is concurrent with every existing version and removes them only in an LWW keyspace.

- Replicate tombstones.
- Retain through the maximum repair/anti-entropy window.
- Compaction removes data only when it is safe that all replicas saw the tombstone.
- TTL stores a versioned absolute expiry timestamp and creates/acts like a tombstone under a declared clock-skew/read policy.

Prevent “zombie” resurrection when an offline stale replica returns. Any node offline beyond the tombstone/repair safety window is fenced from serving and fully rebuilt from healthy replicas before rejoining; ordinary read repair is no longer sufficient.

## 12. Repair

### Read repair

Repairs keys encountered by reads. Hot keys converge; cold keys may not.

### Anti-entropy

- Compare Merkle trees/checksums for replica ranges.
- Transfer differing ranges/keys.
- Rate-limit repair so it does not destroy foreground latency.

### Hinted handoff

Fast recovery for short outage, not a replacement for anti-entropy.

Metrics:

- Repair backlog/age.
- Replica divergence.
- Hints count/age.
- Tombstone age.

## 13. Membership and failure detection

- Heartbeats/gossip estimate node health.
- Suspicion is not proof; avoid immediate data movement on transient loss.
- Control plane changes ownership through versioned epochs.
- Requests carry/observe routing epoch and handle stale metadata.
- Rebalancing streams ranges with checksums, then changes ownership with a fenced cutover.

## 14. Hot keys

Hashing distributes different keys but cannot split one hot key.

Reads:

- Client/edge/cache.
- Replica fan-out and adaptive replication.
- Request coalescing.

Writes:

- Key-specific leader/single writer.
- Application-level sharded counter if commutative.
- Batch/coalesce updates.
- Rate limit.

Generic random salting breaks point reads unless the application knows how to fan out/merge. Use it only for mergeable workloads.

## 15. Backpressure and overload

- Per-tenant and per-node quotas.
- Bounded coordinator queues.
- Reject before accepting work that cannot meet deadline.
- Separate foreground reads/writes from repair/compaction bandwidth.
- Admission based on disk latency, queue depth, and replica health.
- Preserve headroom for recovery; running at 95% capacity makes a node loss cascade.

## 16. Failure scenarios

| Failure | Behavior |
| --- | --- |
| One replica/node down | Quorum continues if enough replicas; hints/repair restore it. |
| AZ down | Replica placement across AZs preserves quorum if configured. |
| Network partition | AP mode accepts writes on available/sloppy quorum and may create conflicts; CP mode rejects minority writes. |
| Coordinator dies after some replicas write | Client may see timeout; retry with same request ID and context; read resolves partial write. |
| Disk corruption | Checksums detect; repair from healthy replica. |
| Compaction overload | Throttle background work/writes, add capacity, preserve latency SLO. |
| Rebalance during traffic | Stream with rate limits and dual/epoch-aware routing; fenced ownership cutover. |
| Entire region loss | Promote DR region under declared RPO/RTO; asynchronous replication may lose latest writes. |

RPO/RTO by keyspace class (assumes acks after WAL `fsync`; if replicas ack before the flush, add the flush window to RPO):

| Class | RPO | RTO |
| --- | --- | --- |
| CP keyspace for invariants (inventory, balances, uniqueness) | ≈ 0 for node/AZ loss (majority commit across AZs); ≈ 0 for region loss only with cross-region consensus | Seconds (leader election plus client retry); minutes if a DR region must be promoted |
| AP keyspace, `LOCAL_QUORUM` + async cross-region | 0 for node/AZ loss; cross-region lag for region loss | Seconds in-region; minutes to promote and fence a DR region |
| AP keyspace, `EACH_QUORUM` writes | ≈ 0 for region loss | Seconds, but writes fail while any region is unreachable |
| Cache-like keyspace | None: rebuildable from the source of truth | Cache warm-up |

## 17. CAP and consistency answer

CAP applies when a network partition occurs:

- To remain available, both sides may accept operations; consistency weakens.
- To preserve one linearizable history, the minority/unreachable side must reject operations.

Outside a partition, latency, consistency, durability, and cost still trade off; CAP is not the full design framework.

Useful concise answer:

> For a catalog/cache-like workload I choose AP with versioned eventual convergence. For inventory, balances, or uniqueness, I choose a CP/consensus boundary for the specific key or shard. One company can and should use different consistency models by invariant.

## 18. CP variant

If linearizable `get`/`put`/CAS (`if_version`) is required:

- Partition key space into many shards.
- Each shard is a Raft/Paxos replication group with one leader.
- Writes go through quorum log commit.
- Linearizable reads (Ongaro's 2014 Raft dissertation, ch. 6):
  - **ReadIndex:** the leader records its commit index as `readIndex`, confirms it is still leader for the current term with a heartbeat round to a quorum, waits until `lastApplied ≥ readIndex`, then serves locally (a new leader first commits a no-op entry of its term). One round trip, no log write.
  - **Lease reads:** skip that round trip by trusting a leader lease renewed by quorum heartbeats; safe only with bounded clock drift, because a paused or drifting leader can serve stale data.
  - **Leaderless quorum reads:** `R + W > N` is not linearizable because of sloppy quorums, LWW clock skew, and partial writes. Strict quorums plus ABD-style write-back (the reader writes the newest value back to a write quorum before returning; writers first read the highest version from a quorum) make a read/write register linearizable, but still give no CAS; CAS requires consensus.
- Reconfiguration changes one group at a time. Within a group, change membership by joint consensus (`C_old,new` needs majorities of both configurations) or one server at a time, never by switching every node at once: two disjoint majorities could elect two leaders (Ongaro's 2014 Raft dissertation, ch. 4).
- Minority partition becomes unavailable for writes.
- Cross-shard transactions require a coordinator/2PC and are expensive; avoid or constrain them.

This resembles systems such as etcd/Spanner-like shard groups conceptually, depending on transaction/time requirements.

## 19. Security and multi-tenancy

- Authenticate service/tenant.
- Authorize key prefix/namespace.
- Per-tenant quota and encryption keys where needed.
- TLS and encryption at rest.
- Prevent one tenant's hot keys/repair from starving others.
- Audit administrative range movement and data access.
- Avoid exposing raw internal node topology to untrusted clients.

## 20. Tests

- Property test context/sibling semantics: a concurrent or context-less `put` adds a sibling; a merged `put` with the returned context resolves exactly those siblings.
- Duplicate/reordered writes.
- Node/AZ loss during quorum write.
- Coordinator timeout after partial replication.
- Long-offline replica plus deletion/tombstone.
- Rebalance under traffic and stale routing epochs.
- Disk corruption/checksum repair.
- Hot-key and skewed distribution load.
- Compaction/repair resource contention.
- Jepsen-style linearizability testing for the CP variant.

---

# Part B — Compare supplied architectures

Interviewers may provide two imperfect designs and ask which is better. Do not choose based on box count or favorite technology.

## Beginner story, actors and exclusions

Priya is shown two designs. She first traces one real request and asks what must
never go wrong. A faster response is not an improvement if it loses a booking or
duplicates a charge.

**What was asked:** the respective
[Reddit report](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda)
mentions comparison, bottlenecks, trade-offs/use cases and a new undisclosed HLD.
**Actors:** actual user, service owners, dependencies and operators supplied by
the interviewer. **Scope:** evaluate contracts, flows, correctness, capacity and
migration. **Excluded:** inventing the source's product or diagrams.

| Review term | Practical question |
| --- | --- |
| Invariant / SLO | What must never fail / what measured target must the design meet? |
| Critical path / fan-out | What must the user wait for / how many downstream operations follow? |
| Failure coupling / bulkhead | Which outage spreads / where is dependency resource use isolated? |
| Source of truth / derived view | Which committed record decides reality / which copy can be rebuilt? |
| Dual write / outbox | Two independent saves can disagree / locally commit state and publishable work together |
| Migration gate / rollback | What evidence allows cutover / how do we stop safely? |

### A self-contained teaching comparison, not the undisclosed artifacts

```text
Sketch A: Client -> API -> Primary DB
Sketch B: Client -> API -> Derived Read Store
          Writer -> Primary DB + Outbox (one local transaction)
          Outbox -> committed log -> projector -> Derived Read Store
```

Suppose, **only for practice**, external clients retrieve records while an
internal writer changes them. In A, API synchronously validates/authenticates and
reads the primary, which is authoritative. The fewer-hop design is simple and
fresh, but arbitrary expensive reads compete with writes and primary outages
block both.

In B, writer owns authoritative state and saves pending events atomically.
Committed log transports retained changes; projector builds a tenant-safe view
and checkpoints progress with applied data. Client API reads that copy
synchronously; propagation is asynchronous. The log/projector/read store do not
become independent business writers.

**Happy path:** A returns current authorized records; B returns the same
contract with its disclosed freshness delay. **Failure/recovery:** an A query
spike needs range/query/concurrency bounds. B projector failure leaves reads
available but delayed; replay and reconciliation catch up. Crash after source
commit cannot lose an event if the outbox boundary is correct. B read-store loss
needs snapshot+replay, not promotion of the copy to authoritative ownership.
If immediate freshness is mandatory, B may be the wrong choice.

| Issue / example | Impact | Fix and trade-off |
| --- | --- | --- |
| Independent DB and queue writes in a proposed B | Committed change never reaches copy | Outbox/CDC and replay; extra pipeline complexity |
| Cache/projection treated as authoritative scarce stock | Stale read permits conflicting sales | Atomic owned-inventory transaction; stronger write boundary adds latency |
| One retry policy for searches and charges | Extra downstream spend or duplicate effect | Classify safe reads versus unknown mutations; status/idempotency work |
| Global lock/counter or unbounded fan-out | Hot bottleneck survives more API pods | Partition by access/ownership, bound admission/deadlines; added routing or partial-result UX |
| Failover enables old and new write homes | Split-brain conflicting writes | Consensus/fenced ownership; selling may pause during failover |

Apply the framework below to the **actual** supplied flows; label every missing
control as “if absent” until verified. Recommendations need a tested workload,
source of truth, failure/recovery story and safe migration—not a technology vote.

## 1. Comparison framework

### Step 1: Restate the invariant and SLO

Examples:

- No double booking.
- Supplier data no older than one hour.
- p99 search under two seconds with partial results.
- No duplicate charge.

Without this, “better” is undefined.

### Step 2: Trace the critical flows

For each design, trace:

1. Normal request.
2. Dependency timeout.
3. Retry/duplicate.
4. Process failure after each durable step.
5. Hot partition/overload.
6. Regional/storage failure.
7. Recovery/reconciliation.

### Step 3: Score explicit dimensions

| Dimension | Questions |
| --- | --- |
| Correctness | Where is source of truth? What is atomic? Can duplicates corrupt state? |
| Latency | Synchronous hops, fan-out, tail amplification, serialization points |
| Availability | Which dependency failures block the path? Is degradation safe? |
| Scalability | Partition key, hot keys, stateful bottlenecks, recovery bandwidth |
| Isolation | Tenant/supplier/failure bulkheads and noisy neighbors |
| Operability | SLOs, lag, replay, DLQ, reconciliation, debuggability |
| Security | Trust boundaries, identity, PII/payment scope |
| Evolvability | Contract boundary, schema coupling, connector/plugin model |
| Cost | Paid calls, duplicate storage, cross-region traffic, operational burden |
| Migration | Can current clients/data move safely with rollback? |

### Step 4: Make a recommendation

Use:

> Design A is the safer near-term option because it preserves the correctness boundary and can meet the current scale with fewer moving parts. Design B has better independent scaling but introduces eventual consistency and a dual-write risk. I would adopt B's read projection through CDC rather than application dual writes, shadow it, reconcile, and cut over gradually.

Avoid:

> Microservices are more scalable, so B is better.

## 2. Common supplied-design flaws

- Primary transactional database exposed to arbitrary external queries.
- Application dual writes to database and queue/cache.
- Cache treated as authoritative inventory.
- Queue introduced but no idempotency, ordering, DLQ, or backpressure.
- Shared retry policy across reads and mutating calls.
- Global database/lock/counter creating a hot spot.
- Offset pagination over changing data.
- One shared supplier client pool/no bulkhead.
- Active-active writes without conflict/consensus semantics.
- Read replica assumed current.
- “Exactly once” asserted without business deduplication.
- Region failover that can create two writers.

## 3. Bottleneck analysis

For each component estimate:

```text
incoming QPS
× fan-out
× miss/retry factor
× payload
```

Then ask:

- Is work CPU, network, IO, lock, or external-quota bound?
- Is it horizontally partitionable?
- Does one key/tenant dominate?
- Does a retry multiply downstream load?
- How long to rebuild after a node/region loss?

Tail latency:

If a request waits for the slowest of 100 suppliers, p99 of the aggregate is much worse than one supplier's p99. The fix is deadlines/partial results, not merely more API pods.

## 4. Migration plan

A Staff recommendation includes:

1. Add instrumentation and correctness checks.
2. Put a stable API/event contract in front of the old path.
3. Build new path from authoritative log/CDC, avoiding dual write.
4. Backfill and reconcile.
5. Shadow/read-compare.
6. Canary by tenant/market.
7. Define rollback and data-repair procedure.
8. Retire old coupling only after adoption.

## 5. Architecture-review closing

> My choice follows the invariant and current scale, not an abstract preference. I would first fix the correctness/failure boundary, then remove the measured bottleneck. The proposed migration keeps one source of truth, makes divergence observable, and gives us rollback. I would revisit partitioning or service separation when the stated saturation, recovery, or organizational thresholds are reached.

# Part C — Learning resources for both families

Original reports above are interview evidence. These recorded sources are
**implementation learning**, not source designs:

## Distributed KV

- [Dynamo paper](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf): causal context/siblings, placement, hinted handoff and anti-entropy for the AP contract.
- [Ongaro's Raft dissertation](https://web.stanford.edu/~ouster/cgi-bin/papers/OngaroPhD.pdf): consensus, safe membership and linearizable reads for the CP contract.
- [Cassandra storage configuration](https://github.com/apache/cassandra/blob/trunk/conf/cassandra.yaml): compare periodic commit-log ACK policy with fsync-before-ACK; quorum count and durability are separate choices.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): stale ownership cannot be made safe by lease timeout alone.

## Architecture comparison

- [Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html): evaluate the state/publication gap, as recorded in the comparison prior art.
- [Saga pattern](https://microservices.io/patterns/data/saga.html): distinguish local rollback from external compensation.
- [SRE overload handling](https://sre.google/sre-book/handling-overload/): compare bounded admission and failure containment rather than pod counts.
- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): HTTP safe/idempotent semantics; method names alone do not prove duplicate-safe business effects.

