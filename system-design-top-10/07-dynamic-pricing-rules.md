# 7. Dynamic pricing rules

> **Evidence: one Staff entry on a question site, round not stated.**
>
> - **Best match:** [Hello Interview, pricing system](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda), Staff, mid-July 2026 by the site's own dating. The candidate left no note. The general text on the page asks for configurable prices, discounts, tiers and calculation in real time.
> - **Related:** [flight pricing system](https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda), Staff, mid-August 2026. It's about giving prices to outside companies, with fairness and limits. Follow-up 6 covers it.
> - **What they don't say:** the round, the city, or any number. See the [evidence ledger](evidence.md#7-dynamic-pricing-rules).
> - **Assumed here:** that it's about hotel prices, the order of the steps, all numbers, and every product name.

**Prompt to practice:** Design a pricing system in which business teams can change the rules at any time: markups, discounts, tiers, and prices that follow demand. Every price is calculated in real time, when a guest searches and when a guest books.

**The answer in one line:** rules are data with a version, tested before use and loaded into memory, and one fixed calculation turns the same facts and the same version into the same price every time.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | Who writes rules, who owns the price |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | From 20 seconds to 4 milliseconds |
| 5 | 13–16 | 3 min | Core entities | Rule, rule set, facts, price |
| 6 | 16–20 | 4 min | APIs | Rule, price, rollout |
| 7 | 20–24 | 4 min | Database | Small database, files, log |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | One fixed order; the speed |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a bad combination |
| 11 | 42–46 | 4 min | Scaling | More rules, more markets |
| 12 | 46–50 | 4 min | Caching, events, repeats | Why prices aren't cached |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 2,370 words to say, or 18 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 17 minutes. That leaves about 25 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** "Dynamic pricing" can mean two systems. One finds the best price, often with a model. The other applies rules that people have written: markups, discounts, tiers. I'll build the second one, and a demand level from the first can be one of its inputs. Next, who writes the rules? I'll assume about a hundred people in the business teams, not developers. So mistakes will happen, and the system must survive them. Then, who owns the price? The hotel gives us its price, and we may change it within limits from the contract. And when do we calculate? Always live: in search, on the hotel page and for the exact offer.

**Board:**

- In scope: writing, testing and starting rules, and calculating a price with an explanation.
- Out of scope: the model that estimates demand, taxes, payment, and how rooms are counted (question 5).
- Rule that must never break: whatever the rules say, no price leaves the limits of the contract.

**Decision:** Rules are data that people edit. The engine is code that developers test. I never mix the two.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** Five requirements. The first three describe the rules. The fourth is the calculation, and it includes the explanation. When a guest or a hotel asks "why this price?", support must be able to answer in one minute. The fifth is what makes the first one safe. If anybody can change prices in minutes, we also need a way to test a change, to start it with few guests, and to take it back.

**Board:**

1. Create, change, plan and end a rule without a software release.
2. Conditions: market, hotel, chain, area, dates, number of nights, member level, demand, coupon.
3. Actions: a percentage, a fixed amount, tiers by number of nights, a lowest and a highest price.
4. Calculate a price immediately, and list every step that led to it.
5. Test a change on old traffic, start with 1% of the guests, and go back within a minute.

**Decision:** The explanation is part of the result. A price that nobody can explain is a bug.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** The most important property isn't speed. It's that the price is repeatable: the same facts and the same version always give the same amount, to the last satang. Otherwise the guest sees one price in search and another at booking, and we can't explain either. Speed comes second, and it's about search, because one search needs thousands of prices. And the tool for editing rules may be down for an hour. Selling can't.

**Board:**

| Property | Target (assumed) |
|---|---|
| Same facts, same version | Exactly the same price, always |
| Work for one search | ≤ 5 ms of CPU for all its prices |
| One exact offer | ≤ 1 ms for the calculation, no network call |
| A new rule | Live everywhere 1 minute after its last test step |
| A bad rule in a test | Noticed within 3 minutes, gone everywhere 1 minute later |
| Rule tools are down | Prices continue with the last good version |
| Limits of the contract | 0 prices outside them |
| Explanation | For a booking, as long as the booking; for other offers, 90 days |

**Decision:** First correct and repeatable, then fast. The editing tools may fail; the calculation may not.

## 4. Capacity [08–13 min | 5 min]

**Say:** I'll use the hotel platform from questions 5 and 6. At peak, that's 5,790 searches and 23,150 hotel pages a second. But requests per second aren't the interesting number. The interesting number is the work inside one search.

A search in a big city looks at 5,000 hotels with twenty room and rate combinations each. That's 100,000 prices. In the largest market, 4,000 rules are active. If I check every rule for every price, one search needs twenty seconds of CPU. That's impossible. With an index, a price needs only thirty rules, and the search takes 200 milliseconds. Still too slow. Then I stop early: most hotels can't get into the first twenty results, so I don't calculate them. About 2,000 prices remain, and that takes four milliseconds. I'll explain both tricks in the deep dive.

Now all searches together need 23 CPU cores at peak. That's so little that the engine can run inside the search nodes. And it should, because one network call takes longer than 200 prices.

**Board:** From questions 5 and 6: 50M searches, 200M hotel pages and 2.5M exact offers a day, 10× peak, 5,000 hotels per search, 20 combinations per hotel. New: 10,000 active rules of 1 KB, 4,000 of them in the largest market, 500 changes a day. Checking one rule: 50 ns. With an index, 30 rules per price; one price: 2 µs. The log keeps every exact offer and 0.1% of the 5 billion shown prices, 1 KB each. 200 machines calculate prices.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Searches and pages (reads) | 250M ÷ 86,400 | 2,890/s; peak 28,900/s | Each needs many prices |
| One search, simple way | 100,000 prices × 4,000 × 50 ns | 20 s of CPU | Impossible |
| With an index | 100,000 × 2 µs | 200 ms | Not enough |
| With an early stop | 2,000 × 2 µs | 4 ms | Good |
| All searches at peak | 5,790 × 4 ms | 23 cores | Runs inside the search nodes |
| All hotel pages at peak | 23,150 × 20 × 2 µs | 1 core | No extra machines |
| Rule changes (writes) | 500 ÷ 86,400 | 1 every 3 minutes | One small database |
| Rules in memory | 10,000 × 1 KB, with an index about 2× | 20 MB | Every machine holds all rules |
| Sending a new version | 4 MB × 200 machines in 30 s | 27 MB/s (0.2 Gbit/s) | Send whole files, not differences |
| Price log (writes) | (2.5M + 5M) ÷ 86,400 | 87 rows/s; peak 870/s | A separate store |
| Price log (size) | 7.5M × 1 KB × 90 days × 3 copies | 7.5 GB a day; 2 TB | Drop days after 90 |

**Decision:** The engine is a library, not a service. The rules go to the prices, not the other way around.

## 5. Core entities [13–16 min | 3 min]

**Say:** A rule has conditions, one action, a group and a priority. If a person changes it, it gets a new revision, and the old one stays. All active rules of one market together are a rule set, and a rule set has a version. It never changes. It also names the version of the calculation, because the code is part of the result too. So "Thailand, version 41" means the same thing today and in a year. Each market has its own rule set, so a mistake for Thailand can't touch Japan.

The facts are everything a rule may ask about. The time of the request is one of them, because rules start and end. The engine never looks at its own clock. The list is short and approved. That keeps out things that must not influence a price, such as a guest's name.

**Board:**

| Entity | Key | Notes |
|---|---|---|
| Rule | `rule_id, revision` | Conditions, one action, group, priority, start and end |
| Rule set | `market, version` | All rules at one moment, and the version of the calculation; never changed |
| Facts | Per request | Time of the request, hotel, chain, area, nights, dates, demand level, member level, coupon |
| Price | Per request | Total, version, and the list of steps |
| Rollout | `market` | Stable version, test version, share of guests |

**Decision:** I version the whole set, not single rules, because a price depends on how the rules work together.

## 6. APIs [16–20 min | 4 min]

**Say:** The first call creates a rule as a draft. Conditions are data: a fact, an operator and a value. If another rule in the same group has the same priority and could match the same guest, we refuse the draft and name the other rule. So there's never a doubt about which one wins.

The second one isn't a network call. It's the function inside the library. It gets the facts and the version, and it returns the total with every step. The third call starts a version with a share of the guests and says when to stop. The last one goes back. It only changes a pointer, so it's fast.

**Board:**

```http
POST /v1/rules
{"name":"Gold member","market":"TH","group":"MEMBER","priority":100,
 "valid_from":"2027-01-01T00:00:00+07:00","valid_to":"2027-04-01T00:00:00+07:00",
 "if":[{"fact":"member","op":"=","value":"GOLD"},{"fact":"nights","op":">=","value":2}],
 "then":{"type":"PERCENT","basis_points":-1000}}
201 {"rule_id":"r_87","revision":1,"state":"DRAFT"}
409 {"code":"OVERLAP","with":"r_64","reason":"same group, same priority"}

price(rule_set="TH:41", base=1200000, lowest=1000000, currency="THB",
      facts={"at":"2027-01-03T08:02:00Z","hotel":"h_7","chain":"c_3","nights":3,
             "demand":82,"member":"GOLD","coupon":"NEW500"})
-> {"total":1084000, "rule_set":"TH:41",
    "steps":[["r_210","High demand",+60000],["r_87","Gold member",-126000],["r_555","NEW500",-50000]]}

POST /v1/markets/TH/rollout          {"version":42,"percent":1,"seen_rev":17,"stop_if":"far from the test"}
PUT  /v1/markets/TH/active-version   {"version":41,"seen_rev":18}
```

**Decision:** Amounts are whole numbers in the smallest unit. Percentages are whole basis points. No decimals anywhere.

## 7. Database [20–24 min | 4 min]

**Say:** The rules live in PostgreSQL. It's a tiny database, so I don't split it. Every change is a new row, with the author, the approver and the reason. The database itself makes sure that nobody approves their own rule.

A rule set is a file in object storage. Its name contains the market and the version, and we store its hash. Files are perfect here: they never change, they can be copied everywhere, and an old version is just an old file. I keep it as long as a booking may need it.

The price log is large and simple. Nobody updates it, and we read it by day, or by offer. So it goes into a column store, split by day and market, and I drop whole days after ninety.

**Board:**

```sql
rule(rule_id, revision, market, rule_group, priority, valid_from, valid_to,
     body JSONB, state, author, approver, reason,
     PRIMARY KEY (rule_id, revision), CHECK (approver <> author))   -- index (market, state)
rule_set(market, version, calc_version, parent_version, changed_rules, file_name, file_hash, created_at,
     PRIMARY KEY (market, version))
rollout(market PK, stable_version, test_version, test_percent, rev)

-- column store, one partition per day and market
price_log(day, market, offer_id, version, inputs, steps, total_minor, shown_or_offer, at)
          -- inputs: the hotel's price, the lowest price, the currency and all facts
```

**Decision:** A small database for decisions, files for the machines, a log for questions. Each does one job.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw three paths. The top one is a price. A guest asks for a hotel. For a search, the hotel's price and the lowest allowed price are already in the memory of the search node, as in question 5. For an exact offer, we read them fresh from the property database. Then we call the engine, a library in the same process. It has the rule set and the demand levels in memory, so it doesn't ask anybody. The price and its steps go to the log afterwards. The signed offer carries the version and all inputs, and the booking keeps them. So a booking can always explain its price, even if the log has lost a line.

The bottom path is a new rule. The author saves a draft. The compiler checks it, adds it to the current set, and writes a new file, version 42. Nobody uses it yet. The simulator takes last week's requests from the log, calculates them again with version 42, and reports: how many prices change, who pays more, who pays less, and how often the lowest price is reached. The approver reads this report. If she says yes, the rollout control starts with 1% of the guests in that market.

The machines load the new file next to the old one, check the hash and a few test prices, and then switch a pointer. A search that has already started finishes with the old version.

The third path is demand. A job counts searches and bookings for each area and night, and sends a level from 0 to 100 every five minutes. For the engine, that's just one more fact.

Every minute, each engine reports its prices for each version to the rollout control. If version 42 behaves differently from the test, the control goes back by itself. And a machine may use a test version only while it hears from the control. After one minute of silence, it goes back to version 41.

**Board:** diagram 1.

![Pricing architecture: calculating a price, changing a rule, demand](diagrams/07-architecture.png)

[Editable SVG](diagrams/07-architecture.svg)

**Decision:** If everything at the bottom of the picture is down, guests still get correct prices.

## 9. Deep dives [31–37 min | 6 min]

### A. One fixed order (3 min)

**Say:** Take 12,000 baht, a 10% discount and a coupon for 500. If the coupon comes last, the guest pays one amount. If it comes first, she pays fifty baht more in this example. Both are "correct". So the order can't depend on who wrote a rule first, or on what the database returns. It's part of the design, and every market has the same one.

First demand, then discounts, then the coupon, then the limits. Within a group, for example "member", only the rule with the highest priority counts. Rules from different groups are applied one after the other, in a fixed order. At the end come the limits: never more than 30% below the hotel's price, and never below the contract. After each percentage, I round to the smallest unit, always in the same way.

Tiers are another trap. "10% off from seven nights" can mean every night, or only the nights after the sixth. For ten nights at 1,000 baht, that's 9,000 or 9,600. So the rule must say which one, and the form shows an example before saving.

**Board:**

| Step | Rule | Baht |
|---|---|---|
| 1. Start | The hotel's price for 3 nights | 12,000 |
| 2. Demand | Level 82: +5% | 12,600 |
| 3. Discounts, one per group | Gold member: −10% | 11,340 |
| 4. Coupon | NEW500: −500 | 10,840 (coupon first: 10,890) |
| 5. Limits | At most 30% below the hotel's price (8,400), and the contract says at least 10,000 | 10,840 |

### B. From 20 seconds to 4 milliseconds (3 min)

**Say:** The first trick is an index. Most rules name a hotel, a chain or an area. So the compiler makes lists: rules by hotel, by chain, by area, and a short list for everyone. For one hotel, I pick its lists and get about thirty rules out of 4,000.

The second trick uses the 30% limit. The search sorts by price. I start with the hotels that have the lowest price before the rules. After some hundred hotels, I have twenty good results. Now I look at the next hotel. If its price minus 30% is still higher than my twentieth result, it can't win, and neither can any hotel after it. So I stop. Inside a hotel, I do the same with its twenty combinations: the cheapest first, and stop when the next one can't win. I'll assume that a tenth of the hotels and four combinations in each are left. That's 2,000 prices instead of 100,000. If she sorts by rating, it's even easier: I only calculate the twenty hotels on the page.

**Board:** 3,000 hotel rules → 3 for this hotel; 800 chain rules → 4; 180 area rules → 3; 20 rules for everyone → 20. Together 30.

**Decision:** The 30% limit protects our margin, and it also makes the search fast.

## 10. Critical flow [37–42 min | 5 min]

**Say:** A gold member asks for three nights in hotel seven. The engine takes version 41 and calculates: 12,000, plus 5% for demand, minus 10% for the member, minus the coupon. She gets a signed offer for 10,840 baht. The offer contains the version, and it's valid for ten minutes.

Meanwhile, the business team wants 15% off for chain three, which owns this hotel. The author saves the rule, the compiler builds version 42, and the simulator runs last week's traffic. It predicts that 1% of the chain's prices will reach the lowest allowed price. That's fine, so a second person approves, and 1% of the guests get version 42.

Now the failure. The coupon only started today, so last week's traffic didn't contain it. With the new rule and the coupon together, the price would be 9,139. The contract says at least 10,000, so the guest pays 10,000, and we never sell below the contract. But 40% of the chain's prices are now at the limit, and the test predicted 1%. After three minutes, the rollout control stops version 42, and one minute later everyone has version 41 again. The author gets a message with the reason.

A few guests still have an offer from version 42. We keep it. It's our mistake, not theirs, and it's only for ten minutes.

**Board:** diagram 2.

![Price calculation, a new rule version, and an automatic stop](diagrams/07-sequence.png)

[Editable SVG](diagrams/07-sequence.svg)

**Decision:** Don't ask "does it look good?". Ask "does it behave as the test predicted?". A machine can check that in three minutes.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** More guests are easy. The engine has no shared state, so it grows with the search nodes. More rules are easy too, if they name a hotel or a chain. With ten times as many of those, one price needs about 120 rules instead of thirty, and that's three times the CPU: about 75 cores.

The real hot spot is the short list "for everyone". These rules are checked for every price. Twenty of them are already most of my thirty, and two hundred would make each search about five times slower. So I limit the list to fifty per market, and the form asks the author to be more specific.

The second limit is people. 500 changes a day is a lot, but only one version per market can be in a test at a time. Otherwise, nobody knows which change caused a problem. A test takes about 30 minutes, so a market can have 48 a day. The largest market has perhaps 200 changes a day, so I put changes that touch different hotels into one version. If this version is stopped, I test them one by one.

**Decision:** Limit the rules that apply to everyone. Group small changes, but test only one version at a time.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** Should I cache prices? No. A price depends on the hotel, the dates, the member level, the coupon and the demand, so the same question rarely comes twice. And a call to a shared cache takes about 500 microseconds, while the calculation takes two. The cache would be slower, and it could be wrong. What I keep in memory is the input: the rule set and the demand levels.

One guest must stay on one version. So I don't use chance for each request. I calculate a number from the guest's ID or session, and it decides between version 41 and 42. Search, hotel page and offer all calculate the same number, so she stays on one version. The price can still change between two pages, if the demand or the hotel's own price changes. Then the page shows the new price and asks for a yes. Only the signed offer fixes the amount.

**Board:**

| Repeat or lost message | What makes it harmless |
|---|---|
| "New version" arrives twice, or an old one arrives late | Its `rev` isn't higher than the one the machine has, so it's ignored |
| "New version" is lost | Every machine asks for the current version every 30 s |
| The compiler runs twice | Same rules, same file, same hash |
| Two people change the rollout together | `seen_rev` is right only once |
| The automatic stop for 42 comes after somebody has started 43 | It also names the `rev` that it measured, so nothing happens |
| The guest books twice with one offer | The idempotency key from question 5 |

**Decision:** Cache the inputs, never the prices.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** The typical failure here isn't a crash. Everything runs, and the prices are wrong. So most of my signals are about money. I'd watch five. The average change of the price, for each version and market. The share of prices that reach a limit, because that's the best alarm for bad combinations. The share of machines on each version, because a machine that is stuck on an old one gives different prices. The time from approval to "live everywhere". And for a sample, I calculate the logged price again and compare. If the two amounts differ, the engine isn't repeatable, and somebody must look today.

**Board:**

| Failure | What happens |
|---|---|
| The rules database or the tools are down | Nobody can change rules; prices continue |
| A file is damaged | The hash or a test price is wrong; the machine keeps the old version and reports it |
| A new machine can't load any version | It doesn't take traffic; the others continue |
| The demand job stops | After 30 minutes, the level counts as normal, so nobody pays extra for old data |
| A bad rule or combination | The limits hold, the test share stops, back within a minute |
| A machine can't reach the rollout control | A test version ends there after 1 minute; the stable version continues |
| The price log is slow | The machine keeps lines for some minutes, then drops samples, never offers |

**Decision:** The limits protect us in the first second, the rollout control after three minutes, and the report before all of that.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** For the rules, I want consistency: one list of versions and one clear active version per market. For calculating, I want availability: a machine continues with its stable version, even if it can't reach anybody. For up to a minute, two machines can have different versions. I accept that, because the signed offer fixes the price before the guest pays.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Rules, approvals, rollouts | Synchronous standby in a second zone, background copy in another region | 0 for a zone; seconds for a region | 1–2 min; 15–30 min. Prices continue |
| Rule set files | Object storage in two regions, and in the memory of every machine | None needed: can be built again | None |
| Price log | 3 copies; a booking has its own copy of the inputs | Minutes, but nothing for bookings | Hours |
| Demand levels | Memory | None needed | 5 min: the next calculation |

**Decision:** An hour without new rules is acceptable. A minute without prices isn't.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** Business teams write rules as data. A compiler turns all rules of one market into one file with a version. Every machine has that file in memory and calculates in a fixed order: demand, discounts, coupon, limits. The same facts and the same version always give the same price, and each price can explain itself.

My three main decisions are to version the whole rule set, to run the engine inside the services that need prices, and to compare every new version with what the test predicted. The bottleneck is the work inside one search. An index and an early stop bring it from twenty seconds to four milliseconds.

The main trade-off is freedom. Authors can only use facts and actions that we have built. Sometimes they must wait for a new one. In return, a mistake costs us minutes, not a weekend.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on coupons with a budget, or on prices for partners?"

**Decision:** Close on the promise: change prices in minutes, take them back in one.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: why not let the analysts write code?

**If asked:** "Your rules are quite limited. Why don't you let the analysts write small scripts? They'd be much more flexible."

**Answer to speak:** Because with a script, I lose every promise I made. I can't say how long it runs. I can't see if two scripts fight for the same guest. A script can read the clock or call another system, so the same request gives two different prices. And the index doesn't work any more, because nobody knows which hotels a script is about. With conditions as data, I can check all of that before the rule is saved. If the authors need more, we add a new fact or a new action to the engine. That's a small release. Over time, these requests become rare, because the list covers what people need.

**Deeper explanation:** Between fixed forms and free code, there's a middle way: a small language for conditions that can't loop and can't change anything. The Common Expression Language is one example. Its authors say that it runs in linear time, changes no data, and isn't a full programming language, on purpose.

| | Forms with facts and operators | Small expression language | Free scripts |
|---|---|---|---|
| Who can write it | Everyone in the business team | Analysts | Developers |
| Time limit known before | Yes | Yes | No |
| Finding overlaps | Exact | Partly | No |
| Index by hotel or chain | Yes | Only if the expression names one | No |

I'd start with the first column and use an expression only for the few rules that need it.

**Trade-off and limits:** A new kind of action needs developers. If the business changes its mind every week, this will feel slow, and I should say that early.

**Likely cross-question:** "What if the engine itself changes?" The code is also part of the result. So every rule set names the version of its calculation. The machines have the last two, and the tool for explanations has all of them. A new calculation starts like a new rule: a new rule set, the same test on old traffic, and then 1% of the guests.

### Follow-up 2: another currency

**If asked:** "The hotel's price is in baht, and the guest pays in US dollars. Where do you convert?"

**Answer to speak:** At the end, once. All rules and limits work in the hotel's currency, because the contract says 10,000 baht, not a number of dollars. When all steps are done, I convert the total and round it once. If I converted at the start, each step would be rounded in dollars, and the check against the contract could be wrong by some cents. The exchange rate has a version, like the rules. The offer contains both. So if the guest books eight minutes later, she pays exactly what she saw, even if the rate has moved. A coupon in dollars is the exception. I convert it to baht first, with the same rate, so it goes through the same steps.

**Deeper explanation:** 10,840 baht at 35.00 baht per dollar is 309.714 dollars, so she pays 309.71.

- The smallest unit depends on the currency. Baht and dollars have two decimals, yen have none, and Kuwaiti dinars have three. So "divide by 100" is a bug.
- The page may show a price per night. The total is the truth. Each night shows its rounded share, and the last night takes the rest, so the sum is right.
- Search uses the same rate table, sent to every machine once an hour. If the table is older than a day, I'd rather stop showing converted prices than guess.

**Trade-off and limits:** Between the offer and our payment to the hotel, the rate can move against us. Finance decides on a small extra margin for that. It's visible as its own step, not hidden in the rate.

**Likely cross-question:** "Two guests pay different dollar amounts for the same room a few hours apart. Is that a bug?" No, but we must be able to explain it. The offer shows the baht price, the rate and the time.

### Follow-up 3: a coupon for the first 1,000 guests

**If asked:** "Marketing wants a coupon that only the first 1,000 bookings can use. Your engine has no shared state. How do you do that?"

**Answer to speak:** Showing the coupon and using the coupon are two different things. While a guest is searching, the engine only needs to know whether the coupon is still open. That's one more fact, and it can be some seconds old. The real decision comes when she books. Before we hold the room, one conditional update takes one of the 1,000 uses for this booking. If the update changes no row, the coupon is gone, and we show the price without it and ask again. If the booking fails later, we give the use back. So we can never go above 1,000, even if 5,000 people click in the same second.

**Deeper explanation:** It's one more step in the plan from question 4, before the room, because it's the easiest one to undo.

```sql
-- one transaction in the coupon database
INSERT INTO coupon_use (coupon_id, guest_id, reservation_id, state)
VALUES ('NEW500', :guest, :reservation, 'HELD') ON CONFLICT DO NOTHING;
   -- key (coupon_id, guest_id). 0 rows and the same reservation: a repeat, it has its use, stop here
   --                            0 rows and another reservation: this guest has used the coupon, refuse
UPDATE coupon SET held = held + 1
 WHERE coupon_id = 'NEW500' AND held + used < max_uses;      -- 0 rows: all gone, ROLLBACK
-- booking confirmed: held - 1, used + 1      booking failed: held - 1, delete the use
-- both only if the use is still 'HELD', so a repeat changes nothing
```

A budget in money works in the same way: `held + spent + this discount <= budget`. All updates go to one row. That's fine for a few hundred bookings a second. For a big sale, I'd split the coupon into ten rows of 100 uses.

**Trade-off and limits:** Our signed offer keeps a price for ten minutes, but a limited coupon can be gone after two. So this offer must say "while available" and show the price without the coupon too. The other way is to take a use for each offer, but then people who never book empty the coupon.

**Likely cross-question:** "And if a guest cancels next week?" That's a decision for marketing. Technically, we can give the use back while the coupon is still running.

### Follow-up 4: a wrong price was live

**If asked:** "A rule was wrong, and nobody noticed for twenty minutes. Walk me through the next hour."

**Answer to speak:** First, stop the damage. I set the market back to the last good version, and that takes a minute. Second, count it. Every offer and every booking has its version, so one query gives me all guests who got an offer or booked with the wrong price. Let me estimate: with 10% of the guests on that version, twenty minutes is about 700 bookings. Third, somebody from the business decides what we do with them. My advice is to keep confirmed bookings and to pay for our mistake. If a price was obviously absurd, legal and support must decide. Then we tell the affected teams what happened. And before the hour is over, I write down why the test and the stop rule didn't catch it.

**Deeper explanation:**

| Group | How to find it | Usual decision |
|---|---|---|
| Saw the price in search | Not stored for everyone | Nothing |
| Has an open offer | Version in the offer, 10 minutes | Let it expire |
| Has booked | Version in the booking | Keep it; the hotel gets its normal amount, and we carry the loss |
| Paid too much | The same query, other direction | Pay back without being asked |

The last row is easy to forget. A wrong rule can also be too expensive, and those guests won't call us, because they don't know.

**Trade-off and limits:** Keeping bookings costs money today. Cancelling 700 bookings costs trust, and in some countries it may not even be allowed. That's a question for legal, not for the engineer on call.

**Likely cross-question:** "How do you prevent the next one?" I'd add this exact case to the test traffic. So the simulator always contains it, for every new version.

### Follow-up 5: prices that follow demand

**If asked:** "Demand goes up, so the price goes up. Then people stop booking, demand falls, and the price falls. How do you keep this stable, and fair?"

**Answer to speak:** I slow it down and I limit it. The demand level is an average over the last hours, not the last minute, and it moves by at most five points every five minutes. The rule can add at most 10% to the price. And I look mostly at searches, not at bookings, because bookings react directly to our own price. That's the loop we want to avoid. For fairness, I keep one clear line: the level belongs to an area and a night, not to a person. Everyone who asks at the same moment gets the same markup. We never raise a price because a certain guest looked at a hotel three times. And the signed offer protects her while she decides.

**Deeper explanation:** With five points per step, it takes at least 50 minutes to go from 50 to 100. So one short peak, for example after a TV show, doesn't change the prices of a whole city.

- Bots also create searches. The job counts guests, not requests, and it ignores traffic that the bot filter has marked.
- 5% of the hotels always stay without the markup. Without this group, nobody can say whether the rule earns money.
- If a rule uses facts about the person, such as the member level, the engine marks the price as personalized. In the EU, guests must be told about that. The [older page on this question](../individual-solutions/round2/06-dynamic-pricing-rules.md) has the details and sources, and legal should confirm them.

**Trade-off and limits:** A slow level reacts late when a concert is announced. For known events, a person can write a normal rule with dates, which is better than waiting for the counter.

**Likely cross-question:** "Why not let a model choose the price?" It can give us a better demand level or suggest a rule. But the limits, the fixed order and the explanation stay outside the model.

### Follow-up 6: prices for partners

**If asked:** "Other companies want our prices through an API. It must be fast, and one partner must not slow down the others. What changes?"

**Answer to speak:** The calculation stays the same. A partner is just one more fact, so a rule can say "partner twelve gets the hotel's price plus 8%". What's new is protection. Every partner has a key and a guaranteed rate, for example fifty prices a second. If others are quiet, it can use more. If the system is full, everyone falls back to the guaranteed rate, and requests above it get "try again later". So a partner with a broken loop hurts only itself. For partners that want everything, polling is the wrong tool. They get a file each night and then a stream of changes. And each answer contains a price, an end time and a signature, exactly like the offer for our own guests.

**Deeper explanation:** Say the partner API can calculate 20,000 prices a second, and we have 200 partners.

| Situation | What happens |
|---|---|
| All partners are active | 200 × 50 = 10,000 guaranteed; the other 10,000 are shared by those who need more |
| One partner sends 30,000 a second | It gets its 50, plus what nobody else needs; the rest gets `429` with `Retry-After` |
| A partner asks for 1,000 hotels in one call | It counts as 1,000, not as one |

This API runs on its own machines. Then even a mistake in the limits can't touch our own guests. A partner sees the total and the conditions, never our margin or the steps.

**Trade-off and limits:** A guaranteed rate means unused machines on quiet days. And a partner may show our price longer than we allow. So the end time is part of the contract, and the booking call checks the signature and the time again.

**Likely cross-question:** "Is it fair if a large partner pays for more?" Yes, if the guarantee of the small ones doesn't change. Fair means that everyone gets what was promised, not that everyone gets the same.

## Sources and provenance

- **Prompt evidence:** both pages linked at the top were read on 23 December 2026. They show a level and an approximate month, and no note from a candidate. See the [evidence ledger](evidence.md#7-dynamic-pricing-rules).
- **Already in this playbook:** [the older answer on pricing rules](../individual-solutions/round2/06-dynamic-pricing-rules.md) and [Part C of the pricing chapter](../04-round2-pricing-and-tracking.md#part-c--dynamic-pricing-rules-system). This answer keeps their main ideas: rules as typed data, a fixed order, whole versions, and two meanings of a tier. They count 20,000 calculations a second as an example. Here, the number comes from the hotel searches of question 5, so it's much larger. For partner prices, see also [the page on prices for outside vendors](../individual-solutions/round2/04-flight-pricing-external-vendors.md).
- **Checked while writing (25 December 2026):** the [introduction to the Common Expression Language](https://github.com/google/cel-spec), for what a small and safe expression language promises. I also tested the early stop with random hotels and rules. In 1,500 small searches, it found exactly the same first twenty hotels as calculating everything. With 5,000 hotels and twenty combinations each, it calculated less than 1% of the prices, so the 2% in section 4 are careful.
- **My own reasoning:** the early stop that uses the discount limit, comparing a new version with the prediction of its test, the numbers and the follow-up answers. None of it describes Agoda's real system.
