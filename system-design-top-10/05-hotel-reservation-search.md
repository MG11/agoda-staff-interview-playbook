# 5. Hotel reservation and inventory search

> **Evidence: first-hand, but Senior level and a platform round.**
>
> - **Best match:** [LeetCode 6859065](https://leetcode.com/discuss/interview-experience/6859065), Senior, Bangkok relocation, published 19 June 2025. A platform round on hotel inventory lookup that combines internal data with outside providers, designed for scale and failures. That candidate's Round 3 was culture fit.
> - **Weaker:** a third-party guide lists hotel reservation and inventory search among its architecture prompts. No first-hand Round 3 report was found. See the [evidence ledger](evidence.md#5-hotel-reservation-and-inventory-search).
> - **Assumed here:** the reservation part, the number of hotels, all traffic, the rules for holds and prices, and every product name.

**Prompt to practice:** Design hotel search and reservation. Guests search by place, dates and number of guests, across hotels that give us rooms directly and hotels that come from outside suppliers. Then they book a room for every night of the stay. Never sell a room that doesn't exist.

**The answer in one line:** search reads a fast copy that may be a few seconds old; booking asks the owner of the room and takes every night, or none.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | Who owns the rooms |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Searches, updates, memory |
| 5 | 13–16 | 3 min | Core entities | The night is the unit |
| 6 | 16–20 | 4 min | APIs | Search, offer, reserve, update |
| 7 | 20–24 | 4 min | Database | One hotel, one shard |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | All nights or none; search in memory |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a night sold out |
| 11 | 42–46 | 4 min | Scaling | Updates, busy cities |
| 12 | 46–50 | 4 min | Caching, events, repeats | Why a repeat is harmless |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 2,140 words to say, or 16 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 18 minutes. That leaves about 26 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** The first question decides everything: who owns the rooms? Some hotels give us a number of rooms to sell, so we are the owner of that count. Others come from outside suppliers, and only the supplier knows if a room is free. I'll support both. Second, how fresh must search be? I'll assume a few seconds for our own hotels and some minutes for suppliers. Third, may a hotel sell more rooms than it has? Yes, but that's the hotel's decision, and it's already inside the number the hotel gives us. Payment and the order of the booking steps are separate designs, so I'll only connect to them.

**Board:**

- In scope: search, exact offers, reserve, cancel, updates from hotels.
- Out of scope: reviews, loyalty points, how payment works (question 3), the step-by-step plan (question 4).
- Rule that must never break: for every night, `held + sold` never grows above the number the hotel gave us.

**Decision:** We are strict only about rooms that we own. For a supplier's room, the supplier's answer is the truth.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five. The third one makes hotels different from concert tickets. A seat is one thing for one evening. Here, a room type is a count for each night, and a stay needs several nights at the same time. Two free nights out of three are worth nothing to the guest. I'll assume prices are for two adults per room, with a fixed extra charge for each additional guest.

**Board:**

1. Search by area, dates and guests. Filter, sort and page through hotels.
2. Get an exact offer for one room: meal, cancellation rule and total price with taxes.
3. Reserve rooms for every night of the stay, or for none.
4. Cancel under the rule in the offer; the rooms go back on sale.
5. Let hotels and suppliers change prices, room counts and rules at any time.

**Decision:** The unit of stock is one night of one room type. The unit of a booking is all the nights together.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** Search and booking want opposite things, so I give them different targets. Search must be fast and always available, and it may be slightly old. Booking may take a second, but it must be right. If a guest sees a room that has just been sold, that's annoying. If two guests arrive at midnight for one room, that's a disaster. For suppliers, I promise less freshness, because they limit how often we may ask.

**Board:**

| Property | Target (assumed) |
|---|---|
| Search | p95 ≤ 300 ms, 99.95% available |
| Reserve | p95 ≤ 1 s without the bank's time, 99.9% available |
| Freshness, own hotels | A change is visible in search within 10 s; a whole chain's bulk change within 1 hour |
| Freshness, suppliers | Busy hotels within 15 minutes, the others within 24 hours; the age is shown |
| Overselling | We never sell above the number that the hotel allows at that moment |
| Durability | No confirmed reservation is lost when a zone fails |

**Decision:** Search may be a little wrong. A reservation may not.

## 4. Capacity [08–13 min | 5 min]

**Say:** I'll assume one million hotels. 600,000 give us rooms directly, and 400,000 come only through suppliers. I'll take fifty million searches a day and one booking per hundred searches. At a tenfold peak that's 5,790 searches a second and only 58 bookings. So bookings are rare, and I can afford to be strict with them.

The surprise is the write load. It doesn't come from guests. It comes from hotels that change prices and counts all day. If each of our own hotels changes 500 night values a day, that's 35,000 rows a second at peak.

The second surprise is memory. One million hotels with 20 room-and-rate combinations and 365 nights is 7.3 billion prices. At five bytes each, four for the price and one for the rules, all of them fit in 38 gigabytes. So search can calculate from memory, and I don't need to prepare results.

**Board:** 1M hotels, 600,000 of them our own, with 5 room types and 4 rate plans each, 365 nights ahead. 50M searches a day, 10× peak, 20 KB per answer. 1 exact offer per 20 searches, 1 booking per 100. Our own hotels change 500 values a day each, 25 per message. A city search looks at 5,000 hotels for 3 nights. 20 suppliers; the largest has 100,000 hotels and allows 100 requests a second, one request covers one hotel for one month. 40% of offers and bookings are for supplier hotels. 80 B per night row, 2 KB per booking.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Searches (reads) | 50M ÷ 86,400 | 579/s; peak 5,790/s | Answer from memory |
| Exact offers | 2.5M ÷ 86,400 | 29/s; peak 290/s | Ask the owner every time |
| Bookings (writes) | 500,000 ÷ 86,400 | 5.8/s; peak 58/s | Few, so make them strict |
| Updates from own hotels | 600,000 × 500 ÷ 86,400 | 3,470 rows/s; peak 34,700/s, plus 1,400 outbox rows/s | 16 shards, 2,300 rows/s each |
| Requests to the largest supplier | 10,000 busy hotels × 3 months ÷ 15 min, plus the rest once a day, plus its offers and bookings | 33 + 14 + 29 + 6 = 82/s at peak, 100/s allowed | Refresh busy hotels first |
| All prices in memory | 7.3B × 5 B + 1.8B counts × 1 B | 38 GB; 115 GB with 3 copies | No prepared results |
| Work per search | 5,000 × 20 × 3 = 300,000 numbers | about 10 ms; 58 CPU cores at peak | 12 nodes with 16 cores |
| Database size, own hotels | 600,000 × 25 × 365 × 80 B; 500,000 × 2 KB × 365 | 438 GB + 365 GB a year; 2.4 TB with 3 copies after a year | Size isn't the problem |
| Network | 5,790 × 20 KB | 116 MB/s (0.9 Gbit/s) out | Photos come from a CDN |

**Decision:** Keep every price in memory for search. Size the database for the hotels' updates, not for the guests.

## 5. Core entities [13–16 min | 3 min]

**Say:** The night is the unit. A stay from the 10th to the 13th means the nights of the 10th, 11th and 12th. The 13th is the day you leave, and it isn't sold.

Look at who may write what. The hotel owns `total` and `closed`. We own `held` and `sold`. A hotel update never touches our two numbers, so it can never erase a booking. The offer isn't stored at all. It's a signed token that contains the hotel, the nights, the price and an expiry time.

**Board:**

| Entity | Key | Notes |
|---|---|---|
| Night stock | `hotel, room type, night` | `total`, `closed` from the hotel; `held`, `sold` from us |
| Night price | `hotel, room type, rate plan, night` | Price and minimum stay |
| Rate plan | `hotel, rate plan` | Meal and cancellation rule |
| Offer | No row: a signed token | Exact total, kept for 10 minutes |
| Reservation | `reservation_id` | `HELD → PAYING → CONFIRMED → CANCELLED`, or `RELEASED` |

Free rooms for a stay = the smallest `total − held − sold` over its nights.

**Decision:** Each number has exactly one owner. That removes most conflicts before they start.

## 6. APIs [16–20 min | 4 min]

**Say:** Four calls. Search answers from the copy and says how old it is. When the guest picks a room, we ask the owner for the exact price and return a signed offer. Because it's signed, the guest can't change the price, and we don't store millions of offers that nobody books. Reserve takes that offer and an idempotency key. If a night is gone, we name the night, so the page can suggest other dates. The last call is for hotels. It carries a version, so a late update can't replace a newer one.

**Board:**

```http
GET /v1/hotel-searches?area=bangkok&check_in=2027-01-10&check_out=2027-01-13&adults=2&sort=price
200 {"results":[{"hotel_id":"h_7","from_total_minor":1200000,"currency":"THB",
      "rooms_left":2,"priced_at":"2027-01-03T08:00:01Z"}],"next_cursor":"..."}

POST /v1/offers
{"hotel_id":"h_7","room_type":"DLX","rate_plan":"BB","check_in":"2027-01-10",
 "check_out":"2027-01-13","adults":2,"rooms":1}
200 {"offer":"<signed token>","total_minor":1200000,"currency":"THB",
     "free_cancel_until":"2027-01-08T11:00:00Z","valid_until":"2027-01-03T08:12:00Z"}

POST /v1/reservations                Idempotency-Key: r_51
{"offer":"<signed token>","guest":{"name":"..."},"card_token":"tok_9"}
202 {"reservation_id":"rs4_88","status":"PROCESSING"}
409 {"code":"NIGHT_SOLD_OUT","night":"2027-01-11"}      409 {"code":"OFFER_EXPIRED"}

PUT /v1/partners/hotels/h_7/nights   (signed by the hotel's system)
{"room_type":"DLX","from":"2027-01-10","to":"2027-01-12","total":5,"closed":false,"version":88123}
200 {"applied":true}
```

**Decision:** Search returns a hint. The signed offer is the promise. The reservation is the fact.

## 7. Database [20–24 min | 4 min]

**Say:** I'd use PostgreSQL and split it by hotel into sixteen shards. All nights of one hotel are on one shard, so a stay of any length is one local transaction. If I split by date instead, a three-night stay could need three shards.

The offer contains the hotel, so a repeated reserve call always reaches the same shard, where the unique key catches it. The reservation ID starts with the shard number, so I can find it later without searching. A daily job creates the rows for the night that is 365 days away. If a row is missing, the night isn't for sale, so a gap is safe.

**Board:**

```sql
night_stock(hotel_id, room_type_id, night, total, held, sold, closed,
            source_version, rev,       PRIMARY KEY (hotel_id, room_type_id, night))
night_price(hotel_id, room_type_id, rate_plan_id, night, price_minor, currency, min_nights,
            source_version, rev,       PRIMARY KEY (hotel_id, room_type_id, rate_plan_id, night))
reservation(reservation_id PK, hotel_id, guest_id, idem_key, room_type_id, rate_plan_id,
            check_in, check_out, rooms, total_minor, currency, state, hold_until,
            free_cancel_until, hotel_confirmed_at,
            UNIQUE (guest_id, idem_key))      -- index (state, hold_until)
outbox(id PK, hotel_id, type, payload, published_at)
```

`source_version` stops old updates from a hotel. `rev` grows with every change and stops old events in search. Both night tables are partitioned by month, so past months can be dropped.

**Decision:** Split by hotel, never by date. That keeps "every night or none" inside one database.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw three paths. The first is searching. The Search API asks the search nodes that hold this area. They calculate the answer from memory and return the best twenty hotels.

The second path is the hotels. Their systems send updates to the hotel gateway, which checks the version and writes to the property database. Each change leaves through the outbox to a topic, and the search nodes read their part of it. That's how a new price reaches search within seconds. The gateway also works in the other direction: it sends every new booking to the hotel, because the front desk must know who is coming.

Outside suppliers enter through the supplier link. It asks for the prices of busy hotels every few minutes and puts them into the same topic.

The third path is booking. The booking service asks the owner for the exact offer. For our own hotels, that's the property database. For a supplier's hotel, it's the supplier. Then it holds the nights, calls the payment gateway and confirms.

Search nodes save a snapshot every hour. A new node loads the last snapshot and then reads the topic from that point.

**Board:** diagram 1.

![Hotel architecture: searching, hotel updates and booking](diagrams/05-architecture.png)

[Editable SVG](diagrams/05-architecture.svg)

**Decision:** Everything flows into search, and nothing flows back from it. If all search nodes lost their data, no booking would be wrong.

## 9. Deep dives [31–37 min | 6 min]

### A. Every night, or none (3 min)

**Say:** The transaction first saves the reservation with the guest's key. If this key exists already, it's a repeated call, and I return the first reservation. I have to do this before I count rooms. Otherwise, a guest who took the last room and lost our reply would try again, meet her own hold, and hear "sold out". Then the transaction locks the night rows in date order, checks each one, and adds one to `held`. The order of the nights matters. If one guest locks the 11th and then the 12th, while another locks the 12th and then the 11th, both wait forever. With one fixed order, that can't happen.

If the second guest had to wait for a lock, the database checks the condition again on the new values. So the second guest sees the room as gone, gets fewer rows than nights, and we roll back.

The hold lasts thirty minutes. After payment, a second transaction moves each night from `held` to `sold`. A timer releases old holds, but never one that is being paid, for the same reason as in question 2: a missing answer from the bank isn't a "no".

**Board:**

```sql
BEGIN;
INSERT INTO reservation (..., idem_key, state, hold_until)
VALUES (..., :key, 'HELD', now() + interval '30 minutes')
ON CONFLICT (guest_id, idem_key) DO NOTHING;           -- 0 rows: a repeat, return that reservation
SELECT night FROM night_stock                          -- must return 3 rows
 WHERE hotel_id = 7 AND room_type_id = 2
   AND night BETWEEN '2027-01-10' AND '2027-01-12'
   AND NOT closed AND total - held - sold >= 1
 ORDER BY night FOR UPDATE;
UPDATE night_stock SET held = held + 1, rev = rev + 1  -- the same three nights
 WHERE hotel_id = 7 AND room_type_id = 2 AND night BETWEEN '2027-01-10' AND '2027-01-12';
INSERT INTO outbox ...;                                -- one row: the new state of these nights
COMMIT;                                  -- fewer than 3 rows: ROLLBACK, also the reservation
```

### B. Search from memory (3 min)

**Say:** Could I prepare a price for every possible stay? A guest can arrive on 365 days and stay up to 30 nights. That's about 11,000 stays for each room and rate, or 219 billion in total. Adding three numbers at search time is much cheaper.

So each search node keeps, for every room and rate in its areas, one row of 365 prices and one of 365 counts. A search finds the hotels in the area, takes the smallest count over the nights, adds up the prices, applies the filters and keeps the best twenty. For Bangkok with 5,000 hotels, that's 300,000 numbers, about ten milliseconds.

Areas are pieces of the map. A city search usually asks one node, and a search near a border asks two and merges the lists.

**Board:** `free = min(count[10], count[11], count[12])`; `total = price[10] + price[11] + price[12]`; then taxes and extra guests.

**Decision:** Strict and small on the booking side. Simple arithmetic in memory on the search side.

## 10. Critical flow [37–42 min | 5 min]

**Say:** A guest searches Bangkok for three nights. The search nodes return twenty hotels from memory. She picks the Deluxe room in hotel seven. Now we ask the property database for the three nights and the rate rules, and return a signed offer: 12,000 baht, valid for ten minutes. She books. One transaction locks the three nights in date order, finds a room on each, and holds them. We authorize the card, mark the nights as sold, confirm, and then collect the money, in the order of question 4. The hotel gateway tells the hotel.

Now the failure. Between the offer and the booking, someone takes the last room for the 11th. Our transaction finds only two of three nights, so it rolls back. The 10th and the 12th stay free for others. The guest hasn't paid anything. We tell her exactly which night is gone and show similar rooms. Within ten seconds, search stops offering that room for the 11th.

**Board:** diagram 2.

![Hotel booking sequence with one night sold out](diagrams/05-sequence.png)

[Editable SVG](diagrams/05-sequence.svg)

**Decision:** Hold first, money last. A guest never pays for a stay with a missing night.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** The first bottleneck is the updates from hotels, not the guests. Think of a hotel chain that changes all its prices for next year: 5,000 hotels, 20 combinations, 365 nights. That's 36 million rows. At our peak rate, it would keep everyone else waiting for seventeen minutes. So updates have two lanes. Closing a night goes into the fast lane, because it prevents a wrong sale. Price changes go into the normal lane, and one chain gets at most half of the rate. Its change then takes about 35 minutes, and nobody else notices. If a newer price for the same night arrives while an older one is waiting, I drop the older one.

Search grows by area. Sixty-four areas with three copies each fit on twelve nodes, and they use about 30% of the CPU at peak. If one zone fails, that becomes 45%. Bangkok at New Year is busier than other areas, so it gets more copies.

Bookings aren't a problem: 58 a second over sixteen shards. If one famous hotel gets thousands of requests for one night, the lock on that night is the limit, at a few hundred a second.

**Decision:** Protect "close this night" from the flood of price changes. Add copies where people search.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** The search nodes are my cache, so I don't add another one, except for a few seconds on the most popular searches. The rule is simple: a cached count can hide a room or show one too many, but it can never sell one.

Each event carries the full state of its nights, not "minus one". So a repeated or late event does no harm: the node keeps the highest `rev` for each night and ignores anything older. A lost event is different. The night would stay wrong until its next change, and for a quiet hotel, that can take weeks. So the outbox sends until the topic has the event, and once a day, each node compares its nights with the database.

The same events fill a small table that is split by guest, for the "my trips" page. The main database is split by hotel, so without that table we'd have to ask all sixteen shards for one guest's bookings. It's a small extra, so I leave it off the diagram.

**Board:**

| Repeat | What makes it harmless |
|---|---|
| The guest clicks "reserve" twice | The key is saved before the rooms are counted, so the second call finds the first reservation |
| A hotel's update arrives late or twice | Applied only if `version > source_version` |
| A change event is read twice | The search node keeps the highest `rev` |
| The timer and the payment touch the same hold | Each update checks the current state, so one of them wins |
| A booking is sent to the hotel twice | The hotel sees the same `reservation_id` |

**Decision:** Events describe the state, not the change. That makes repeats harmless, and a daily comparison finds gaps.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** The table has the main failures. The interesting one is bad data, because everything works and the result is still wrong. A hotel types 1,200 instead of 12,000, and a hundred guests book it. So a change of more than 70% is held back until the hotel confirms it.

I'd watch five signals. How often a booking fails because the night was gone or the price changed, for each hotel and supplier. The time from a hotel's change until it's visible in search. The age of the oldest waiting update. Bookings that a hotel hasn't confirmed after ten minutes. And a check for nights where `held + sold` is above `total`. That last one can happen when a hotel lowers its number, so it creates a task for a person. If it happens without such a change, it's our bug, and it should wake someone up.

**Board:**

| Failure | What happens |
|---|---|
| A search node dies | Other copies answer. The new one loads the snapshot in about 50 s and catches up |
| The changes topic is down | Search gets older; bookings stay correct; the outbox waits |
| A database shard fails over | Its hotels can't be booked for 1–2 minutes; search continues |
| A supplier is slow | Search shows its last prices with their age; an exact offer waits 2 s at most, then we suggest other rooms |
| A hotel's system is offline | Bookings wait in the outbox; after 10 minutes, we send an email or call |

**Decision:** Search failures cost freshness. Booking failures cost time. Neither may cost a wrong sale.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** I use strong consistency for the nights of one hotel and eventual consistency for search. If a hotel's shard can't confirm a write, we stop selling that hotel for a minute, and the rest continues. Each hotel has one home region that takes its bookings. Search nodes run in every region and read the same changes. If I lose a region, a few seconds of bookings may be missing. But the hotels have received most of them, so I can compare our list with theirs before I open sales again. Question 6 goes deeper into that.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Stock, prices, reservations | Synchronous standby in a second zone | 0 for a zone loss | 1–2 min per shard |
| The same data, region lost | Asynchronous copy in a second region | Seconds, then compared with the hotels' lists | 15–30 min |
| Search nodes | 3 copies, rebuilt from snapshot and topic | Not needed | About 1 min per node: 10 GB at 200 MB/s |
| Snapshots | Object storage in two regions | 1 hour, covered by the topic | None |

**Decision:** Stop selling one hotel rather than sell a room twice.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** The unit of stock is one night of one room type. Search reads a copy of all prices from memory and calculates each stay when it's asked. When a guest picks a room, we ask the owner for an exact, signed offer. Booking locks all nights in date order in one transaction and takes every night or none.

My three main decisions are to split the database by hotel, to keep all prices in memory instead of preparing results, and to give each number one owner: the hotel sets the total, and we count what's sold. The bottleneck is the updates from hotels. I handle it with two lanes, so closing a night is never stuck behind price changes.

The main trade-off is that search can be a few seconds old. So a small share of guests will see a room that has just gone. I measure that share, and I accept it, because checking the owner for 5,000 hotels on every search is impossible.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on suppliers, or on changing a booking?"

**Decision:** Close on the two speeds: search is fast, booking is certain.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: two guests, overlapping dates, one room left

**If asked:** "Lina wants the 10th to the 13th. Omar wants the 12th to the 14th. One room is left on the 12th. What happens?"

**Answer to speak:** They compete for one night only, the 12th. Both transactions lock their nights in date order. Say Lina is first. She locks the 10th, 11th and 12th. Omar starts with the 12th, so he waits. Lina adds one to `held` on her three nights and commits. Now the database gives Omar the lock, but first it checks the condition again with the new numbers. The 12th has no free room any more, so his query returns one night instead of two. We roll back, and the 13th stays untouched. Omar sees "the 12th is sold out" within a fraction of a second. Nobody was charged, and nobody waits forever.

**Deeper explanation:**

| Step | Lina: nights 10, 11, 12 | Omar: nights 12, 13 |
|---|---|---|
| 1 | Locks 10, 11, 12 | Asks for 12 and waits |
| 2 | `held + 1` on each, commits | |
| 3 | | Gets 12, checks again: 0 free, so the row is dropped; locks 13 |
| 4 | | 1 row instead of 2: `ROLLBACK`, answers `409` |

Without a fixed order, Lina could hold the 11th and wait for the 12th while another guest holds the 12th and waits for the 11th. The database would find that deadlock and cancel one of them. It's safe, but it wastes work exactly when we're busy.

**Trade-off and limits:** Omar waits for a few milliseconds here, while the ticket sale in question 2 fails at once. Waiting is right when conflicts are rare. I'd still set a limit of one second on the lock, so a stuck transaction can't block a popular hotel.

**Likely cross-question:** "Why not one lock per hotel?" It would be simpler, but two guests who want different months would block each other. Locking only the nights in question lets them book at the same time.

### Follow-up 2: the hotel's number and ours disagree

**If asked:** "The hotel's system says 'three rooms left' at the moment you sell one. Which number is right?"

**Answer to speak:** First I ask what the number means. The best contract is a total: "you may sell five rooms for this night". Then there's no conflict, because the hotel owns the total and we own what's sold. But many systems send "rooms left". That number may be older than our last booking, because the booking is still on its way to them. So every booking we send has an ID, and the hotel confirms it. When the hotel sends "three left", it also says which of our bookings are already included, up to which number. I add back only those. A booking it hasn't seen yet is still subtracted. Without that rule, each busy minute could give us one room that doesn't exist.

**Deeper explanation:** `total = rooms left + our bookings that this number already includes`. I can't use the order in which messages arrive. The hotel may calculate "three left", then confirm our next booking, and only then send the older number. So the number itself must say what it includes. If a hotel's system can't do that, I count only bookings that were confirmed at least a minute earlier.

| Time | Event | `total` | `held + sold` | Free |
|---|---|---|---|---|
| 10:00 | "3 left, including your bookings up to no. 2" | 3 + 2 = 5 | 2 | 3 |
| 10:01 | We sell one more; the hotel hasn't seen it | 5 | 3 | 2 |
| 10:01 | The hotel confirms no. 3, then an older "3 left, up to no. 2" arrives | 3 + 2 = 5 | 3 | 2, not 3 |
| 10:02 | "2 left, up to no. 3" | 2 + 3 = 5 | 3 | 2 |
| 10:06 | The hotel takes rooms back: "total 2" | 2 | 3 | 0, plus an alert |

The last line is why I don't use a database `CHECK` here, unlike in the ticket sale. A hotel may lower its number below what is sold. The update must be accepted, sales for that night stop, and a person talks to the hotel. The three existing bookings stay valid.

**Trade-off and limits:** If the hotel's confirmation is slow, we may show one room too few for a short time. I prefer losing that chance to selling a room twice.

**Likely cross-question:** "What if the hotel sells the last room itself in the same second?" Then two people can own one room, and no design on our side prevents it. The hotel should keep a small reserve for us, or we ask its system before we confirm. The contract decides which.

### Follow-up 3: the same hotel from three sources

**If asked:** "Hotel seven comes from its own system and from two suppliers. How do you show it, and how many rooms are left?"

**Answer to speak:** I show the hotel once, with the best offers from all sources, and I never add up the room counts. The three sources may be selling the same physical rooms. If each says "two left", the truth may be two, not six. To show the hotel once, I need to know that three records are the same hotel. I match them by known IDs first, then by address, position and name. When the match is doubtful, a person decides, because a wrong match sends a guest to the wrong building. Between equal offers, I take the lowest total. If the prices are the same, our own contract wins, because we can confirm that room in one step.

**Deeper explanation:** Hotels are easy to match compared with rooms.

| Level | How to match | When it's doubtful |
|---|---|---|
| Hotel | Shared ID, then less than 100 m apart with a similar name and phone | A person checks; until then, two separate hotels |
| Room | Same size, bed type and view | Keep them separate |
| Offer | Same meal, cancellation rule and taxes | Show both; never call one "cheaper" |

Keep the source on every offer. When a supplier often fails at booking, its offers move down, and support can see where a problem came from.

**Trade-off and limits:** Being careful means that some hotels appear twice for a while. That looks untidy, but a wrong merge is worse.

**Likely cross-question:** "Does the guest see the source?" Usually not by name. But the rules that follow from it must be visible: who charges the card, who changes the booking, and how cancelling works.

### Follow-up 4: the price changes between search and booking

**If asked:** "Search shows 12,000 baht, and the exact offer says 12,600. How do you handle it, and how do you make it rare?"

**Answer to speak:** I show the new price clearly and ask for a yes. We never charge a price that the guest hasn't seen. Once the signed offer exists, we keep that price for ten minutes, even if the hotel changes it. To make changes rare, I measure them for each source. For our own hotels, search is only seconds behind, so it hardly happens. Suppliers are the problem, because they limit our requests. The largest one has 100,000 hotels and allows a hundred requests a second. One request covers one hotel for one month, so asking for the whole year takes more than three hours. So I don't treat all hotels the same. Its 10,000 busiest hotels, for the next three months, take five minutes.

**Deeper explanation:** Spend the request budget where it helps most. Give each hotel and month a score: `views in the last hour × how often its price was wrong last time × age of our price`. Always refresh the highest score next. A price that was wrong at the offer step is corrected in search immediately, because that answer is also a fresh price.

| Source | Usual age in search | Target for "price changed" |
|---|---|---|
| Own hotels | Seconds | < 0.5% of offers |
| Supplier, busy hotels | Up to 15 min | < 3% |
| Supplier, other hotels | Up to 24 h | Shown as "price from yesterday" |

**Trade-off and limits:** Keeping a price for ten minutes can cost us money when a hotel raises it in between. Finance decides how large that difference may be. These targets are starting points, not known values.

**Likely cross-question:** "What if the supplier's price is lower at booking?" Then the guest pays the lower price. It's fair, it costs nothing, and hiding it would damage trust.

### Follow-up 5: the guest changes the dates

**If asked:** "A confirmed guest wants to move from the 10th–13th to the 11th–14th. How do you do it safely?"

**Answer to speak:** The guest must never lose the old booking before the new one is certain. So first I save the change as its own row, and only one change per booking can be open. Then I compare the two stays. The nights of the 11th and 12th stay. The 13th is new, and the 10th is no longer needed. I hold the 13th, in the same way as a new booking. If it's sold out, I say so, and nothing has changed. If it's free, I calculate the price difference and take the payment or prepare a refund. Then one transaction marks the 13th as sold, releases the 10th and updates the booking. Everything is on the hotel's shard, so there's no moment in which the guest has two bookings, or none.

**Deeper explanation:**

```text
1. one transaction: lock the reservation (must be CONFIRMED), save the change as OPEN, hold night 13
                                                        -- sold out: stop, the old booking is unchanged
2. charge the difference, or note a refund              -- payment fails: release 13, change FAILED
3. one transaction: change OPEN -> DONE (must change 1 row); 13 held -> sold; 10 sold - 1;
                    reservation check_in/check_out; outbox
4. tell the hotel: same reservation_id, new version

UNIQUE INDEX on reservation_change (reservation_id) WHERE state = 'OPEN'
```

The row for the change does two jobs. Two changes at the same moment can't both release the 10th, because the second one is refused. And if we crash after step 1, the timer finds the open change after 30 minutes and gives the 13th back. A cancellation locks the same reservation, so it waits for an open change or closes it first.

Cancelling has a clock problem. "Free until 8 January, 18:00" means the hotel's time. I store the moment itself, `2027-01-08T11:00:00Z` for Bangkok, and show it in the hotel's time with the city name. A guest in London would otherwise believe there are seven more hours.

**Trade-off and limits:** This works for our own rooms. For a supplier's hotel, changing the dates is often not possible. Then it's a new booking plus a cancellation, and I do the new one first. The guest should see any cancellation fee before we start.

**Likely cross-question:** "What if the guest changes the room type too?" The same steps, but with no shared nights. I hold all the new nights first, and release all the old ones at the end.

### Follow-up 6: ten times the searches

**If asked:** "Searches grow to 500 million a day. The number of hotels stays the same. What breaks first?"

**Answer to speak:** Not the database, because it follows the hotels, and there aren't more of them. Search needs ten times the CPU, about 580 cores at peak. But the memory per copy stays at 38 gigabytes, so I just add copies, more of them for busy cities. What breaks first is the suppliers' limit again. Exact offers grow from 290 to 2,900 a second. The largest supplier would get 290 of them, and it allows a hundred requests a second for everything. So I keep a supplier's exact answer for a minute and share it between guests who ask for the same stay. Then I talk to the partner team about higher limits.

**Deeper explanation:**

| Part | Today, peak | 10× searches | Change |
|---|---|---|---|
| Search CPU | 58 cores | 580 cores | From 12 to about 90 nodes at 40% use |
| Memory per copy | 38 GB | 38 GB | None |
| Updates from own hotels | 34,700 rows/s | 34,700 rows/s | None |
| Bookings | 58/s | 580/s | 36 a second per shard |
| Exact offers to suppliers | 116/s | 1,160/s | One-minute reuse, higher limits, more direct contracts |

If the hotels grew ten times instead, the answer would be different. Memory would be 380 GB per copy, and updates 347,000 rows a second. Then I'd split into more areas and about 160 shards.

**Trade-off and limits:** A reused answer can be up to a minute old when we sign it. We still keep our word for ten minutes, so sometimes we pay the difference ourselves, or the room is gone. I'd watch both numbers and shorten the minute if they rise.

**Likely cross-question:** "Would you use Elasticsearch for this?" For text, place names and filters like "pool", yes, it's a good fit. For the price of a stay, no. That number depends on the dates, so it must be calculated, and arrays in memory do that best.

## Sources and provenance

- **Prompt evidence:** the LeetCode report linked at the top was read on 29 November 2026 for this playbook's [source audit](../14-browser-source-audit.md#14-hotel-inventory-aggregation). It covers inventory lookup only. The reservation part of this answer goes beyond it. See the [evidence ledger](evidence.md#5-hotel-reservation-and-inventory-search).
- **Already in this playbook:** [the hotel aggregation walkthrough](../individual-solutions/round2/14-hotel-inventory-aggregation.md) and [the hotel part of the booking chapter](../07-round3-booking-and-flash-sales.md#part-d--hotel-inventory-availability). This answer keeps their size of 1 million hotels with 20 room-and-rate combinations, and their rule never to add up room counts from different sources. The walkthrough describes the industry messages for prices and counts in more detail.
- **Checked while writing (25 December 2026):** the PostgreSQL pages on [transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html), for checking a condition again after waiting for a lock, and on [`SELECT`](https://www.postgresql.org/docs/current/sql-select.html), for sorting rows before they are locked.
- **My own reasoning:** prices in memory, the signed offer, the two update lanes, the rule for "rooms left", the numbers and the follow-up answers. None of it describes Agoda's real system.
