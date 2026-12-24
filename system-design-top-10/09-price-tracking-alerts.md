# 9. Price tracking, comparison and alerts

> **Evidence: one Staff entry on a question site, round not stated.**
>
> - **Best match:** [Hello Interview, product price tracker](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda), Staff, late June 2026 by the site's own dating. The candidate left no note. The general text on the page asks for price history across shops, comparison and alerts.
> - **What it doesn't say:** the round, the city, or any number. See the [evidence ledger](evidence.md#9-price-tracking-and-alerts).
> - **Assumed here:** products in online shops, with hotels as follow-up 4; the limits of the shops, all numbers, and every product name.

**Prompt to practice:** Design a price tracker. It follows the price of a product in many shops, compares the shops, shows the history, and tells a user when the price falls to the amount she wants to pay.

**The answer in one line:** spend a limited number of checks where they matter, store only changes, and let each alert fire once per price fall.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | Where prices come from |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Checks, changes, alerts |
| 5 | 13–16 | 3 min | Core entities | Product, listing, price, alert |
| 6 | 16–20 | 4 min | APIs | Compare, history, alert |
| 7 | 20–24 | 4 min | Database | Changes, not checks |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | Where to check; one fall, one alert |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a wrong price |
| 11 | 42–46 | 4 min | Scaling | Busy products, busy days |
| 12 | 46–50 | 4 min | Caching, events, repeats | Late and double results |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 2,230 words to say, or 17 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 18 minutes. That leaves about 25 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** The most important question is where the prices come from. We don't own them. Some shops send a file, some have an API, and for some we read the public page. All of them limit how often we may ask. So our real limit isn't our servers, it's the shops. Second, what is a price? I'll compare what the buyer really pays: the item plus shipping and required fees, for the same product, in stock. I'll design for one country and one currency. For a second one, the country becomes part of the product's key. Third, how fast must an alert be? I'll assume some minutes after we've seen the new price. Buying isn't part of this. We send the user to the shop.

**Board:**

- In scope: collecting, matching products, comparison, history, alerts.
- Out of scope: buying, predicting future prices, reviews.
- Rule that must never break: we never ask a shop more often than it allows.

**Decision:** We show what we saw and when we saw it. We never claim that it's the price right now.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five. The first one is quiet work in the background, and it's most of the system. The second one is easy to say and hard to do: two shops use different names for the same camera. The next two are what users see. The last one is why they come back: one message at the right moment. But a wrong alert is worse than no alert. If we send people to a shop and the price isn't there, they don't trust the next message.

**Board:**

1. Check prices in many shops, popular products more often.
2. Recognize the same product in different shops.
3. Compare current offers by total price, and show how old each one is.
4. Show the price history, and the lowest price of a period.
5. Tell a user once when the price falls to her target.

**Decision:** Right is more important than fast. Before an unusual price creates alerts, we check it again.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** I give freshness by popularity, not one number for all. A product that thousands of people watch is checked every fifteen minutes. One that nobody has opened for a month can wait half a day. For alerts, I promise two things: they come soon, and they come once. For the pages, normal web targets are enough. And the history must be safe. If we lose the current prices, we collect them again in a day. If we lose last year's prices, nobody can give them back to us.

**Board:**

| Property | Target (assumed) |
|---|---|
| Freshness | Popular: 15 min, normal: 1 h, others: 12 h, if the shop allows it |
| Alert | 95% within 5 min after we saw the price; 15 min in the busiest hour |
| Messages for one price fall | One per alert |
| Wrong alerts | Less than 1 in 1,000 |
| Product page with comparison and chart | p95 ≤ 300 ms, 99.9% available |
| Requests to a shop | Never above its limit |
| History | Kept for years, no loss when a zone fails |

**Decision:** Current prices can be collected again. History can't, so I protect it more.

## 4. Capacity [08–13 min | 5 min]

**Say:** I'll assume ten million listings: two million products in about five shops each. If I check all of them every hour, that's 240 million checks a day, and the popular ones are still an hour old. So I use three groups. Half a million popular listings every fifteen minutes, three million every hour, and the rest twice a day. That's only 133 million checks, about 1,540 a second. This load is flat, because we decide when to check.

Most checks find nothing new. I'll assume that 3% show a different price. So I store four million changes a day instead of 133 million checks. A year of history is then 146 gigabytes, not five terabytes. That fits into a normal database.

The peak comes from alerts. On a big sales day, five million alerts may fire in one hour. That's 1,390 a second. It's the only part that I design for a peak.

**Board:** 2M products, 200 shops, 10M listings. 500,000 listings every 15 min, 3M every hour, 6.5M every 12 h. 3% of the checks show a new price, 10 times more on a sales day. 50 KB per answer. A check changes 1 row; a new price changes 4 more. 20M product pages a day, 10× peak, 30 KB each. 50M active alerts of 150 B; 2M fire on a normal day, 5M in the busiest hour, 3 rows each. 100 B per price change. Saved pages: 10 KB, 7 days.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Checks | 48M + 72M + 13M = 133M ÷ 86,400 | 1,540/s, flat | We control this load |
| Price changes | 133M × 3% ÷ 86,400 | 46/s; peak 460/s | Store only these |
| Row writes, prices | 1,540 + 460 × 4 | 3,380/s at peak | One main database is enough |
| Product pages (reads) | 20M ÷ 86,400 | 231/s; peak 2,310/s | Cache the charts |
| Alerts in the busiest hour | 5M ÷ 3,600 × 3 rows | 1,390/s; 4,170 rows/s | Fire them in blocks |
| History, changes only | 4M × 100 B × 365 | 146 GB a year; 440 GB with 3 copies | Keep it for years |
| History, every check | 133M × 100 B × 365 | 4.9 TB a year; 15 TB with 3 copies | 33 times more for nothing |
| Alerts | 50M × 150 B | 7.5 GB | One database |
| Saved pages | 4M × 10 KB × 7 | 280 GB | Object storage |
| Network in, out | 1,540 × 50 KB; 2,310 × 30 KB | 77 MB/s; 69 MB/s (0.6 Gbit/s each) | Not a problem |

**Decision:** Check by popularity, store by change. Only the alerts need room for a peak.

## 5. Core entities [13–16 min | 3 min]

**Say:** A product is the thing itself, for example a black camera with one lens. A listing is this product in one shop. This difference is important, because the price belongs to the listing, but users watch the product.

A price period is one row of the history. It says: from this time until that time, the total was 529. If a check finds the same price, I don't add a row. I only note when I last saw it. If a shop doesn't answer for a day, that's a period too, with "no data". Otherwise, a gap would look like a stable price.

An alert has a target and a state: armed or fired.

**Board:**

| Entity | Key | Notes |
|---|---|---|
| Product | `product_id` | Brand, model, variant, global product number |
| Listing | `listing_id` | One product in one shop; last price, last seen, next check |
| Price period | `listing_id, valid_from` | Total, stock, `valid_to`; or "no data" |
| Alert | `alert_id` | Product, target, `ARMED` or `FIRED`, number of falls |
| Message | `alert_id, fall_no` | One for each fall |

**Decision:** Users watch products. Shops have listings. The match between them decides whether an alert is true.

## 6. APIs [16–20 min | 4 min]

**Say:** The comparison returns every offer with its total and the time of our last check. So the page can say "seen eight minutes ago". The history returns one value per day, because no chart needs more. If a day has no data, it says so.

When somebody creates an alert, I first look at the current price. If it's already low enough, I tell her immediately and don't create an alert. That's the best moment for her, and it saves a message. The last call adds a new link. It answers at once and does the matching in the background.

**Board:**

```http
GET /v1/products/p_77/offers?ship_to=US
200 {"offers":[{"shop":"A","total_minor":52900,"currency":"USD","in_stock":true,
      "seen_at":"2027-01-03T08:00:00Z"}],"lowest_90_days_minor":47900}

GET /v1/products/p_77/history?from=2026-10-01
200 {"days":[{"day":"2026-11-27","lowest_minor":47900,"shop":"A"},
             {"day":"2026-11-28","no_data":true}]}

POST /v1/alerts                                    Idempotency-Key: al_3
{"product_id":"p_77","target_minor":48000,"currency":"USD","channel":"PUSH"}
201 {"alert_id":"a_901","state":"ARMED","best_now_minor":52900}
409 {"code":"ALREADY_THERE","best_now_minor":47900,"shop":"A"}

POST /v1/listings   {"url":"https://shop-a.example/item/123"}
202 {"listing_id":"l_5","status":"MATCHING"}
```

**Decision:** Every price in every answer has a time next to it.

## 7. Database [20–24 min | 4 min]

**Say:** One PostgreSQL database for prices and one for alerts. With 3,400 row writes a second, one main server and a standby can do this work. I don't split it today. But I decide now how I would split it: by product. Then all shops of one product stay together, and comparing them is local. The alerts use the same key.

The history is one table, with one part for each month. The index for the scheduler is on `next_check_at`. And there's one small index that makes alerts fast: product and target, only for armed alerts. For a new price, it finds all alerts at or above this price without reading the others.

**Board:**

```sql
product(product_id PK, brand, model, variant, global_no)     -- locked while we calculate its best price
listing(listing_id PK, product_id, shop_id, url, total_minor, currency, in_stock,
        seen_at, next_check_at, check_every, state)      -- index (shop_id, next_check_at), (product_id)
price_period(listing_id, valid_from, valid_to, total_minor, in_stock, page_ref,
        PRIMARY KEY (listing_id, valid_from))            -- one part per month
outbox(id PK, product_id, best_minor, listing_id, seen_at, published_at)     -- id: the event's number

alert(alert_id PK, user_id, product_id, target_minor, currency, state, fall_no, looked_at,
        UNIQUE (user_id, product_id))
        -- two small indexes on (product_id, target_minor): for 'ARMED', and for 'FIRED'
message(alert_id, fall_no, listing_id, price_minor, seen_at, state, PRIMARY KEY (alert_id, fall_no))
product_seen(product_id PK, last_event)          -- created with the first alert of a product
```

**Decision:** Two normal databases. I choose the key for splitting now, and I split later.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw three paths. The middle row collects prices. The scheduler finds listings that are due and puts them into the queue of their shop. Each shop has its own queue, so a slow shop never blocks another one. The collectors take one task at a time and stay below the shop's limit. They read the price and publish what they saw. The task contains the last known price. So if the new one is different, the collector also saves the page. We'll need that when something goes wrong.

The price worker asks three questions. Is this still the same product? Is the price plausible? Is it new? If it's new, one transaction closes the old period, opens a new one, and writes to the outbox if the best price of the product has changed. All results of one product go to the same worker, one after the other. Otherwise, two shops that change at the same moment could give us a wrong best price.

The bottom row sends alerts. The alert checker reads the changes and marks matching alerts as fired, together with one message for each. The sender takes the messages and gives them to an email or push provider.

The third path is at the top right. Users read offers and charts, and create alerts. That works even if the whole middle row stops. The prices only get older, and the page says so.

**Board:** diagram 1.

![Price tracker architecture: collecting, alerts and reading](diagrams/09-architecture.png)

[Editable SVG](diagrams/09-architecture.svg)

**Decision:** One queue per shop. One step between "we saw it" and "we believe it".

## 9. Deep dives [31–37 min | 6 min]

### A. Where to spend the checks (3 min)

**Say:** Take a shop that allows five requests a second. That's 432,000 a day, but we follow one million of its items. So every check is a small investment, and I ask what it brings. It brings more if many people watch the item and if its price changes often.

So each listing has its own interval. After a change, I cut it in half. After a check without a change, I make it 50% longer. The number of people who watch it sets the lower limit: 15 minutes for popular items, 12 hours for items without any watcher. The scheduler then fills the shop's queue, the most valuable checks first, and stops at the shop's limit.

For this shop, the 20,000 most popular items get ten checks a day. The others share the rest, and that's one check every four days. That's too old. More servers don't help here. A better contract does: one file per night with all prices costs one request.

**Board:** 432,000 − 20,000 × 10 = 232,000 checks for 980,000 items = one check every 4.2 days.

### B. One fall, one alert (3 min)

**Say:** When the best price of a product changes, the checker looks for armed alerts with a target at or above the new price. One transaction marks them as fired and writes the messages. The topic keeps the events of one product in order, and each one has a number. I save the last number that I finished for each product. An older or equal one is skipped. The state alone isn't enough: after 479, 529 and a repeated 479, the alert would be armed again and send a second message.

If a price moves between 479 and 481 all day, nobody wants ten messages. So a fired alert is armed again only when the price has gone 3% above the target.

There's one small gap. Maya sees 529 on the page. In this moment, the price falls to 479, and the checker runs. One second later, she saves her alert. It would sleep until the next change. So after saving, the API reads the price once more. If it's low enough now, it fires just this one alert. If the API dies before this second look, a small job does it a minute later.

**Board:**

```sql
-- the checker, one product at a time, 1,000 alerts per transaction; the event has number :n
SELECT last_event FROM product_seen WHERE product_id = 77 FOR UPDATE;   -- >= :n: a repeat, stop
WITH hit AS (SELECT alert_id FROM alert
              WHERE product_id = 77 AND state = 'ARMED' AND target_minor >= 47900
              LIMIT 1000 FOR UPDATE),
fired AS (UPDATE alert a SET state = 'FIRED', fall_no = fall_no + 1
            FROM hit WHERE a.alert_id = hit.alert_id
          RETURNING a.alert_id, a.fall_no)
INSERT INTO message (alert_id, fall_no, listing_id, price_minor, seen_at, state)
SELECT alert_id, fall_no, 5, 47900, :seen_at, 'NEW' FROM fired;
-- fewer than 1,000 rows: this was the last block, so in the same transaction
UPDATE product_seen SET last_event = :n WHERE product_id = 77;
-- armed again:  state = 'FIRED' AND best price > target_minor * 1.03
-- second look:  the same UPDATE and INSERT for one alert_id, without :n; then looked_at = now()
```

**Decision:** The alert's state and the number of the last event prevent double messages. The queue doesn't.

## 10. Critical flow [37–42 min | 5 min]

**Say:** Maya wants a camera for 480 dollars or less. The best price is 529. At ten o'clock, the collector asks shop A and sees 479, with free shipping. The price worker checks: same product, plausible, new. It saves the new period, and the best price of the product is now 479. The alert checker finds Maya's alert, because her target is at or above 479. It's armed, so it fires, with one message. A minute later, her phone says: "479 dollars at shop A, seen at ten o'clock".

Now the failure. Shop B has changed its page. Our parser takes the monthly rate, twenty dollars, for the price. That's 96% less than before. If we believed it, everyone who watches this camera would get a wrong alert. But the worker doesn't believe such a jump. It holds the price, sends nothing, and asks for a second check.

The second check says twenty again. If this were the only strange item, we'd believe it now, save it as a normal price, and send the alert two minutes late. But 300 other items of shop B have fallen in the same way. We stop shop B, show its last good prices with their age, and a person looks at a saved page. If it's a real sale, she releases the prices with one click. Here, it's our parser. A developer repairs it. Then we read the saved pages again and get the right price, 519. It isn't the best one, so nobody gets a message.

**Board:** diagram 2.

![A price fall with one alert, then a wrong price that is held back](diagrams/09-sequence.png)

[Editable SVG](diagrams/09-sequence.svg)

**Decision:** One strange price gets a second check. Three hundred from one shop get a person.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** Collecting grows with the shops' limits, so it stays flat. The hot spot is one famous product. Say a million people watch the same phone, and it falls by a hundred dollars. I mark the alerts in blocks of a thousand, but only as fast as we can send them, two blocks a second. That takes more than eight minutes, and other products in the same part of the topic must not wait so long. So products with more than 10,000 alerts go to their own worker.

The second hot spot is a sales day. Many prices change at midnight. Then I change the plan for the checks: popular products get all the capacity, and the quiet six million wait until the next day. Sending is the slowest part, so messages for the best discounts go first.

And I'd split the databases when one server reaches about half of its limit. The key is the product, so it's a planned move, not a redesign.

**Decision:** On a busy day, do less of the unimportant work. Don't do everything more slowly.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** I cache the offers for one minute and the chart for an hour, because old prices rarely change. If a price changes or is repaired, I delete both entries for this product. If that message gets lost, the offers are at most one minute old, and they show their time anyway.

Results can arrive late or in the wrong order. A collector may see 529 at 10:00 and get stuck, while another one sees 479 at 10:10 and is faster. So every result has the time when we saw it. An older result never replaces a newer one. It can only fill the history.

**Board:**

| Repeat or late message | What makes it harmless |
|---|---|
| The same check runs twice | Same price: only `seen_at` changes |
| An old result arrives late | `seen_at` is older, so the current price stays |
| Two price events of one product change places | They can't: one relay sends them in the order of their numbers, with the product as the key |
| A price event is read twice, even much later | Its number isn't higher than `last_event`, so it's skipped |
| The sender dies after sending | It sends again with the same key; a phone can replace the first message, but an email can arrive twice |
| A user creates the same alert twice | `UNIQUE (user_id, product_id)` |

I can promise one alert for one fall. I can't promise exactly one email, because the last step belongs to another company.

**Decision:** Compare times, not arrival order.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** Most failures here are quiet. Nothing crashes, but the data is old or wrong. So I'd watch the data, not only the servers. Five signals. The share of listings that are older than planned, for each shop. The share of pages from which we can't read a price, because that shows a broken parser before users do. The time from a new price to the alert. The share of users who tell us "the price was different". And the number of messages per user and day. If it grows, we're becoming spam.

**Board:**

| Failure | What happens |
|---|---|
| A shop doesn't answer | Its queue waits; prices show their age; after a day "no data" |
| A shop changes its page | Strange prices are held; the shop stops; saved pages are read again |
| The price database is down | Results wait in the topic; pages come from the cache for a minute, then they show an error |
| The alert checker is behind | Alerts are late; if one is older than 30 minutes, we check the price again before sending |
| The email provider is down | A second provider takes over; after 6 hours, we send only if the price is still low; if not, the alert is armed again |
| The scheduler dies | A second one continues; the plan is in the database |

**Decision:** An old message about an old price is worse than no message.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** I need strong consistency in one small place: an alert and its message are saved together. Everything else can be a few minutes late. The interesting part is which data matters most. Current prices look important, but we can collect them again. Old prices are gone forever if we lose them. So the history gets a copy in another region and a backup every night. After losing a region, some alerts of the last seconds may be sent twice. For this product, that's fine. In question 3, it wouldn't be.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Alerts and messages | Synchronous standby in a second zone, background copy in another region | 0 for a zone; seconds for a region | 1–2 min; 30 min |
| History | The same, plus a backup every night | 0 for a zone; seconds for a region | 1–2 min; 30 min |
| Current prices | With the history | Not needed: collect again | Popular ones in 15 min, all in a day |
| Saved pages | Object storage | Not needed | None |

**Decision:** Ask of each piece of data: can I get it again? That decides how much I pay to protect it.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** The shops limit us, so I spend the checks where people watch and prices move. Each shop has its own queue and its own limit. I store only changes, and a year of history fits into one normal database. Before we believe a strange price, we check it again. An alert is armed or fired, so one fall creates one message.

My three main decisions are checking by popularity, storing changes with the time we last saw them, and keeping the state in the alert. The bottleneck is outside: the number of requests a shop allows. A better contract helps more than a faster server.

The main trade-off is that a price can be some minutes or hours old. I accept it and show the age next to every price. And for strange prices, I accept a delay of a few minutes, because one wrong alert costs more trust than one late alert.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on matching products, or on tracking hotel prices?"

**Decision:** Close on trust: seen, checked, sent once.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: is it the same product?

**If asked:** "One shop says 'Camera X50 black with lens', another says 'X50 kit 18-45'. How do you know that it's the same product?"

**Answer to speak:** First, I look for a number that both shops share. Most products have a global number, the one under the barcode. If both shops give the same one, I'm done. If not, I compare the brand, the model, and the details that change the price: size, memory, color, and what's in the box. If all of that fits, it's a match. If something is missing, I don't guess. The listing becomes its own product, and for popular items, a person decides. I'm careful for a reason. A missing match means that we show one offer less. A wrong match means that everybody who watches the camera gets an alert for a camera without a lens.

**Deeper explanation:**

| Result of the comparison | What happens |
|---|---|
| Same global number, same condition (new or used) | Match |
| Brand, model and all important details are equal | Match, and a sample is checked by people |
| Similar name, one detail unknown | No match; a task for a person if more than 100 people watch it |
| Different size, set or condition | Another variant, shown separately |

A match can be wrong, so it must be easy to undo. The history belongs to the listing, not to the product. Moving a listing to another product is one transaction. It locks both products, moves the listing, calculates the best price of both again, and writes a price event for each. Without these events, somebody who waits for this product would never hear that a cheap offer has joined it.

**Trade-off and limits:** Being strict means that small shops without good data appear less often. We can show them which field is missing. Many will add it, because they want the visitors.

**Likely cross-question:** "Would you use a language model for this?" As a helper, yes. It can read messy titles and suggest a match. But for popular products, the suggestion must agree on model and size, or a person decides.

### Follow-up 2: a million people wait for one phone

**If asked:** "One million users watch the same phone, and the price falls at midnight. What happens in the next ten minutes?"

**Answer to speak:** The event is one message, but the work is a million rows. I mark the alerts in blocks of a thousand, so no transaction is long. And I mark only as fast as we can send. If the push provider takes 2,000 messages a second, that's two blocks a second. Faster would only fill a queue and overload the database. So the last user hears about it after more than eight minutes. That raises a question of fairness, and a practical one: is the offer still there? A shop may have only 500 phones for this price. So before each block, I look at the current price. If it has gone up or the phone is sold out, I stop. The other alerts were never touched, so they're still armed.

**Deeper explanation:**

| Step | Calculation | Result |
|---|---|---|
| Until the last push message | 1M ÷ 2,000 a second | 500 s |
| Row writes during that time | 2,000 × 3 | 6,000/s for this one product |
| If I marked all of them in 50 seconds | 20,000 × 3 | 60,000/s: too much for one database |
| Email for those without the app | 100,000 at 1,000 a second | 100 s, in parallel |

There's a second wave. If 10% of these people open the link within a minute, that's 1,700 page views a second for one product. The answer is the same for all, so it comes from the cache. Only one request goes to the database when the entry is missing, and the others wait for it.

If I want to be fair, I send in the order in which the alerts were created, and I say so in the help page.

**Trade-off and limits:** Checking again before each block costs some milliseconds and saves many disappointed users. But between our last check and the click, the phone can still be sold out.

**Likely cross-question:** "Why not send all of them at the same time?" The provider has a limit, and so does the shop. A million visitors in one second could bring down its page, and then nobody gets the phone.

### Follow-up 3: a shop without an API

**If asked:** "The largest shop has no API, and it doesn't like robots. How do you get its prices?"

**Answer to speak:** I'd ask first. Many shops want our visitors, so they give a file or a partner program. That's better for both sides: one request instead of a million, and correct data. If there's no agreement, I look at what the shop publishes. The robots file says which pages automatic visitors should leave alone, and we follow it. But it isn't a permission. What we may collect and show is a question for the lawyers. And one thing is clear for me: if a shop blocks us, we don't trick it. No fake browsers, no changing addresses. Then this shop simply isn't in our comparison, and we say that openly.

**Deeper explanation:** The standard for this file is RFC 9309. Three details matter for the collector:

- The rules are a request to robots, not an access permission. The text says so directly.
- A stored copy of the file shouldn't be used for more than 24 hours.
- If the file can't be read because of a server error, the robot must act as if everything were forbidden.

Our collector also says who it is, with a contact address. It slows down when answers get slower, and it stops after several errors.

**Trade-off and limits:** Without the largest shop, our comparison is weaker. That's a business problem, and a contract solves it. A technical trick would only hide it until the shop's lawyers write to us.

**Likely cross-question:** "Could your users' browsers collect the prices?" Some trackers do that with a browser extension. I'd be very careful: only with clear permission, only the price and the product, and never anything about the person.

### Follow-up 4: the same for hotels

**If asked:** "Now track hotel prices instead of cameras. What changes?"

**Answer to speak:** A camera has one price today. A hotel has a different price for every arrival day and every length of stay. With a million hotels, 365 days and stays of up to 30 nights, that's about eleven billion prices, before we even look at rooms and meals. Nobody can check all of them. So I turn it around. I only track what somebody watches: this hotel, these dates, two adults. If a hundred people watch the same stay, it's one check. Then I must compare equal things: the same room, breakfast or not, and the same cancellation rule. And an alert has a natural end. After the arrival day, I delete it.

**Deeper explanation:**

| | Camera | Hotel stay |
|---|---|---|
| What is watched | A product | Hotel, dates, guests, room type, conditions |
| How many exist | 10 million listings | Billions; only the watched ones are tracked |
| Checks | By popularity | 1M watched stays, every 6 hours: 46 a second |
| History | Years | Until the stay; then only averages for the season |
| Late in time | The price stays valid | Rooms can be sold out, so "available" matters more |

For hotels that we sell ourselves, I don't check at all. The changes topic from question 5 tells us about every new price. So the alert checker listens to it. Asking is only for prices that belong to others.

**Trade-off and limits:** We have no history for stays that nobody has watched. So for a new alert, the chart is empty at first. I can show the average of similar dates instead, clearly marked as an estimate.

**Likely cross-question:** "Prices can depend on the user's country. What do you show?" The price for the user's own country, because that's the one she'll pay. So the country becomes part of what is watched.

### Follow-up 5: the lowest price in 90 days

**If asked:** "The page says 'lowest price in 90 days'. You only store changes. How do you calculate that correctly?"

**Answer to speak:** The trap is a price that started before the period. Say the camera cost 450 dollars from August until the middle of October, and 529 since then. Today is the 25th of December. The 90 days begin on the 26th of September. If I only read the changes inside this period, I find 529, and the page says "lowest price: 529". That's wrong, because it was 450 on the first day of the period. So each row has a start and an end, and I look for all rows that overlap with the period. For speed, a job calculates the lowest price for each product and day at night. The page reads 90 small rows and adds today. I count whole days, so the page says "since 26 September".

**Deeper explanation:**

```sql
SELECT min(total_minor) FROM price_period
 WHERE listing_id = 5 AND in_stock
   AND coalesce(valid_to, 'infinity') > current_date - 90;   -- from midnight, 26 September
```

Two more details:

- A period with "no data" isn't a price. If a shop was silent for a week, the text should say "lowest price that we saw".
- If somebody repairs a wrong price from last month, the daily rows of that month must be calculated again. So the job can run for any past day.

**Trade-off and limits:** The nightly table is another copy that can be wrong. Once a week, I compare it with the periods for a sample of products.

**Likely cross-question:** "Can you tell the user if now is a good time to buy?" I can say facts: "this is 5% above the lowest price of the last year". A forecast is a different promise. If it's wrong, the user loses money because of us.

### Follow-up 6: "I clicked, and the price was different"

**If asked:** "Users complain that the price in the shop was higher than in the alert. How do you find the reason?"

**Answer to speak:** I start with one real case. The message contains the listing, the price and the time when we saw it. The history row points to the saved page. So I can see exactly what our collector saw. Then there are four usual reasons. The price changed again before the click. We read the page wrong. The shop shows different prices to different people, for example by country or with a login. Or the offer was for another color. Each one has a different fix, so I first count which one is most common. For the user, I'd add a button: "the price was different". It costs one click and gives us the best quality signal we can get.

**Deeper explanation:**

| Reason | How to see it | Fix |
|---|---|---|
| Changed after our check | The saved page shows the lower price; the next check shows the higher one | Check again just before sending, for popular products |
| Read wrong | The saved page shows another number | Repair the parser, read the saved pages again |
| Depends on country or login | A check from the user's country gives another price | Track per country; ignore prices that need a login |
| Another variant | The saved page has several prices | Better matching, follow-up 1 |

If more than 2% of the clicks for one shop report a different price, its alerts wait for a second check automatically.

**Trade-off and limits:** A second check before every alert makes them one or two minutes later and uses requests that other items need. So I'd do it only for shops with a bad rate and for expensive products.

**Likely cross-question:** "What do you tell the user?" The truth: "We saw 479 at 10:00. At 10:20, it was 529 again." People accept that prices move. They don't accept that we're silent about it.

## Sources and provenance

- **Prompt evidence:** the page linked at the top was read on 23 December 2026. It shows a level and an approximate month, and no note from the candidate. See the [evidence ledger](evidence.md#9-price-tracking-and-alerts).
- **Already in this playbook:** [the older answer on price tracking](../individual-solutions/round2/07-price-tracking-comparison.md) and [Part D of the pricing chapter](../04-round2-pricing-and-tracking.md#part-d--price-tracking-and-comparison). This answer keeps their ten million listings, the two alert states, and the rule that a price must rise again before an alert is armed. They check every listing once an hour, which gives 240 million checks a day. Here, popularity decides, and only changes are stored.
- **Books:** Alex Xu, *System Design Interview*, Volume 1, chapter 10, also says that a notification can't be delivered exactly once, and removes repeats by an event ID.
- **Checked while writing (25 December 2026):** [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309), the standard for robots files, for the three rules in follow-up 3.
- **My own reasoning:** the value of a check, stopping a shop after many strange prices, the second look after saving an alert, the number of the last event, the numbers and the follow-up answers. None of it describes Agoda's real system.
