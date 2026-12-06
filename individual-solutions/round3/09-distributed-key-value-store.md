# Distributed Key-Value Store

> **Source:** [LeetCode — Agoda Software Engineer, Bangkok, December 2021](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) — browser-verified Round 3 report covering CAP, eventual consistency, and key-range routing.

## What was asked

Design a distributed key-value store and discuss CAP, eventual consistency, and key-range routing. Explain how keys reach the right nodes and what reads/writes mean during failures.

**Source boundary:** [Audit of this specific 2021 report](../../14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow); [original-source index](../../sources.md#round-3). This was a Software Engineer Round 3 report, not a current Staff-specific prompt. The Dynamo-style design, consensus option, and numeric scale below are practice choices.

## Beginner guide: copies are useful only when their promises are clear

Imagine fictional TravelPrefs stores `traveler:mina:preferences` on replicas A, B,
and C. Mina changes her preferred language while another device changes her seat
preference during a network partition. The store must define whether both versions
survive, who merges them, and what a successful write acknowledgment guarantees.

**Actors:** application clients, coordinator/smart client, partition metadata,
replica storage nodes, and repair operators.
**Simple goal:** locate a key's replicas, durably read/write it under a documented
consistency level, and recover divergence without silently deleting valid versions.

**Scope:** single-key GET/PUT/DELETE, routing, durability, replication, repair, and
rebalancing. General SQL, cross-key transactions, and booking/payment correctness
are not automatic features of an AP store. Strict CAS is a separate CP mode.

**Original versus practice:** the 2021 Software Engineer Round 3 report names CAP,
eventual consistency, and key-range routing, but no initial diagram or PB/TPS scale.
TravelPrefs and the Dynamo-style/consensus alternatives are teaching choices.
This is not evidence of a current Staff-specific prompt or Agoda's storage system.

Read this guide and issue stories, then the HLD walkthrough and causal-context API.
Read WAL/tombstone rules before capacity and multi-region tradeoffs. The existing
15-step solution supplies the precise AP/CP distinctions and numeric assumptions.

### Small glossary

| Term | Meaning for TravelPrefs |
| --- | --- |
| HLD | High-Level Design: major responsibilities and information paths, not exact servers |
| Coordinator / partition map | Request router / mapping keys or ranges to replica owners |
| N / R / W | Replica count / read responses required / durable write acknowledgments required |
| AP / CP / CAP | Availability-first / consistency-first during partition / tradeoff under network partition |
| Causal context / sibling | Which versions a write supersedes / concurrent version not safely superseded |
| LWW / CRDT | Timestamp-selected winner / a data type whose concurrent updates can merge by defined rules |
| Version vector / HLC | Causal version metadata / hybrid logical clock combining physical and logical time |
| CAS / linearizable | Compare-and-set / operation appears to occur atomically in real-time order |
| WAL / fsync | Write-ahead log / flush records to durable storage before acknowledging |
| LSM / SSTable / compaction | Write-oriented storage structure / immutable sorted file / merging files |
| Tombstone / repair / hint | Delete marker / replica convergence / saved missed delivery |
| Epoch / consensus | Configuration generation / majority agreement on metadata or ordered operations |
| RPO / RTO / p99 | Tolerated data loss / recovery time / tail-latency percentile |

### Issues explained: “three copies” is not a consistency specification

These are risks of proposed protocols, not disclosed defects in an original system.

#### Claiming quorum arithmetic gives strict CAS

**Meaning:** overlap of replica sets is not one serial decision maker for concurrent writes.
**Example:** two devices read the same version and concurrently update different replicas.
**Impact:** both updates may be accepted; `R+W>N` alone does not promise that one
strict compare-and-set wins or that every read reflects real-time ordering.
**Fix:** AP returns causal contexts/siblings with explicit merge rules; strict CAS
uses a separate consensus-backed keyspace and linearizable read/write protocol.
**Tradeoff:** CP rejects minority writes during partition; AP preserves availability
only under its selected level/topology and may require application conflict handling.

#### Overwriting concurrent values with whichever clock is larger

**Meaning:** last-write-wins uses timestamp ordering, not knowledge of which change
actually superseded another.
**Example:** a skewed device timestamp erases Mina's valid seat-preference update.
**Impact:** the store converges but loses information; “eventually consistent” does
not imply the surviving value is the intended merge.
**Fix:** default to causal context and siblings; merge explicitly or use a suitable
CRDT. Offer LWW only for keyspaces that accept its loss/clock semantics.
**Tradeoff:** siblings cost bytes and client complexity. A CRDT fits mergeable types,
not arbitrary invariants such as selling the last seat once.

#### Acknowledging writes before durable flush

**Meaning:** a memory/page-cache acknowledgment can disappear in correlated crashes.
**Example:** A and B acknowledge Mina, then power loss occurs before either WAL syncs.
**Impact:** the advertised successful write is lost despite two acknowledgments.
**Fix:** define durability per acknowledgment; wait for required replicas' WAL fsync,
using bounded group commit to amortize cost.
**Tradeoff:** storage latency enters write latency. If an asynchronous durability
mode is allowed, disclose its loss window rather than calling it zero-RPO.

#### Purging a delete marker while an old replica is absent

**Meaning:** a physical deletion leaves no evidence to reject an older live value.
**Example:** C misses Mina's delete, stays offline past tombstone GC, then rejoins.
**Impact:** repair can resurrect deleted preferences as if they were current.
**Fix:** retain tombstones through repair safety, track repair age, and fence/rebuild
nodes absent beyond the safe window before admitting their old data.
**Tradeoff:** tombstones add read/storage/compaction cost; bounding offline time and
repair completion is part of correctness, not optional background housekeeping.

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

### Architecture walkthrough: routing metadata and value data are different

This is a **conceptual AP data path**, not a deployment inventory; the CP alternative
needs a per-range consensus protocol not drawn here. Solid arrows show queries,
replica requests, or repair actions; they are not all synchronous client steps.

- **Client → Coordinator/Smart Client:** send key, operation/context, and consistency.
  A smart client can perform routing itself; this need not be a central bottleneck.
- **Coordinator → Partition Map:** obtain current replica owners and epoch for the
  key/range. The map answers “where,” not “which preference value is correct.”
- **Consensus Metadata → Partition Map:** publish agreed membership/range ownership.
  Consensus here protects configuration; it does not make AP values linearizable.
- **Coordinator → Replica A/B/C:** send parallel data operations to selected owners.
  Wait for the requested acknowledgment/read level, not necessarily all responses.
- **Each Replica → WAL + LSM:** durably log writes before acknowledgment, maintain
  memtables and immutable files, and read versioned values/tombstones using indexes.
- **Anti-Entropy/Repair → A/B/C:** compare ranges/checksums/version knowledge and send
  missing versions/tombstones. This is background convergence, not a client prerequisite.

**Source of truth:** AP truth is the retained non-dominated version set across
replicas under the protocol; there is no single always-authoritative latest node.
The client merges concurrent siblings with context. In CP mode, the committed
consensus log defines ordered state; its metadata and data consensus are distinct.
Hints and caches accelerate recovery/reads but cannot replace retained versions.

#### Numbered happy write/read

1. Mina supplies key/value and the context returned from her prior read.
2. Coordinator resolves the key to topology-aware A/B/C using a current map epoch.
3. It sends the same request identity and version information to replicas in parallel.
4. Each required replica appends and fsyncs WAL before acknowledging.
5. With W=2, two durable acknowledgments permit success; C may catch up later.
6. A read collects its selected R responses and removes causally dominated versions.
7. Concurrent siblings return together with combined context; Mina's application
   merges them and writes a new value covering exactly that context.
8. Read repair/hints/anti-entropy converge lagging replicas without inventing an
   arbitrary winner for concurrent versions.

#### Update, delete, and rebalancing

1. A context-bearing update supersedes covered versions; missing context can create
   a sibling rather than silently overwriting an unseen change.
2. Delete writes a versioned tombstone using the same context/consistency semantics.
   Concurrent uncovered writes may survive according to the documented merge policy.
3. TTL expiry needs equivalent safe deletion semantics; negative caches must not
   resurrect live data or conceal concurrent versions.
4. Range movement streams data while preserving writes and versions, then switches
   ownership under an agreed epoch only after the new owner is sufficiently caught up.
5. Purge tombstones only under repair safety; rebuild dangerously stale returning nodes.

#### Failure recovery and tradeoffs

Coordinator crash leaves client ambiguity, so retry with the same request identity
and context; replicas must preserve that request's version identity rather than
creating a new sibling for each resend. Node loss proceeds only if the selected
consistency level can be met. Hints are bounded; overdue divergence requires repair.
Checksums detect corruption for quarantine/rebuild. Rebalance and compaction use
bandwidth limits so recovery does not destroy foreground p99. AP values may conflict
during partitions; CP minority requests fail. These are explicit per-keyspace
promises, not one universal “high availability and strong consistency” slogan.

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

## Learning resources

Evidence: [2021 original report](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer)
and [round-placement audit](../../14-browser-source-audit.md#19-distributed-key-value-store-and-movie-seat-flow).
These are **technical learning, not evidence of a deployed Agoda store**:

- [Dynamo paper](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf): causal context, siblings, partitioning, hinted handoff, and repair.
- [Ongaro's Raft dissertation](https://web.stanford.edu/~ouster/cgi-bin/papers/OngaroPhD.pdf): consensus membership and linearizable reads for the CP option.
- [Cassandra storage configuration](https://github.com/apache/cassandra/blob/trunk/conf/cassandra.yaml): how acknowledgment/commit-log sync policy changes durability.
- [Distributed locking and fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html): rejecting stale ownership rather than relying on a timeout alone.

## Spoken close

> I would offer a Dynamo-style AP keyspace with tunable reads and writes, WAL/LSM storage, topology-aware replication, causal contexts with siblings, hinted handoff, and anti-entropy repair. I would not claim strict CAS from quorum arithmetic; workloads needing linearizability use a consensus-backed keyspace. Tombstone and repair safety are first-class correctness concerns.

