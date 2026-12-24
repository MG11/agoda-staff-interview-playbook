# 6. Several data centers: replication and failover

> **Evidence: weak. One third-party guide, no first-hand report.**
>
> - **Best match:** [TechPrep's guide to the Agoda architecture round](https://www.techprep.app/companies/agoda/rounds/architecture), read on 23 December 2026. One line groups three topics: failover between data centers, global replication, and a user in the US who opens a property in India. The guide claims three reports for the group.
> - **What it doesn't say:** a level, a date, a city, or where the reports are. See the [evidence ledger](evidence.md#6-multi-region-failover-and-replication).
> - **Why it's still in the ten:** it tests the skills a Staff round looks for, and the recovery tables in questions 1 to 5 depend on it.
> - **Assumed here:** three regions, their distances and shares of the traffic, all targets, and every product name.

**Prompt to practice:** Our hotel platform runs in several data centers around the world. A user in the US opens a hotel in India and books it. Make that fast and correct. Then a whole data center fails. What happens?

**The answer in one line:** every region can show every hotel from its own copy, but only one region at a time may book a given hotel, and that right moves in a safe order when the region fails.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | Speed, survival or law |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Reads, bookings, spare servers |
| 5 | 13–16 | 3 min | Core entities | Shard, home, lease, epoch |
| 6 | 16–20 | 4 min | APIs | Read, book, move |
| 7 | 20–24 | 4 min | Database | A tiny directory, normal shards |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | One home at a time; far copies |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with Asia cut off |
| 11 | 42–46 | 4 min | Scaling | Spare capacity, catching up |
| 12 | 46–50 | 4 min | Caching, events, repeats | Versions after a move |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 2,450 words to say, or 19 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 20 minutes. That leaves about 21 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** "Several data centers" can mean three different wishes, so I'd ask which one matters most. Is it speed for users who are far away? Is it surviving the loss of a data center? Or is it a law about where data may live? I'll design for the first two and keep the third as an extension. Next, what may stop, and for how long? I'll assume that pages must always work, that booking may pause for up to half an hour in a real disaster, and that selling one room twice is never fine. One definition: a zone is one building, and a region is a group of zones close together. Losing a zone should be boring. Losing a region is today's problem.

**Board:**

- In scope: where data lives, how it's copied, how traffic moves, how a region is replaced, and how it comes back.
- Out of scope: how search and booking work inside one region (question 5), and payments (question 3).
- Rule that must never break: at any moment, at most one region may change the rooms of a hotel.

**Decision:** I design for losing one region at a time. Surviving two at once costs much more, and I'd ask before I pay for it.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** Five requirements. The first two are the user in the US. The third one is easy to forget: after she books, she must see her booking, even if the nearest copy hasn't got it yet. The fourth is the disaster. The fifth is the one I care about most. Moving a hotel's home must be a normal function that we use every week, not a script that somebody wrote two years ago for an emergency. If it's normal, it works when we need it.

**Board:**

1. Open and search any hotel from any region, at local speed.
2. Get an exact offer for any hotel, and book it, from any region.
3. See your own booking right after you made it.
4. If a region fails, pages continue, and booking returns for all of its hotels.
5. Move the home of a group of hotels on purpose, for repairs, for a test, or back after a failure.

**Decision:** Failover is a feature with an API and a regular use. It isn't an emergency script.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** I won't give one number for the whole system, because pages and bookings need different things. Pages can be a few seconds old, and they can move to another region automatically. If that was a false alarm, nobody is hurt. Bookings need one owner, so moving them is slower and a person decides. A quick check of the numbers: 99.9% allows 43 minutes a month, so one lost region with a pause of thirty minutes still fits. For pages, 99.99% allows about four minutes, so they must move within three.

**Board:**

| Property | Target (assumed) |
|---|---|
| Open or search a hotel | p95 ≤ 300 ms in every region, 99.99% available |
| Book, home nearby | p95 ≤ 1 s without the bank's time, 99.9% available |
| Book, home far away | The same plus one trip: ≤ 1.3 s |
| Copies in other regions | 99% of changes arrive within 5 s |
| One region lost | Pages back in 3 min, bookings in 30 min |
| Changes lost | 0 when a zone fails; normally up to 30 s when a region fails, and then repaired |
| Two regions confirm bookings for one hotel at the same time | Never |

**Decision:** Pages move by themselves. Bookings move when a person says so.

## 4. Capacity [08–13 min | 5 min]

**Say:** I'll use the hotel platform from question 5 and add hotel pages: four for every search. That gives 28,900 reads a second at peak, and only 58 bookings. So reads must be answered locally, and bookings can afford a trip around the world. About a third of them need it.

Then I look at copying. Hotels change 35,000 rows a second at peak. With 300 bytes each and three streams between regions, that's only 31 megabytes a second. The line isn't the problem. The distance is. If every commit in Asia waited for Europe, it would take 170 milliseconds more, and the same night could be booked only about six times a second. So I copy in the background, and I accept that some seconds can be missing. Let me count them: thirty seconds of Asia's bookings is 870 at peak. That's a list we can repair, but it isn't zero.

One row in the table costs the most money: the spare servers.

**Board:** From question 5: 50M searches and 500,000 bookings a day, 3,470 changed rows/s on average, 10× peak, 803 GB per database copy after a year. New: 4 hotel pages of 50 KB per search. 300 B per changed row between regions. Traffic: Asia 50%, Europe 30%, US 20%. 30% of bookings and exact offers are for a hotel with its home in another region. A region that catches up applies 100,000 rows/s. Round trips: US–Asia 230 ms, Asia–Europe 170 ms, Europe–US 90 ms.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Reads | 250M ÷ 86,400 | 2,890/s; peak 28,900/s | Answer from a local copy |
| Bookings (writes) | 500,000 ÷ 86,400 | 5.8/s; peak 58/s, 17/s of them to another region | Send them to the home |
| Exact offers | 2.5M ÷ 86,400 | 29/s; peak 290/s, 87/s of them to another region | The same way as bookings |
| Hotel changes (writes) | 3,470 rows/s × 300 B × 3 streams | 3.1 MB/s; peak 31 MB/s (0.25 Gbit/s) | The line is cheap |
| Waiting for a far copy | 1 ÷ 0.17 s | About 6 bookings/s for one night | Copy in the background |
| Bookings missing if Asia is lost | 58 × 50% × 30 s | 87 on average, 870 at peak | We need a repair list |
| One hour without the line | 34,700 × 3,600 × 300 B | Up to 125M rows, 37 GB | Keep a day of changes |
| Servers installed | Asia 65% + Europe 60% + US 40% | 165% of the peak; 200% with two regions | Three regions, not two |
| Storage | 803 GB × 3 copies; texts 1M × 100 KB in each region | 2.4 TB; 100 GB each | Copy everything everywhere |
| To the users | (23,100 × 50 KB) + (5,790 × 20 KB) | 1.3 GB/s (10 Gbit/s) for all regions | Photos come from a CDN |

**Decision:** Copy all hotels to all regions, send every booking to the hotel's home, and pay for 65% spare servers.

## 5. Core entities [13–16 min | 3 min]

**Say:** I don't move single hotels. I move shards. We have sixteen of them, and each one has a home region and a standby region. For a hotel, I choose the home where most of its bookings and price changes come from. For hotel nine in Mumbai, that's Asia.

Two small ideas keep us safe. The lease is a permission with an end time: "Asia may write to shard four until 10:00:30". The epoch is a number that grows with every move. Asia has epoch twelve, and if Europe takes over, it gets thirteen. Then everybody can see that a message with twelve is old.

**Board:**

| Entity | Key | Notes |
|---|---|---|
| Shard | `shard_id` | Home, standby, epoch; Asia has 8 shards, Europe 5, the US 3 |
| Hotel | `hotel_id → shard_id` | 1M rows, about 30 MB, in memory in every region |
| Lease | `shard_id, epoch` | 30 s long, renewed every 10 s |
| Change | `shard_id, epoch, position` | The full state of some nights, never "minus one" |
| Copy position | `region, shard_id, table` | Everything up to this change is applied in this table |

**Decision:** The shard is the unit of failure and of movement. Sixteen things are easy to move and easy to practice with.

## 6. APIs [16–20 min | 4 min]

**Say:** Four calls. Reading a hotel returns how old the data is. The client can also send the version it has already seen, and I'll use that for "my own booking" later. Booking looks the same as in one region. The new answer is "this hotel is moving", with a time to try again. Between our own services, each forwarded booking carries the epoch. If the receiver isn't the home any more, it refuses and names the new home. The last call moves a home. It names the epoch that the operator has seen. So if two people press the button, only one of them wins.

**Board:**

```http
GET /v1/hotels/h_9?check_in=2027-01-10&check_out=2027-01-13        Min-Version: s4:12:88124
200 {"hotel_id":"h_9","from_total_minor":1200000,"currency":"INR",
     "as_of":"2027-01-03T08:00:01Z","served_by":"us"}

POST /v1/reservations                                              Idempotency-Key: r_51
{"offer":"<signed token>","guest":{"name":"..."},"card_token":"tok_9"}
202 {"reservation_id":"rs4_k7f2","status":"PROCESSING","version":"s4:12:88124"}
503 {"code":"HOTEL_MOVING","retry_after_s":60}                     -- pages still work

POST /internal/shards/4/reservations                               Home-Epoch: 12
409 {"code":"NOT_HOME","home":"europe","epoch":13}

POST /admin/shards/4/moves
{"to":"europe","mode":"FAILOVER","expected_epoch":12,"reason":"INC-204"}
202 {"move_id":"mv_31","state":"WAITING_FOR_LEASE_END"}
```

**Decision:** The client never needs to know where a hotel's home is. Only our own servers do.

## 7. Database [20–24 min | 4 min]

**Say:** I use two kinds of storage. The rooms and bookings stay in PostgreSQL, sixteen shards, exactly as in question 5. Each shard has a main copy, a second copy in another zone that confirms every commit, and a third copy in another region that follows in the background.

The home directory is different. It must survive the loss of a region, and it must never give two answers. So it's a small store where the majority decides, for example etcd, with five voters: two in Europe, two in the US and one in Asia. If any region disappears, at least three votes remain. A vote across oceans takes a quarter of a second. That's fine, because this store has only sixteen rows and is asked for a new lease about twice a second.

**Board:**

```sql
-- home directory: majority store, 5 voters in 3 regions, 16 rows
shard_home(shard_id PK, home_region, standby_region, epoch,
           starts_after,                       -- last position taken over from the old epoch
           state, lease_until)                 -- state: OPEN, CLOSING, REPAIRING

-- in every region
hotel_shard(hotel_id PK, shard_id)             -- in memory, changes rarely
copy_position(shard_id, table_name, epoch, position,          -- everything up to here is applied
              PRIMARY KEY (shard_id, table_name))

-- in the PostgreSQL of each shard, next to the tables of question 5
shard_lease(shard_id PK, epoch, valid_until)
```

**Decision:** Pay for a vote across regions only for sixteen tiny rows, never for each booking.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw three paths. The first is reading. The traveler reaches the nearest healthy region, the US. This region has the prices and texts of all hotels, so her page never crosses an ocean. The copies are filled by the changes topic. Asia saves a change in its database, the outbox sends it to the topic, and every region reads it.

The second path is booking. The booking API in the US asks the home directory where hotel nine lives, and remembers the answer for five seconds. It forwards the booking to Asia over a connection that's always open, because opening a new one would take several trips. Asia's booking service does one normal transaction, if its lease is valid. A second zone confirms it. Europe gets it a few seconds later.

The third path moves a home. The lease keeper in Asia asks the directory every ten seconds: "May we go on for thirty seconds more?" It writes the end time into Asia's own database. If the permission runs out, that database refuses every change to rooms, whoever sends it.

Outside probes test each region from three places. They really open a page and make a test booking. For pages, the global routing reacts to that by itself. For bookings, the failover control shows a person what it sees. When she says yes, it does the steps in a fixed order: close the old lease, promote the copy in Europe, repair, and only then write the new home.

**Board:** diagram 1.

![Architecture with a US region, the home region in Asia and a standby in Europe](diagrams/06-architecture.png)

[Editable SVG](diagrams/06-architecture.svg)

**Decision:** The directory gives the right to write. The database enforces it. The network never has to deliver a "stop" message.

## 9. Deep dives [31–37 min | 6 min]

### A. One home at a time (3 min)

**Say:** The dangerous moment isn't when Asia is dead. It's when we believe that Asia is dead, and it's still selling. We can't tell it to stop, because the network is exactly what's broken. So Asia must stop by itself.

That's the job of the lease. The keeper starts counting thirty seconds from before it asked. The directory counts from when it answered, so Asia's time always ends first. A trigger in the database checks the lease before every change, so no program can forget it. And the booking service looks at it once more after the commit, before it says "confirmed". This second look matters. A commit can hang, for example when the second zone doesn't answer, and no time limit stops it. So the rule is: no guest hears "confirmed" after the lease has ended. The other side waits for the full thirty seconds plus five more, because two clocks never run at exactly the same speed. Only then does it open Europe.

The lease also limits the damage. A region that is cut off can sell for about twenty seconds more, and Europe won't know about those bookings. With a lease of ten minutes, it would be ten minutes of bookings.

**Board:**

```text
lease keeper, every 10 s:
  t0 = the database's clock, read BEFORE asking the directory
  "yes"             -> valid_until = t0 + 30 s
  "no" or no answer -> change nothing; the lease runs out by itself

database, before every change of rooms (a trigger; only the repair tool is exempt):
  less than 10 s left   -> error NOT_HOME

booking service, after COMMIT:
  valid_until still in the future  -> "confirmed"
  already over                     -> no confirmation; the same key works at the new home
```

Clocks may run a little fast or slow, but they must not jump back. If the database's clock and the keeper's own steady clock disagree, the keeper ends the lease at once.

### B. What a far copy may answer (3 min)

**Say:** The US copy is usually less than five seconds behind. For a page, that's fine. For the exact offer, it isn't, because we promise that price for ten minutes. So the offer comes from the home, and it costs one trip of 230 milliseconds.

The interesting case is the guest's own booking. She books and opens "my trips". The list is empty, because the US copy hasn't got her booking yet. So she books again. To prevent that, each booking answer carries a version: shard, epoch and position. The app sends it with the next read. If the table behind "my trips" in the US has applied everything up to that version, it answers. If it hasn't, the API gets this one booking from the home and adds it to the list.

**Board:**

| Question | Who answers | Why |
|---|---|---|
| Texts, reviews, prices in search | The local copy | Some seconds old, and we show from when |
| Exact price and free rooms | The home | We keep this promise for 10 minutes |
| Book, change, cancel | The home | One writer |
| "My trips" just after booking | The local copy if it has everything up to `s4:12:88124`, otherwise the home | Nobody should book twice out of fear |

**Decision:** Time limits protect us when the network is silent. Versions protect the user when a copy is late.

## 10. Critical flow [37–42 min | 5 min]

**Say:** A traveler in the US opens hotel nine in Mumbai. The page comes from the US copy. She chooses a room, and Asia calculates the exact offer. Now she books. The US region knows that Asia is the home, with epoch twelve, and forwards the booking. Asia checks its lease, holds the nights in one transaction and answers. For her, booking took about 230 milliseconds longer than for a guest in Asia.

Now the failure. At ten o'clock, Asia is cut off. Its lease keeper gets no answer, and by 10:00:20 Asia's database refuses bookings by itself. Pages work everywhere, and travelers in Asia reach Europe within three minutes. For Asian hotels, the button says "try again in a few minutes".

At 10:06, the people on call decide to move. The directory gives no more leases for epoch twelve, and we wait thirty-five seconds. Then we promote the copy in Europe. It's still closed, because the lease that was copied with it is over. That's good, because up to thirty seconds of bookings may be missing there, and a room could look free when it isn't. Only the repair tool may write now. It takes everything since 9:45, that's fifteen minutes before the last copied change, and compares it with the payment providers and the hotels. Every payment carries the reservation ID, the room type and the nights, so a missing booking can be written again. We also ask the hotels to send their last changes again. In the same ten minutes, each moved shard gets a second copy in another zone of Europe. At 10:18, the directory names Europe as the home, with epoch thirteen, and people can book again.

When Asia returns, epoch twelve is over. Its database stays closed until we rebuild it.

**Board:** diagram 2.

![Booking across regions, then failover from Asia to Europe](diagrams/06-sequence.png)

[Editable SVG](diagrams/06-sequence.svg)

**Decision:** Close, wait, promote, repair, open. Every shortcut in this order can sell a room twice.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** The bottleneck is spare capacity. If we lose Asia, half of the world's traffic arrives in Europe and the US within minutes. Europe goes from 30% to 60%. I can't start new servers at that moment, because every other company in that region is trying the same. So these servers must already run. And Europe must keep enough copies of Bangkok in memory for Asia's guests too. With three regions, I install 165% of the peak. With two, it would be 200%.

If it's still too much, I switch off the extras in a fixed order: recommendations first, then price calendars, then large photos. Search and booking come last.

The second limit is catching up. After one hour without a line at peak, up to 125 million changes wait. A region can apply 100,000 a second while 35,000 new ones arrive, so it needs about half an hour. Closed nights go first and prices later, in two lanes as in question 5.

**Board:**

| Region | Normal day | Asia lost | Europe lost | US lost | Must be installed |
|---|---|---|---|---|---|
| Asia | 50% | | 65% | 50% | 65% |
| Europe | 30% | 60% | | 50% | 60% |
| US | 20% | 40% | 35% | | 40% |

**Decision:** Pay for servers that wait. During a disaster, they are the only ones you can get.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** I don't need a cache between regions, because each region already has everything. All prices take 38 gigabytes in memory and all texts about 100 on disk. If I loaded hotels only when somebody asks, the first visitor would wait for a trip around the world, and the copy would be empty exactly when Asia is gone.

A move creates a special problem with versions. Say Asia's last change for one night had number 58. It reached the US, but not the database in Europe. After the move, Europe makes its own number 58, with different content. If the US compares only the numbers, it ignores Europe's change, and the page stays wrong. So the epoch comes first: 58 from epoch thirteen beats 58 from epoch twelve.

There's a second trap. Asia's very last changes may have reached the US, but never Europe. Europe can't send these nights again, because it doesn't know about them. So the directory also says where epoch thirteen starts, for example after position 88,116. The US looks into its own copy of the topic for everything from epoch twelve after this position, and reads those nights again from Europe.

**Board:**

| Repeat or late message | What makes it harmless |
|---|---|
| The guest tries again after the move | The reservation ID is calculated from the guest and the key, so the hotel and the payment provider see the same ID again |
| A booking is forwarded to the old home | `NOT_HOME`, and the API asks the directory again |
| A late change from the old home | Its epoch is lower, so it's ignored |
| A region shows a change that the new home never got | It reads again every night from the old epoch after `starts_after` |
| The same change arrives twice | Same epoch, same number: ignored |
| Two people start the same move | `expected_epoch` is right only once |

**Decision:** Compare the epoch first and the number second.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** Most of this table is about machines. But the most likely way to lose all regions together is our own work: a bad release, a wrong setting, an expired certificate. More regions don't help against that. So every change goes to one region first, stays there for an hour, and then goes to the next one. A setting is also a change.

I'd watch five signals. How far each copy is behind, for each shard and region. Above thirty seconds, that's an alarm, because then my number for lost bookings isn't true any more. How much time the leases have left when they're renewed. The share of the load that each region would have if its biggest neighbor failed. The number of hotels whose rows differ between two copies, from a nightly check. And the number of days since we last moved a shard on purpose. If that number grows, our plan is getting old.

**Board:**

| Failure | What happens |
|---|---|
| One zone | The second zone takes over in 1–2 min, automatically, nothing lost |
| The line between the US and Asia only | Bookings go through Europe: 260 ms instead of 230 |
| A whole region | Pages move in 3 min, bookings in 15–30 min |
| The directory has no majority | No new leases, so all bookings stop after about 20 s; pages continue |
| The outside probes are wrong | Pages move without harm; bookings don't move, because a person checks |
| A bad release | It's in one region only; we send the traffic away and go back |

**Decision:** Regions protect us from fire and broken cables. Slow releases protect us from ourselves.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** For the rooms of one hotel, I choose consistency. If Asia can't prove that it's still the home, it stops booking, even for guests next door. For pages, I choose availability. The thirty seconds have two parts. If the region dies at once, we miss what wasn't copied yet, normally less than five seconds. If it's only cut off, it goes on selling until its lease ends. And I'm honest about the limit: a lost booking that neither the hotel nor the payment provider knows can't be repaired, so its room could be sold again. If the business can't accept that, we save a small receipt in a second region before we confirm.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Hotel pages and search | Complete in every region | Nothing the traveler notices | 1–3 min, automatic |
| Rooms and bookings, zone lost | A second zone confirms each commit | 0 | 1–2 min, automatic |
| Rooms and bookings, region lost | Background copy in another region | Up to 30 s, then repaired | 15–30 min, a person decides |
| Orders and payments (questions 3 and 4) | The same pattern | Seconds, filled from the providers | 15–30 min |
| Home directory | 5 voters in 3 regions | 0 | Seconds |

**Decision:** The recovery time of a booking is mostly the time for one decision and one comparison, not for the technology.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** Every region has a full copy of all hotels, so a user in the US opens a hotel in India at local speed. Each hotel has one home region, and all bookings go there. That costs 230 milliseconds, and two regions never sell the same room at the same time.

My three main decisions are one home for each shard, a lease that ends by itself, and a fixed order for failover: close, wait, promote, repair, open. The bottleneck is spare capacity. I need 165% of the peak, and these servers have to run before the disaster.

The main trade-off is that up to thirty seconds of bookings can be missing after we lose a region. I accept that and repair them from payments and hotels, because waiting for another continent on every price change would slow down everyone, every day.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on losing zero bookings, or on moving back after the failure?"

**Decision:** Close on the rule: many copies to read, one place to write.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: why not book in every region?

**If asked:** "Both regions are healthy. Why can't the US region take the booking for Mumbai by itself and copy it later?"

**Answer to speak:** Because copying it later can't take back a promise. Say one room is left. A guest in New York books it in the US region. In the same second, a guest in Delhi books it in Asia. Both get a confirmation. When the copies meet, the database can choose a winner, for example the later one. But the other guest already has an email, and maybe a flight. So for rooms, somebody must decide before we answer, and that's the home. For other data, I'd happily let every region write. Two reviews or two favorites can both be kept. So my test is simple: if two changes meet later, can we keep both, and is everyone still happy?

**Deeper explanation:**

| Option | What it costs | Where I'd use it |
|---|---|---|
| One home for each hotel | Far guests wait 230 ms more | Rooms: the default |
| A fixed share for each region | One region can be sold out while another still has rooms | Large amounts, such as 40,000 tickets for one concert |
| A vote between regions for every booking | 90–170 ms more for everyone, also for guests nearby | Few writes, nothing may be lost |
| Write anywhere, combine later | Conflicts that somebody must solve | Reviews, favorites, page views |

Some databases do the last option for you. DynamoDB global tables, for example, use "last writer wins" in their default mode. For a room, that means a confirmed booking disappears without an error.

**Trade-off and limits:** With one home, a guest's booking depends on two regions: hers and the hotel's. That's the price for one clear answer about each room.

**Likely cross-question:** "Would a counter that merges automatically work, like a CRDT?" It would add up both sales correctly, and the result would be minus one. It counts well, but it can't say no.

### Follow-up 2: not one booking may be lost

**If asked:** "The business says: even if the region burns down, not one confirmed booking may be lost. What do you change?"

**Answer to speak:** I'd pay for it only where it matters. Most of our writes are price changes, up to 35,000 rows a second, and hotels can send those again. Bookings are only 58 a second. So before we tell a guest "confirmed", we save a small receipt in a second region and wait for the answer. From Asia to Europe, that's 170 milliseconds more, on a step that already takes a second. No guest will notice. Price changes keep the fast background copy. The harder question is what we do when Europe doesn't answer. Then we ask the US to store the receipt. Only if both are silent do we stop confirming, and in that case, Asia is probably the one that's cut off.

**Deeper explanation:** The receipt has everything that we need to write the booking again: the reservation ID, the hotel, the room type, the nights, the number of rooms, the state, the guest's reference, the payment ID, the price, the currency and the cancellation rule. That's about 400 bytes.

```text
1. Asia: commit, and look at the lease again     -- as before
2. Asia -> Europe: save the receipt, wait        -- about 170 ms; no answer in 1 s: try the US
3. answer the guest: "confirmed"
```

If we crash between 1 and 3, the guest has no answer, and her next try with the same key finds the booking. After a failover, the repair tool starts fifteen minutes before the last copied change, not fifteen minutes before now. It reads all receipts since then from both other regions and adds each booking that Europe's copy doesn't have. Then the repair doesn't depend on the hotels or the payment provider any more. Cancellations need a receipt too. Otherwise, a cancelled booking comes back to life.

**Trade-off and limits:** "Zero" means that no confirmed booking disappears. It doesn't mean that every price is up to date. And confirming now needs two regions to be healthy, so it's a little less available.

**Likely cross-question:** "Why not make the whole database copy wait?" Then 35,000 price changes a second would wait for Europe too, every lock would be held 170 milliseconds longer, and a slow line would stop all hotels in Asia.

### Follow-up 3: everything is alive, but the network is cut

**If asked:** "No region is down. Asia just can't reach the other two. What does each side do?"

**Answer to speak:** Each side has to act without knowing about the other. Asia has one of five votes, so it can't renew its leases. After about twenty seconds, it stops booking, even for guests next door. That sounds hard. But from outside, nobody can see whether Asia is cut off or gone, and Europe may be about to take over. Its pages continue, with prices that get older. On the other side, Europe and the US still have a majority, so their own hotels are sold as usual. For Asia's hotels, we wait a few minutes, because most cuts are short. If it lasts, we move the homes. And if only the line between the US and Asia is broken, nobody stops, because Europe can reach both.

**Deeper explanation:**

| What is cut | Votes on each side | Who can sell |
|---|---|---|
| Asia from both others | 1 and 4 | Europe's and the US's hotels; Asia's wait for the move |
| Europe from both others | 2 and 3 | Asia's and the US's hotels; Europe's wait |
| US from Asia only | All 5, if the network can go through Europe | All hotels |
| Everyone from everyone | 1, 2 and 2 | Nobody, until one line is back |

How the database enforces the end of a lease:

```sql
-- in the property database, before every INSERT, UPDATE or DELETE on the room tables
CREATE FUNCTION need_lease() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF current_user <> 'repair' AND NOT EXISTS (
     SELECT 1 FROM shard_lease WHERE valid_until > clock_timestamp() + interval '10 seconds')
  THEN RAISE EXCEPTION 'NOT_HOME'; END IF;
  RETURN NULL;
END $$;           -- used by one trigger per table: BEFORE ... FOR EACH STATEMENT
-- transaction_timeout = '5s' ends slow transactions early, but it doesn't limit the COMMIT itself
```

Two more rules make this safe. The booking service checks the lease again after the commit, before it confirms. And when the second zone takes over inside Asia, the new main copy starts without a lease and asks for a new one, because its clock may be different.

**Trade-off and limits:** A cut of five minutes delays about 870 of Asia's bookings on an average day, and 8,700 at peak. Some guests won't come back. I'd show the business this number. They may prefer a longer lease with more bookings to repair.

**Likely cross-question:** "Why exactly thirty seconds?" It's a balance. Shorter, and each small network problem stops the sales. Longer, and a region that's cut off sells more rooms that the new home doesn't know about.

### Follow-up 4: Asia comes back

**If asked:** "Two hours later, Asia is healthy again. How do you move home?"

**Answer to speak:** Slowly, and never automatically. The first job isn't even the way back. Since the failover, the moved shards have no safe copy in another region, so I start a new one in the US at once. Then I look at Asia. Its database still has the last bookings that never reached Europe. I save those first and compare them with Europe. After that, I throw away the old state and rebuild Asia as a copy of Europe. When it has caught up, I move one small shard back, in a quiet hour. This move is planned, so it loses nothing, and bookings pause for less than a minute. If that shard is fine for an hour, the others follow.

**Deeper explanation:** One shard is about 50 GB, so copying it at 100 MB/s takes eight or nine minutes, and Asia's eight shards take a bit more than an hour.

```text
planned move of shard 4, Europe -> Asia
1. Europe ends its own lease: the trigger refuses every new change
2. Europe waits until no change is running any more, then notes the last position
                                        -- LOCK TABLE ... IN SHARE MODE waits for all of them
3. Asia applies everything up to this position                  -- a few seconds
4. directory: home = Asia, epoch 14, standby = Europe           -- no 35 s wait needed
5. forwarded bookings get NOT_HOME, ask the directory, and go to Asia
```

Step 2 is easy to forget. A change that started before step 1 can still commit after it, and Asia would never hear about it. The failover can't do steps 2 and 3, because the old home doesn't answer. That's the whole difference between losing seconds and losing nothing.

**Trade-off and limits:** Until we move back, guests in Asia wait 170 milliseconds more for each booking. That's a small price, so there's no reason to hurry on the same night.

**Likely cross-question:** "What if a booking exists only in Asia, and Europe has sold the same room?" Then two guests have a confirmation. A person calls the hotel, finds an equal or better room, and we pay the difference. The comparison finds this today, not at check-in.

### Follow-up 5: how do you know that it works?

**If asked:** "Every company has a failover plan. How do you know that yours works?"

**Answer to speak:** Only by using it. A plan that we have never used is a guess. So each week, we move one shard to its standby region and back, during working hours, with people watching. Every three months, we send all traffic away from one region for some hours. Each time, we measure how long it took until bookings worked, and how many changes were missing. We also learn what we forgot. The login service, the secrets or even the chat of the on-call team may live in the region that we just switched off. It's much better to find that on a calm Tuesday than in the night of a real failure.

**Deeper explanation:**

| What usually goes wrong | How the exercise finds it |
|---|---|
| Not enough servers in the other region | Send Asia's traffic to Europe and the US at the daily peak |
| A hidden dependency | Block every connection to Asia during the test |
| A copy that is silently different | Compare counts and checksums for each hotel every night |
| Only one person knows the steps | Another person leads each time |

I set the stop rule before we start: if more than 1% of the bookings fail for two minutes, we go back.

**Trade-off and limits:** Moving one shard pauses its bookings for up to a minute. That's about 20 bookings on average, or 220 at peak, and most guests just try again. I accept that small, planned cost to avoid a large, unplanned one.

**Likely cross-question:** "What if the business doesn't allow such tests?" I'd start with the smallest shard in the quietest hour and publish the result. After three boring weeks, the next step is easier to agree on.

### Follow-up 6: personal data must stay in one country

**If asked:** "A country requires that its guests' personal data stays inside the country. What changes in your design?"

**Answer to speak:** First, I'd ask the legal team two things: exactly which data, and is a copy abroad forbidden, or does it only need permission? I shouldn't guess a law. In the design, I'd separate two kinds of data. A hotel, its rooms and its prices aren't personal, so they're copied everywhere as before. The guest's name, phone number and passport go into a separate store that lives only in that country. The booking contains just a reference. So the US region can show "hotel nine, three nights", but it has to ask that country for the name. One more effect: the backup must stay inside too. So I need two data centers in that country, not one.

**Deeper explanation:**

| Data | Where it may live | If that country is unreachable |
|---|---|---|
| Hotels, rooms, prices | Everywhere | No effect |
| Booking: IDs, nights, amount, guest reference | Home and standby region | It can be served |
| Name, phone, passport | Two data centers in the country | Shown as "not available now"; the hotel already has the guest list |

In practice, the database is the easy part. Personal data usually escapes through log files, support tools, exports and test systems. So the reference is the only thing that these may contain. It also makes deleting simple: we delete one row, and all references elsewhere mean nothing.

**Trade-off and limits:** Such a store needs its own servers and its own on-call plan for one country. Support tools get slower, and some reports aren't possible any more.

**Likely cross-question:** "Isn't it enough to encrypt the data and keep the key in the country?" Technically, nobody outside could read it. Whether the rule accepts that is a question for the lawyers, not for me.

## Sources and provenance

- **Prompt evidence:** the guide linked at the top is a third-party summary, and its counts can't be checked. See the [evidence ledger](evidence.md#6-multi-region-failover-and-replication).
- **Already in this playbook:** [the chapter on the key-value store and architecture review](../09-round3-kv-and-architecture-review.md) covers quorums between regions, and [the architecture comparison](../individual-solutions/round3/07-compare-architectures.md) names the home region as a pattern. The numbers for hotels, searches and changes come from [question 5](05-hotel-reservation-search.md).
- **Books:** Alex Xu, *System Design Interview*, Volume 1, chapter 1, names three problems for several data centers: sending traffic to the right one, keeping data in sync, and testing in every place. This answer covers all three.
- **Checked while writing (25 December 2026):** AWS on [disaster recovery with Aurora Global Database](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-global-database-disaster-recovery.html) says that a failover usually loses seconds, that stopping the old writer is only a best effort, and that commits can be blocked when every copy is too far behind; AWS on [DynamoDB global tables](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/V2globaltables_HowItWorks.html) describes "last writer wins"; PostgreSQL added [`transaction_timeout`](https://www.postgresql.org/docs/release/17.0/) in version 17. I also tried the rules on a PostgreSQL 17 server: the trigger refuses every writer without a lease, the time limit doesn't stop a commit that waits for the second zone, and the table lock waits for changes that are still running.
- **My own reasoning:** the lease with a check before and after each change, the epoch before the version number, the five steps of the failover, the receipt, the numbers and the follow-up answers. None of it describes Agoda's real system.
