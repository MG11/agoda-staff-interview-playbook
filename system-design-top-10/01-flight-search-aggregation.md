# 1. Flight search aggregation across 20–200 suppliers

> **Evidence: the strongest of the ten.** Two first-hand Round 3 reports.
>
> - **Exact constraints:** [LeetCode 8576144](https://leetcode.com/discuss/post/8576144/), IC5 Backend Lead, location not stated, Round 3, 60 minutes, interviewed 8 October 2026, published 17 October 2026. It gives the 20–200 suppliers, the mixed protocols and SLAs, duplicate fares, fast first results, suppliers that take minutes, one-hour validity, and follow-ups 1–4 below.
> - **Exact level and city:** [Reddit 1up1lxm](https://www.reddit.com/r/developersIndia/comments/1up1lxm/agoda_staff_engineer_bangkok_selected_8_years_of/), Staff, Bangkok, Round 3: "Build a flight aggregation system". Published 6 July 2026; interview date unknown; no supplier count.
> - **Weaker:** a Hello Interview variant with Staff entries whose round is unstated or is the platform round. See the [evidence ledger](evidence.md#1-flight-search-aggregation).
> - **Assumed here:** traffic, latency targets, and every product name.

**Prompt to practice:** Design a flight search that queries 20–200 suppliers with different protocols and response times, shows useful results quickly, removes duplicate flights by keeping the cheapest comparable fare, adds answers that arrive minutes later, and treats a result as valid for one hour.

**The answer in one line:** a search is a stored run that keeps improving, not one long HTTP request.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | In scope, out of scope |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Fan-out, storage, streams |
| 5 | 13–16 | 3 min | Core entities | Session, run, task, group |
| 6 | 16–20 | 4 min | APIs | Three calls and the booking handoff |
| 7 | 20–24 | 4 min | Databases | Two stores and their keys |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | Live deduplication; supplier isolation |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a lost stream |
| 11 | 42–46 | 4 min | Scaling | Hot routes, first bottleneck |
| 12 | 46–50 | 4 min | Caching, queues, repeats | Why a repeat is harmless |
| 13 | 50–54 | 4 min | Failures | Four failures |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 1,940 words to say, or 15 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 16 minutes. That leaves about 29 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** Four answers change this design, so I'd ask them first. Must I call all 200 suppliers, or may I choose a useful subset? May I show partial results if I clearly say who is missing? Does one hour mean that a result may be shown until it's an hour old, or that every fare stays bookable for an hour? And is booking in scope? I'll assume a subset is fine, partial results are fine, nothing is shown once it's an hour old, and booking is a separate service that checks the price again.

**Board:**

- In scope: search, compare, live updates, reconnect.
- Out of scope: booking, payment, seat maps.
- Given: 20–200 suppliers; JSON, SOAP, XML and Protobuf; some answer in minutes; results are valid for one hour.

**Decision:** The search outlives the HTTP request that started it, so it needs its own stored identity.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five requirements, in this order. I also want to agree on the word "duplicate". The same flight with a checked bag and without one is two offers, not a duplicate. Hiding that would make "cheapest" misleading. I'd leave out booking, price alerts and personal ranking.

**Board:**

1. Start a search for a route, dates, passengers and cabin, and get an ID immediately.
2. Show useful offers fast, then keep adding better ones.
3. Show each comparable offer once, at its cheapest price, and remember who else sells it.
4. Keep a result readable until it is one hour old, so late suppliers, paging and reconnects work.
5. Always show which suppliers haven't answered.

**Decision:** Duplicates are matched on flight **and** fare terms, never on flight number alone.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** Speed here means time to a useful answer, not time to the last supplier. Suppliers may answer for five more minutes, and those answers improve the page. I'd choose availability over completeness: a missing supplier gives a labeled partial page, never an error. Inside one search, an update must never move the traveler back to an older state. And once we accept a supplier's answer, losing one machine or one zone must not lose it, because we may have paid for that call.

**Board:**

| Property | Target (assumed) |
|---|---|
| First offers | p95 ≤ 2 s live; p95 ≤ 500 ms when another traveler just ran the same search |
| Late answers | Accepted for 5 minutes; readable until the result set is 1 hour old |
| Availability | 99.95% for creating and reading a search, about 22 minutes a month |
| Consistency | Eventual across suppliers; strictly ordered inside one search |
| Durability | An accepted answer survives the loss of a pod or a zone |
| Isolation | A slow supplier can't use another supplier's capacity |

**Decision:** We promise a deadline and an honest list of what is missing, not completeness.

## 4. Capacity [08–13 min | 5 min]

**Say:** Traffic from users is small. The fan-out is the real load. If every search called 200 suppliers we'd send 116,000 calls a second, and no supplier would accept that. Two things cut it. About 70% of searches can reuse a result that someone else just created. For the rest, a planner picks about 40 useful suppliers. That leaves roughly 7,000 calls a second. Each call waits about a second and a half, so about 10,000 are open at once. One percent of the calls take minutes, and those add another 8,000. That's why the connectors use asynchronous I/O. One result set is about 1 MB, so I store it once per distinct search and let travelers share it.

**Board:** 5 million searches a day, 10× peak, 3 page reads per search, 1.5 s and 50 KB per supplier call, 1% of the calls late by 2 minutes, 200 KB sent to the browser per search, streams open for 5 minutes, 2,000 offers of 500 bytes per result set.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Searches created | 5M ÷ 86,400 | 58/s; peak 580/s | The API tier is small |
| Page reads | 15M ÷ 86,400 | 174/s; peak 1,740/s | Serve from memory |
| Fan-out, naive | 580 × 200 | 116,000 calls/s | Rejected |
| Fan-out, planned | 580 × 30% × 40 | 6,960 calls/s | Reuse and a planner |
| Calls open at once | 6,960/s × 1.5 s; late ones: 6,960/s × 1% × 120 s | 10,400 + 8,400 = 18,800 | Async connectors |
| Network | in: 6,960 × 50 KB; out: 580 × 200 KB | 348 MB/s (2.8 Gbit/s) in; 116 MB/s (0.9 Gbit/s) out | Drop raw payloads early |
| One hour of results | 580 × 30% × 3,600 × 1 MB | 626 GB; 1.9 TB with 3 copies | A store with expiry |
| Open streams | 580/s × 300 s | 174,000 | A separate streaming tier |

**Decision:** Supplier fan-out is the scaling problem. Reuse, planning and per-supplier limits come before more servers.

## 5. Core entities [13–16 min | 3 min]

**Say:** The main idea is to separate the traveler's search from the shared supplier work. A session belongs to one traveler. A run is the supplier work for one normalized question, and many sessions can point to the same run. Every change to a run gets the next sequence number. A run also has an epoch. If we ever rebuild it, the epoch goes up, so a browser can tell that its old position is no longer valid.

**Board:**

| Entity | Identifier | Notes |
|---|---|---|
| Search session | `search_id` | One traveler; points to one run |
| Query run | `run_id`, found by `query_key` | Shared; has an `epoch` |
| Supplier task | `run_id + supplier_id + wave` | Fixed ID, so a repeat is recognized |
| Offer group | `group_key` | One winner, all alternatives kept |
| Change | `epoch : seq` | The browser's position |

`query_key` covers the legs in order, dates, passenger types and ages, cabin, currency, market and fare eligibility. Leaving out market or eligibility would show one customer another customer's private fare.

**Decision:** Many travelers share one run; the change number makes updates and reconnects safe.

## 6. APIs [16–20 min | 4 min]

**Say:** Creating a search returns an ID straight away, and a repeated click with the same key returns the same search. Updates use Server-Sent Events, because they only flow one way and the browser reconnects by itself, sending the last ID it saw. The results call saves the sorted list of offers for one change number, so paging doesn't jump while offers arrive. For booking, the client sends an offer ID, never a price. We ask the supplier again, and a changed price needs the traveler's consent. A search that belongs to someone else returns 404.

**Board:**

```http
POST /v1/flight-searches            Idempotency-Key: 7c1f
{"legs":[{"from":"BKK","to":"NRT","date":"2027-01-20"}],"adults":2,
 "cabin":"ECONOMY","currency":"THB","market":"TH"}
202 {"search_id":"fs_81","events_url":"/v1/flight-searches/fs_81/events?run=r_12",
     "suppliers":{"planned":40,"answered":0},"expires_at":"2026-12-23T10:00:00Z"}

GET /v1/flight-searches/fs_81/events?run=r_12     Last-Event-ID: 3:417
id: 3:418
event: offers
data: {"upsert":[{"group":"g_9","version":4,"total_minor":1070000,"currency":"THB",
       "supplier":"remote","priced_at":"2026-12-23T09:03:10Z"}],"remove":[],"answered":39,
       "missing":[{"supplier":"s_7","reason":"TIMEOUT"}]}

GET /v1/flight-searches/fs_81/results?sort=price&limit=50&cursor=...
200 {"as_of":"3:418","status":"PARTIAL","offers":[...],"next_cursor":"..."}

POST /v1/flight-offers/of_55/quotes      (handoff to booking)
200 {"quote_id":"q_7","total_minor":1152000,"price_changed":true,
     "valid_until":"2026-12-23T09:20:00Z"}
```

Errors: `400` bad route, `404` unknown or not yours, `410` expired, `429` with `Retry-After`.

**Decision:** `200` with `status: PARTIAL` is a normal answer. While it is partial, the page says "cheapest found", not "cheapest".

## 7. Databases [20–24 min | 4 min]

**Say:** I'd use two stores because there are two jobs. PostgreSQL holds sessions, runs and the outbox. The volume is low, and I need a transaction plus one unique rule: at most one current run per query. That rule is also how a thousand identical searches start only one fan-out. Results go to a wide-column store such as ScyllaDB or Cassandra with a one-hour expiry. All rows for a run sit in one partition, so one conditional write can update the offers, the supplier marker and the change number together. I wouldn't put results in PostgreSQL. That's 174 MB a second of data that dies within an hour.

**Board:**

```sql
-- PostgreSQL: who asked, and which run they share
query_run(run_id PK, query_key, epoch, is_current, plan_json, started_at, expires_at)
  UNIQUE (query_key) WHERE is_current            -- one run that can be joined
  -- after 30 minutes, the next search switches it off and starts a new run
search_session(search_id PK, run_id FK, owner_id, idem_key, created_at)
  UNIQUE (owner_id, idem_key)
outbox(id PK, run_id, payload, published_at)     -- index on unpublished rows

-- Wide-column store, partition key = run_id; every row expires together with its run
run_state((run_id), kind, item_key, version, body)
  HEAD      epoch, seq, expires_at, which suppliers answered or failed
  SUPPLIER  when its last applied call started, and which groups it is in
  GROUP     winner and alternatives, per offer group
  CHANGE    seq -> which groups changed
  LIST      seq and sort order -> group IDs, for paging
```

One table and one partition per run, because a conditional batch in Cassandra must stay in one partition of one table. DynamoDB transactions are the alternative.

**Decision:** PostgreSQL decides which run is current. The result store decides what the traveler sees.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw it left to right. The gateway checks identity and rate limits. The Search API builds the query key and, in one transaction, saves the session and either joins the current run or creates a new one with its supplier plan and an outbox row. It returns the ID without waiting for any supplier.

The relay publishes one task per chosen supplier. Each supplier has its own queue, so a slow airline only delays itself. A connector translates the task to SOAP, JSON, XML or Protobuf and calls the supplier with a deadline. Only that connector can read the supplier's credentials.

When the answer arrives, the connector converts it to our format and appends it to the answers topic. Only then does it acknowledge the task. The topic is keyed by run, so one aggregator handles all answers for a run in order. It removes duplicates, picks winners and writes the result store in one conditional batch. Then it refreshes the hot page in Redis and sends a small wake-up.

The results gateway holds the open streams. On a wake-up it reads what changed and pushes it. A wake-up can get lost, so the gateway also checks each of its runs every ten seconds. It owns the socket and nothing else.

**Board:** diagram 1.

![Flight search architecture: request path left to right, supplier answers returning to the browser](diagrams/01-architecture.png)

[Editable SVG](diagrams/01-architecture.svg)

**Decision:** Save the work before calling anyone, give each supplier its own queue, and give each run one owner. Redis can be deleted at any time without losing a result.

## 9. Deep dives [31–37 min | 6 min]

### A. Removing duplicates while answers still arrive (3 min)

**Say:** Each supplier answer is applied as one unit, and it replaces everything this supplier said before. If this answer is already in, or one from a later call, I skip it and only repeat the wake-up. Otherwise I place every offer in its group. The group key is the flight segments in order, plus cabin, baggage, change and refund rules, passengers and currency. Inside a group I keep every supplier's offer and pick the lowest total. Ties use a fixed supplier order, so the result doesn't depend on who answered first. Then one conditional batch writes the groups, the marker and the next change number, but only if the epoch and number are still what I read. If an old aggregator wakes up after a pause, its write fails. Because I keep the alternatives, a withdrawn offer falls back to the next cheapest.

**Board:**

| Time | Answer | Effect | Change |
|---|---|---|---|
| 0.4 s | SwiftAir: 11,500, no bag | New group, SwiftAir wins | 416 |
| 1.1 s | BudgetFlights: 10,900 no bag; 12,200 with bag | First group drops to 10,900; the bag fare is a second group | 417 |
| 3 min | RemoteTravel: 10,700, no bag | First group drops to 10,700 | 418 |

### B. Keeping suppliers from hurting each other (3 min)

**Say:** Pool size comes from the contract. A supplier that allows 200 calls a second and takes 1.5 seconds needs 300 open calls, not more. Every call has two limits. The soft limit is the time left before our two-second deadline, minus 300 milliseconds to save and merge. When it passes, the page stops waiting and shows the supplier as missing. The gateway works that out from the saved plan, so it's right even if a connector has died. The hard limit is up to five minutes. Between the two, the call continues in a small slow lane, so it no longer holds a fast slot. I retry once, only for connection errors, 429 or 5xx, and only if time and quota remain. A circuit breaker stops calls to a failing supplier. The contract's daily limit needs an exact counter, because a token bucket smooths the rate but can overshoot a daily total.

**Board:** `soft limit = min(supplier's normal time, deadline − now − 300 ms)`; pool = 200/s × 1.5 s = 300.

**Decision:** One conditional write keeps a run correct. Separate queues, pools and limits keep suppliers apart.

## 10. Critical flow [37–42 min | 5 min]

**Say:** I'll trace one search. The API commits the session, run and outbox together and returns the ID. The browser opens the stream. The relay publishes forty tasks. A connector gets fifty offers, saves them in the topic, then acknowledges the task. If it crashes before the acknowledgement, the task comes back, and we pay for the search call again. The aggregator applies the answer as change 417, and the browser sees a cheaper fare.

Now the failure. The gateway pod dies. A late supplier adds change 418 while nobody is connected, and it's stored anyway. The browser reconnects to another pod and sends 3:417. The new pod reads the changes after 417, sends the latest version of each changed offer, and continues live. If the epoch is different, it sends a reset with a full snapshot instead of guessing. If the run has expired, the page offers a new search.

**Board:** diagram 2.

![Flight search sequence with a lost stream and resume](diagrams/01-sequence.png)

[Editable SVG](diagrams/01-sequence.svg)

**Decision:** Every change is stored before any browser sees it, so losing a connection never loses a result.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** The API, connectors and gateways hold no state, so I add pods. Answers are partitioned by run, which spreads evenly. The hot case is a popular route before a holiday. A thousand travelers asking the same question join one run, so supplier calls don't grow, and the gateways serve one shared page.

The first bottleneck is supplier limits, not our hardware. With 18,800 open calls, we need 38 connector pods at 500 each. I'd run 57, so that losing one of three zones still leaves 38. But more pods don't help if a supplier allows only 50 calls a second. So the planner ranks suppliers by how often they win, how fast they are and what they cost. It calls a second wave only when the first one is weak.

Streams scale separately: 174,000 streams at 20,000 per pod is 9 pods, or 15 with room to lose a zone. I'd scale that tier on connections, not CPU. The events URL contains the run ID, so the load balancer can send all streams of one run to the same pod. That's only a preference: any pod can serve any run.

**Decision:** Partition by run. Spend supplier capacity where it is most likely to win the traveler a better fare.

## 12. Caching, queues and repeats [46–50 min | 4 min]

**Say:** Reuse comes from the shared run. A run can be joined for its first 30 minutes and ends after an hour, so no price is ever older than an hour. The first traveler gets the full hour. Someone who joins at the last moment gets 30 minutes. The response says when the results end, and then the page offers a new search. Close to departure I'd shorten the join window, because fares move faster. Redis holds only the hot first page and the wake-up channel.

Tasks use a queue that acknowledges one message at a time, such as SQS or RabbitMQ. Tasks are independent and take from 300 milliseconds to minutes. Kafka remembers only one position per partition, so one slow task would hold back all the finished ones behind it. Answers do use Kafka, because I want order within a run and the ability to replay. Every hop delivers at least once, so I design for repeats.

**Board:**

| Hop | What makes a repeat harmless |
|---|---|
| Browser retries the search | `UNIQUE (owner_id, idem_key)` returns the first search |
| Relay publishes a task twice | The answer of the later call replaces the first one; it costs an extra call |
| An answer is delivered twice | The supplier marker knows it, so only the wake-up is repeated |
| A wake-up is lost | The gateway checks its runs every 10 s anyway |
| An event is sent twice | The browser ignores an offer version it already has |

**Decision:** At-least-once delivery with fixed identities. I don't claim exactly-once delivery.

## 13. Failures and recovery [50–54 min | 4 min]

**Say:** Four failures matter most. The table shows what the traveler sees and how we recover. For overload, I'd first stop the second wave, then close the slow lane, then widen the join window, and only then reject new searches with 429. That order protects travelers who are already searching.

To know it's healthy, I'd watch four numbers: time to the first useful page, how many planned suppliers answer within two seconds, supplier calls per search, and how often the price changes at booking. The first and the last are what the traveler feels, so those two should wake someone up. The other two explain why.

**Board:**

| Failure | What the traveler sees | Recovery |
|---|---|---|
| A supplier is slow or broken | A partial page that names it as missing | The breaker opens, then test calls close it |
| A connector dies mid-call | Nothing | The task returns after its visibility timeout; we may pay for the call again |
| Redis is down for minutes | Slightly slower pages | Gateways read the result store and check for changes every 2 s instead of 10 |
| The answers topic is down | Stored results only | Connectors stop taking tasks; expired tasks are dropped and shown as missing |

**Decision:** Each failure costs speed or completeness. None of them shows a wrong fare as current.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** Search prefers availability. A partial page now beats a complete page too late. Inside one run the order is strict, because one conditional write decides the next number. Across suppliers there is no single "now", so each offer shows when it was priced. I don't copy searches to another region. If a region fails, travelers search again. That's cheap compared with replicating data that expires in an hour. Booking needs stronger guarantees, and it has its own design.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Sessions and runs | Synchronous standby in a second zone | 0 for a zone loss | 1–2 min |
| Results and answers | 3 copies across zones, and a write counts only when at least 2 have it | 0 for a zone loss | None; it keeps serving |
| Redis | 1 replica | Not needed; rebuilt from the store | Slower until warm |
| A whole region | None | The open searches are lost | Traffic moves; travelers search again |

**Decision:** Strong order inside a run, eventual across suppliers, and no cross-region copy for data that lives one hour.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** A search is a stored run. The API saves the work and returns an ID. Each supplier has its own queue, pool and deadline. Answers are saved before they're acknowledged, merged by one owner per run, and numbered. The browser gets each change as an event and can reconnect anywhere with its last ID.

My three main decisions are to share one run between identical searches, to isolate every supplier, and to number every change so that late answers and reconnects are safe. The bottleneck is supplier capacity. I handle it with reuse and a planner that calls the most useful suppliers first.

The main trade-off is complexity. With twenty fast suppliers, I'd start with one synchronous call and a two-second timeout. Suppliers that take minutes are what justify the stored run.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like more depth on late suppliers or on supplier cost?"

**Decision:** Close on the trade-off, not on the list of components.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: the streaming pod dies

**If asked:** "The pod holding the stream dies. How does the traveler continue without losing or repeating an update?"

**Answer to speak:** Nothing is lost, because the pod only owns the socket. Every change is saved in the result store first, with an ID made of the run's epoch and a sequence number. The browser reconnects to any other pod and sends the last ID it saw, for example 3:417. The new pod reads the changes after 417, sends each changed offer once in its latest version, and continues live. If the epoch is different, it sends a reset with a full snapshot. If the run has expired, the page offers a new search. A repeated event does no harm, because the browser ignores a version it already has.

**Deeper explanation:** The order of the first steps matters. Subscribe first and read second. If you read first, a change that lands between the read and the subscription is missed.

```text
on connect(last_id):
  subscribe(run)                              # 1. start listening
  catch_up(last_id)                           # 2. then read
on a wake-up, and every 10 s without one:
  catch_up(the last ID that I sent)

catch_up(id):
  head = read HEAD(run)
  expired:                                    say so, close the stream
  id is empty, or its epoch != head.epoch:    reset + full snapshot
  head.seq > id.seq:                          the latest version of each group in the CHANGE rows
                                              after id.seq, or "remove" if the group is gone
```

A dead pod drops about 20,000 streams at once. The SSE `retry:` field tells browsers how long to wait before reconnecting. Send each browser a random value between 1 and 5 seconds, which spreads the reconnects to about 5,000 a second. Use the same trick during deployments.

**Trade-off and limits:** Resume works while the run exists, which is at most one hour. It guarantees the latest state of each offer, not every intermediate price. If someone needs every price movement, that is a price-history product with its own store.

**Likely cross-question:** "Why not WebSocket?" Updates flow one way, and SSE gives reconnect with the last ID for free. One real limit: the browser's `EventSource` can't add an `Authorization` header, so I'd use a cookie or a short-lived token in the URL. I'd move to WebSocket if the page also had to send frequent messages.

### Follow-up 2: Redis is down for several minutes

**If asked:** "Your cache is down for five minutes. What happens to live searches, and how do you recover?"

**Answer to speak:** Travelers lose some speed, not their results. Redis holds two things: the hot first page and the wake-up channel. Both can be rebuilt. When it's down, a gateway reads the first page from the result store, and it checks each active run for changes every two seconds instead of every ten. New searches still work, because joining a run is decided in PostgreSQL. We never call suppliers again just because the cache is empty. When Redis returns, pages are written back as they're requested, so there's no big warm-up job that could overload the store.

**Deeper explanation:** Check that the fallback fits. There are 174,000 open streams. But only a run that's younger than five minutes can still change, and that's 174 new runs a second × 300 seconds = 52,000 runs with about 3.3 streams each. When a run is complete, the gateway tells the browser and stops checking it. One check is one small read of the `HEAD` row, shared between the streams of the run.

| How streams are spread | Reads per second | Per node, 12 nodes |
|---|---|---|
| Normal day, by run ID, every 10 s | 52,000 ÷ 10 s = 5,200 | 430 |
| Redis down, by run ID, every 2 s | 52,000 ÷ 2 s = 26,000 | 2,200 |
| Redis down, at random: a run's 3.3 streams sit on about 3 gateways | 80,000 | 6,700 |

Sharing hardly helps when streams are spread at random. That's why the load balancer routes by run ID. It has a limit per pod, so one very popular run can spill over to a second gateway.

Choice of cache: Redis, because I need publish/subscribe and expiry as well as key lookup. Memcached would be enough for the hot page alone, but I'd then need another wake-up channel.

**Trade-off and limits:** Updates arrive up to two seconds later during the outage. The result store must be sized for the outage, not only for normal days, and that has to be load-tested.

**Likely cross-question:** "What if the result store is down too?" New live searches can't be saved, so I'd stop starting them and return 503 with `Retry-After`. Answers already in Kafka are applied when the store returns, if the run hasn't expired.

### Follow-up 3: the last 1–2% of suppliers are very late

**If asked:** "One or two percent of suppliers answer after minutes. Do you wait, drop them, or use them?"

**Answer to speak:** I never make the traveler wait for them, and I don't throw their answers away. The page has a two-second deadline. The supplier call can live for up to five minutes in a slow lane. At two seconds the page shows that supplier as missing. If it answers later, the answer takes the normal path: saved, merged, numbered and pushed. The traveler sees "a cheaper fare was found". Then I measure whether waiting was worth it. If a supplier is often late and almost never wins, I'd remove it from the first wave, or ask it for a scheduled fare feed instead.

**Deeper explanation:** Three rules keep late answers safe.

- **Never overwrite newer data.** Each answer carries the time when its call started. If a later call was applied, an earlier one is dropped. (The queue's delivery count doesn't work here, because a task that was published twice has two counts.)
- **Never resurrect an expired run.** The conditional write checks `expires_at`, and each row gets only the time that its run has left.
- **Never reorder the page under the user's finger.** The page inserts a "1 cheaper fare" bar and applies it when tapped.

A useful weekly report has one row per supplier: percentage late, percentage of wins, wins that came late, and cost per winning offer.

**Trade-off and limits:** The slow lane is bigger than it sounds. One percent of 6,960 calls a second, open for two minutes, is 8,400 connections, almost as many as all normal calls together. A waiting call needs a little memory and no thread, so I'd allow 10,000 and close this lane first under load. If two percent were late, I'd have to choose, and drop the suppliers that rarely win.

**Likely cross-question:** "What if the traveler has already left?" The answer still helps the next person who joins the run, so I let it finish while the run can be joined. After that I cancel it.

### Follow-up 4: a connector crashes with calls in flight

**If asked:** "A connector pod dies after the supplier answered but before you saved it. What happens?"

**Answer to speak:** That answer is lost and the call is made again. The task was never acknowledged, so the queue hands it to another connector after the visibility timeout. For a search call that is safe, because a search changes nothing at the supplier. The real cost is quota and money, so I count repeated calls per supplier. If the pod dies after saving the answer but before acknowledging, the task runs again and the second answer simply replaces the first. I would not use this retry rule for booking or payment calls, where a repeat can buy a second ticket.

**Deeper explanation:** The three crash points:

| Crash point | State left behind | Result |
|---|---|---|
| Before the call | Task unacknowledged | Runs once elsewhere |
| After the answer, before the save | Task unacknowledged, answer lost | One extra paid call |
| After the save, before the acknowledgement | Answer saved, task returns | A second answer from a later call replaces the first |

Set the visibility timeout just above the soft limit, about 5 seconds, and extend it with a heartbeat while a slow-lane call is still running. A redelivered task checks its deadline first. If the run can't use the answer any more, the task is recorded as skipped instead of being called.

**Trade-off and limits:** At least once, never exactly once. A long visibility timeout delays recovery; a short one causes needless repeats. The heartbeat is what lets me keep it short.

**Likely cross-question:** "Can you avoid paying twice?" Only if the supplier supports a request ID and returns the stored answer for a repeat. Otherwise I accept it: at 7,000 calls a second, one pod loss repeats at most about 500 calls.

### Follow-up 5: the cheapest fare fails at booking

**If asked:** "A supplier keeps winning with a low price, but the fare fails or goes up at checkout. What do you do?"

**Answer to speak:** I'd treat price accuracy as part of supplier quality. Booking always asks the supplier again, so nobody is charged a price they didn't accept. The damage is trust: the traveler clicked one price and saw another. So I record the result of every recheck: same price, higher, or sold out. If a supplier's accuracy on a route drops below a limit, its offers stop winning ties, then lose their "cheapest" label, and finally leave the first wave. I'd agree those limits with the partner team, because it affects a commercial relationship.

**Deeper explanation:** Keep one counter per supplier and route group over a rolling 24 hours: `rechecks`, `same_price`, `price_up`, `sold_out`. Accuracy is `same_price ÷ rechecks`. Act only after enough samples, for example 200 rechecks, or a quiet route will swing wildly.

| Accuracy | Action |
|---|---|
| ≥ 95% | Normal |
| 85–95% | Loses ties; offers rechecked in the background when they reach the top 3 |
| < 85% | Shown, but can't hold the "cheapest" label; moved to the second wave |

**Trade-off and limits:** Background rechecks cost supplier calls, so only offers near the top get one. The numbers above are starting points to tune, not known values.

**Likely cross-question:** "Why not recheck every offer?" 2,000 offers a run would multiply supplier calls by about fifty. Only the few offers a traveler might click are worth it.

### Follow-up 6: ten times the traffic

**If asked:** "Traffic grows to 50 million searches a day. What breaks first?"

**Answer to speak:** Supplier limits break first. At today's reuse rate we'd need about 70,000 supplier calls a second, and contracts won't grow ten times. So the first job is fewer calls per search, not more servers. Reuse rises naturally, because more people ask the same question. I'd also cut the first wave from forty suppliers to twenty, and ask the biggest suppliers for scheduled fare feeds that we search ourselves. After that, the result store needs more nodes and the streaming tier grows about ten times. I'd split the system into independent cells by market, so one bad deployment can't stop every market.

**Deeper explanation:**

| Quantity | Today | 10×, unchanged | 10×, after the changes |
|---|---|---|---|
| Peak searches | 580/s | 5,800/s | 5,800/s |
| Runs created | 30%: 174/s | 1,740/s | 15%: 870/s |
| Supplier calls | × 40: 6,960/s | 69,600/s | × 20: 17,400/s |
| Results per hour | 626 GB | 6.3 TB | × 0.5 MB: 1.6 TB |
| Open streams | 174,000 | 1.74M | 1.74M, about 87 pods at 20,000 |

Migration order: measure win rate per supplier; run the smaller first wave for 5% of searches and compare price quality; add one supplier feed; then split into cells. Each step can be switched off with a flag.

**Trade-off and limits:** A smaller first wave can miss a cheaper fare, so it needs a guardrail: the average gap between the first-wave price and the full-search price. The 15% figure is a hope until measured.

**Likely cross-question:** "Why not cache results for longer?" The prompt limits validity to one hour, and older fares fail more often at booking. A longer cache would save calls and cost trust.

## Sources and provenance

- **Prompt evidence:** the reports linked at the top, read on 23 December 2026 in an authorized browser session. Dates, roles and what each source does not say are in the [evidence ledger](evidence.md#1-flight-search-aggregation).
- **Already in this playbook:** [the longer flight chapter](../06-round3-flight-aggregation.md) and [the beginner walkthrough](../individual-solutions/round3/01-flight-search-20-200-suppliers.md). This answer keeps their traffic assumption of 5 million searches a day with a 10× peak.
- **Checked while writing (23 December 2026):** the [WHATWG server-sent events specification](https://html.spec.whatwg.org/multipage/server-sent-events.html) for `Last-Event-ID`, `retry` and the missing custom headers, and the [Cassandra batch documentation](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/dml.html) for single-partition isolation. On 25 December: Kafka's [`acks=all`](https://kafka.apache.org/41/generated/producer_config.html) and [`min.insync.replicas`](https://kafka.apache.org/41/generated/topic_config.html), which together give "a write counts only when at least two have it".
- **Tested:** 20,000 random searches with repeated, reordered and withdrawn answers, lost wake-ups and rebuilt runs. The page always ended with the same offers as the store. And on PostgreSQL 17, 80 identical searches at the same time started one run.
- **My own reasoning:** the shared run, the epoch and change number, the two supplier limits, the numbers and the follow-up answers. None of it describes Agoda's real system.
