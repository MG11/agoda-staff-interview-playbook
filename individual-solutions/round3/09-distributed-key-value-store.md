# Distributed Key-Value Store

> **Source:** [LeetCode — Agoda Software Engineer, Bangkok, December 2021](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) — browser-verified Round 3 report covering CAP, eventual consistency, and key-range routing.

## 1. Clarifying questions

- `GET/PUT/DELETE` only, or TTL, scan, CAS, and watch?
- Value size and total data?
- Read/write throughput and latency?
- Region count and partition tolerance?
- Eventual, session, or linearizable consistency?

Assume an AP Dynamo-style default with tunable `ONE|QUORUM`; strict CAS is offered only by a separate consensus-backed mode.

## 2. Functional requirements

- Put/get/delete by key.
- Optional TTL and conditional version for the CP mode.
- Tunable read/write consistency.
- Automatic partitioning, replication, repair, and node replacement.
- Per-key diagnostics/admin operations.

## 3. Nonfunctional requirements

- Horizontal scale to petabytes.
- p99 single-key latency in low tens of milliseconds in-region.
- Survive node/AZ failure without data loss at selected durability.
- Online rebalancing.
- Bounded operational blast radius.

## 4. Capacity

Assume 10 billion keys, average key+value+metadata 1 KB, replication factor 3:

```text
logical ≈ 10 TB
replicated ≈ 30 TB before compaction/index overhead
1M operations/sec at 80% reads
with quorum N=3, R/W=2 => roughly 2 replica operations/client op
```

Provision for compaction, repair, rebalancing, and skew—not just live bytes.

## 5. Data model

```text
key -> {value, version/dot or HLC, tombstone, expires_at, checksum}
```

Use opaque bytes and bounded key/value sizes. AP conflict options: last-write-wins only with stated clock semantics, or sibling versions resolved by application/CRDT.

## 6. API

```http
PUT    /v1/kv/{key}?consistency=QUORUM
GET    /v1/kv/{key}?consistency=ONE
DELETE /v1/kv/{key}
```

```text
put(key, value, ttl?, consistency)
get(key, consistency) -> value/version/siblings
compare_and_set(key, expected_version, value)  # CP keyspace only
```

`R + W > N` improves overlap but does not by itself guarantee linearizability.

## 7. Storage/indexes

- Commit log/WAL before acknowledgment.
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
    C->>O: PUT k,v W=2
    par
      O->>A: write
      O->>B: write
      O->>D: write
    end
    A-->>O: WAL durable
    B-->>O: WAL durable
    O-->>C: success
```

Read coordinator requests enough replicas, merges versions/tombstones, returns according to contract, and asynchronously repairs stale replicas.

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
- Coordinator failure: client retries with operation identity/version semantics.
- Disk corruption: checksum, quarantine, repair from replicas.
- Tombstone resurrection: never purge before all replicas are repaired within safety window; fence/rebuild nodes offline beyond it.
- Split-brain metadata: consensus-controlled epoch/configuration.

## 14. Consistency/availability

- `ONE` favors latency/availability and can return stale data.
- Quorums increase overlap/durability but sloppy quorums, concurrent writes, clocks, and failover still require precise semantics.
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

## Spoken close

> I would offer a Dynamo-style AP keyspace with tunable reads and writes, WAL/LSM storage, topology-aware replication, versioned conflict handling, hinted handoff, and anti-entropy repair. I would not claim strict CAS from quorum arithmetic; workloads needing linearizability use a consensus-backed keyspace. Tombstone and repair safety are first-class correctness concerns.

