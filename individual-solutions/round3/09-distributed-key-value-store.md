# Distributed Key-Value Store

> **Source:** [LeetCode — Agoda Software Engineer, Bangkok, December 2021](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) — browser-verified Round 3 report covering CAP, eventual consistency, and key-range routing.

## What was asked

Design a distributed key-value store and discuss CAP, eventual consistency, and key-range routing. Explain how keys reach the right nodes and what reads/writes mean during failures.

**Source boundary:** [Audit of this specific 2021 report](../../14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow); [original-source index](../../sources.md#round-3). This was a Software Engineer Round 3 report, not a current Staff-specific prompt. The Dynamo-style design, consensus option, and numeric scale below are practice choices.

## 1. Clarifying questions

- `GET/PUT/DELETE` only, or TTL, scan, CAS, and watch?
- Value size and total data?
- Read/write throughput and latency?
- Region count and partition tolerance?
- Eventual, session, or linearizable consistency?

Assume an AP Dynamo-style default with tunable `ONE|QUORUM|LOCAL_QUORUM|EACH_QUORUM`; strict CAS (`if_version`) is offered only by a separate consensus-backed mode.

## 2. Functional requirements

- Put/get/delete by key, with causal context on writes.
- Optional TTL; conditional version (`if_version`) only in the CP mode.
- Tunable read/write consistency.
- Automatic partitioning, replication, repair, and node replacement.
- Per-key diagnostics/admin operations.

## 3. Nonfunctional requirements

- Horizontal scale to 10 PB logical (~30 PB replicated).
- p99 single-key latency in low tens of milliseconds in-region.
- Survive node/AZ failure without data loss at selected durability.
- Online rebalancing.
- Bounded operational blast radius.

## 4. Capacity

Assume 10 PB logical (≈ 10 trillion keys at 1 KB average key+value+metadata, or fewer larger values), replication factor 3, 1M operations/sec at 80% reads:

```text
replicated (RF=3) ≈ 30 PB before compaction/index overhead
provisioned raw at 50–70% target utilization = 30/0.7 ≈ 43 PB to 30/0.5 = 60 PB
example: 16 TB usable per node (illustrative assumption) ≈ 2,700–3,750 storage nodes

0.8M reads × R=2 + 0.2M writes × N=3 (sent to all replicas, acknowledged at W=2) = 1.6M + 0.6M = 2.2M replica operations/s
(excludes read repair, hinted handoff, and anti-entropy)
per node ≈ 2.2M / 2,700–3,750 ≈ 600–800 replica ops/s -> storage-bound, not throughput-bound

cost ≈ 2,700–3,750 nodes × $1,500/node-month (illustrative assumption) ≈ $4.1M–$5.6M/month
```

Provision for compaction, repair, rebalancing, and skew—not just live bytes. Figures are for one region (N=3 across AZs); a full DR region doubles storage and cost. Because cost tracks stored bytes, the levers are compression, TTLs, and tiering cold keys, not cutting RF or recovery headroom.

## 5. Data model

```text
key -> siblings[] of {value | tombstone, version vector (dots), expires_at, checksum}
       # one entry when a version dominates; an HLC timestamp instead if the keyspace is LWW
```

Use opaque bytes and bounded key/value sizes. AP conflict options: by default keep concurrent versions as siblings, which the client merges and writes back with the returned context; last-write-wins only when the keyspace explicitly declares it, with stated clock semantics; or a CRDT type with automatic merge.

## 6. API

```http
GET    /v1/kv/{key}?consistency=QUORUM   -> {"values": [...], "context": "<opaque>"}
PUT    /v1/kv/{key}?consistency=QUORUM   body {"value", "context"?, "ttl_s"?}
DELETE /v1/kv/{key}?consistency=QUORUM   header KV-Context?   -> tombstone
```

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

Read-modify-write is `get` → merge siblings → `put` with the returned context. `R + W > N` improves overlap but does not by itself guarantee linearizability.

## 7. Storage/indexes

- Replicas ack only after WAL `fsync`; group commit (one fsync per ~1–2 ms batch) amortizes it with no loss window. Acking before the flush (e.g., Cassandra's default `commitlog_sync: periodic` with a 10 s `commitlog_sync_period`, per Apache Cassandra `conf/cassandra.yaml`, retrieved December 3, 2026) makes that window the RPO for a correlated crash of the acking replicas.
- Memtable plus immutable SSTables/LSM.
- Bloom filters, sparse indexes, block cache.
- Leveled or size-tiered compaction by workload.
- Tombstones retained through repair safety window.
- Metadata/ring configuration maintained by consensus.

## 8. Architecture

```mermaid
flowchart LR
    Client --> Coord[Coordinator / Smart Client]
    Coord --> Ring[Partition Map]
    Coord --> R1[Replica A]
    Coord --> R2[Replica B]
    Coord --> R3[Replica C]
    R1 --> WAL1[(WAL + LSM)]
    R2 --> WAL2[(WAL + LSM)]
    R3 --> WAL3[(WAL + LSM)]
    Repair[Anti-Entropy / Repair] --> R1
    Repair --> R2
    Repair --> R3
    Meta[Consensus Metadata] --> Ring
```

## 9. Components

- Consistent hashing/range partition map with virtual nodes or tablets.
- Coordinator sends parallel replica requests and waits for selected level.
- Storage engine provides durable local writes.
- Hinted handoff accelerates temporary recovery.
- Merkle/range repair ensures eventual convergence.
- Membership/failure detector informs routing but does not decide data truth alone.

## 10. Critical flows

```mermaid
sequenceDiagram
    participant C as Client
    participant O as Coordinator
    participant A as Replica A
    participant B as Replica B
    participant D as Replica C
    C->>O: PUT k,v,context W=2
    par
      O->>A: write
      O->>B: write
      O->>D: write
    end
    A-->>O: WAL durable
    B-->>O: WAL durable
    O-->>C: success
```

Read coordinator requests `R` replicas, drops versions dominated by another (including tombstones), returns `{values[], context}` (siblings if versions are concurrent), and asynchronously repairs stale replicas.

## 11. Scaling/partitioning

- Start with many tablets/virtual partitions.
- Rebalance ranges gradually with streaming and bandwidth limits.
- Detect hot keys separately from large ranges.
- Hot-key options: cache/read replicas, request coalescing, key redesign; write splitting only if semantics allow.
- Rack/AZ-aware replica placement.

## 12. Cache/queues

- Block/row cache local to nodes; negative caching must respect tombstones.
- Hints are bounded durable queues, not a substitute for repair.
- Change-data stream optional, ordered only within documented partition.
- Backpressure compaction/repair/rebalance so foreground SLO survives.

## 13. Failures

- Node/AZ loss: route to remaining replicas if consistency permits.
- Network partition: AP mode accepts writes and may create conflicts.
- Coordinator failure: client retries with the same request ID and context.
- Disk corruption: checksum, quarantine, repair from replicas.
- Tombstone resurrection: never purge before all replicas are repaired within safety window; fence/rebuild nodes offline beyond it.
- Split-brain metadata: consensus-controlled epoch/configuration; change membership by joint consensus (`C_old,new` needs majorities of both configurations) or one server at a time, never all at once (Ongaro's 2014 Raft dissertation, ch. 4).

## 14. Consistency/availability

- `ONE` favors latency/availability and can return stale data.
- Quorums increase overlap/durability but sloppy quorums, concurrent writes, clocks, and failover still require precise semantics.
- Multi-region: `LOCAL_QUORUM` keeps latency in-region, but region-loss RPO = cross-region lag and other regions may read stale; `EACH_QUORUM` writes give region-loss RPO ≈ 0 but pay the slowest region's RTT and fail while any region is unreachable.
- RPO/RTO by keyspace class: CP invariant keyspace RPO ≈ 0 (for region loss only with cross-region consensus), RTO seconds (leader election); AP `LOCAL_QUORUM` keyspace RPO = cross-region lag on region loss, RTO minutes to promote and fence the DR region; cache-like keyspace no RPO, RTO = warm-up.
- Read-your-writes can use sticky/session tokens.
- Linearizable CAS requires leader/consensus per key range; do not expose it on an AP path.
- During partitions, AP keyspace accepts conflicts; CP keyspace rejects minority writes.

## 15. Trade-offs

LSM trees favor write throughput but add read/compaction amplification. Rendezvous/consistent hashing makes membership changes manageable but range tablets can better support scans. LWW is simple but can lose valid concurrent updates; sibling/CRDT semantics are safer for mergeable domains but burden clients/storage.

## Testing/metrics

Jepsen-style partitions, duplicate/reordered messages, crash after WAL, clock skew, concurrent writes/deletes, repair/tombstone GC, node replacement, rebalancing, and disk corruption. Measure p50/p99 by consistency level, stale/conflict rate, replica divergence, repair age, hint backlog, compaction debt, tombstone density, hot partitions, disk/IO, and rebalance progress.

## Follow-ups

**CAP choice?** Per keyspace/operation; AP eventual by default, CP consensus for strict CAS.  
**Prevent lost deletes?** Tombstones plus repair-before-GC and fenced rebuild of stale nodes.  
**Quorum means strong consistency?** Not automatically; define version, membership, failover, and read/write protocol.

**Linearizable reads in the CP keyspace?** ReadIndex: the leader records its commit index, confirms its term with a heartbeat quorum, and serves once `lastApplied ≥ readIndex`; lease reads skip that round trip but need bounded clock drift (Ongaro's 2014 Raft dissertation, ch. 6). Leaderless `R + W > N` is not linearizable (sloppy quorums, LWW clock skew, partial writes); it needs strict quorums plus ABD-style write-back, and even then gives no CAS, which requires consensus.

**Interviewer checkpoint:** After the API, pause: "Can clients merge siblings and pass `context` back on writes, or do some keys need strict `if_version` CAS on the consensus-backed keyspace?"

## Spoken close

> I would offer a Dynamo-style AP keyspace with tunable reads and writes, WAL/LSM storage, topology-aware replication, causal contexts with siblings, hinted handoff, and anti-entropy repair. I would not claim strict CAS from quorum arithmetic; workloads needing linearizability use a consensus-backed keyspace. Tombstone and repair safety are first-class correctness concerns.

