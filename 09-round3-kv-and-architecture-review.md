# Round 3 — Distributed Key-Value Store and Architecture Comparison

---

# Part A — Distributed key-value store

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

- `GET`, `PUT`, `DELETE`, optional TTL and conditional version.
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

```text
GET(key, consistency=ONE|QUORUM) -> value, version, metadata

PUT(key, value, ttl?, consistency=ONE|QUORUM)
    -> new_version

DELETE(key, consistency=...)
    -> tombstone_version

CAS(key, expected_version, value, ttl?)
    -> new_version | conflict
    # available only in a linearizable/consensus-backed keyspace
```

Constraints:

- Key and value size limits.
- Request deadline and idempotency/request ID.
- Compare-and-set is routed to a leader/consensus shard; it is not offered with AP `ONE|QUORUM` semantics.
- Returned version token is opaque.
- Batch endpoint is bounded and does not imply atomicity across keys.

## 3. Capacity

At 1 million ops/sec and 1 KB average payload:

```text
logical data transfer ≈ 1 GB/sec before replication/protocol
writes = 200,000/sec
with replication factor 3 ≈ 600,000 replica writes/sec
```

At 10 PB logical and RF=3:

```text
~30 PB raw replica data before compaction/metadata/headroom
```

Plan for:

- 50–70% disk utilization to preserve compaction/recovery headroom.
- Network for replication and repair.
- Rebuild bandwidth as a first-class capacity constraint.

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

### Vector clocks/version vectors

- Detect concurrent versions.
- Read may return siblings for client/application merge.
- Metadata grows; pruning is needed.

### CRDT

- Automatic merge for compatible data types such as counters/sets.
- More complex and not suitable for arbitrary overwrite semantics.

### Compare-and-set

- Client supplies expected opaque version.
- One version wins at the key's serialization boundary.
- For strict CAS/linearizability, use a leader/consensus shard rather than AP multi-leader writes.

For a general eventual store, return siblings or apply a declared deterministic merge policy. Never silently imply all values can be safely merged.

## 8. Write flow

```mermaid
sequenceDiagram
    participant C as Client
    participant K as Coordinator
    participant A as Replica A
    participant B as Replica B
    participant D as Replica C

    C->>K: PUT key/value/version
    K->>A: WAL + memtable
    K->>B: Replicate
    K->>D: Replicate
    A-->>K: Ack
    B-->>K: Ack
    K-->>C: Success after W acknowledgments
    D-->>K: Late ack or repair later
```

1. Client/coordinator hashes key and locates replicas.
2. Validate size/auth/quota.
3. Assign version/request identity.
4. Append to write-ahead log.
5. Update in-memory memtable.
6. Replicate to `N` owners.
7. Acknowledge after required `W`.
8. Flush immutable SSTables and compact in background.

If a replica is down:

- Strict quorum waits/fails according to `W`.
- Sloppy quorum may store a hinted replica on another node for higher availability.
- Hinted handoff later sends it to the proper owner.

Sloppy quorum improves availability but weakens immediate consistency and consumes temporary storage. State that trade-off.

## 9. Read flow

1. Locate replicas.
2. Read from `R` replicas, optionally hedging after a delay.
3. Compare versions.
4. Return resolved value/siblings.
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

Delete writes a versioned tombstone, not immediate physical removal.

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
| Coordinator dies after some replicas write | Client may see timeout; retry with same request ID/version policy; read resolves partial write. |
| Disk corruption | Checksums detect; repair from healthy replica. |
| Compaction overload | Throttle background work/writes, add capacity, preserve latency SLO. |
| Rebalance during traffic | Stream with rate limits and dual/epoch-aware routing; fenced ownership cutover. |
| Entire region loss | Promote DR region under declared RPO/RTO; asynchronous replication may lose latest writes. |

## 17. CAP and consistency answer

CAP applies when a network partition occurs:

- To remain available, both sides may accept operations; consistency weakens.
- To preserve one linearizable history, the minority/unreachable side must reject operations.

Outside a partition, latency, consistency, durability, and cost still trade off; CAP is not the full design framework.

Useful concise answer:

> For a catalog/cache-like workload I choose AP with versioned eventual convergence. For inventory, balances, or uniqueness, I choose a CP/consensus boundary for the specific key or shard. One company can and should use different consistency models by invariant.

## 18. CP variant

If linearizable `GET/PUT/CAS` is required:

- Partition key space into many shards.
- Each shard is a Raft/Paxos replication group with one leader.
- Writes go through quorum log commit.
- Linearizable reads use leader/read-index or quorum.
- Reconfiguration changes one group at a time.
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

- Property test version/conflict merge.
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

