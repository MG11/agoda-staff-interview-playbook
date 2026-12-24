# 10. URL shortener: links end 30 days after their last use

> **Evidence: first-hand and in the right round, but another role and older.**
>
> - **Best match:** [Reddit 1aooqat](https://www.reddit.com/r/Thailand/comments/1aooqat/agoda_architecture_interview_invitation_fe_full/), frontend or full-stack, Bangkok, third round, architecture. The candidate asked for advice on 12 February 2024 and wrote on 22 March 2024 what was asked: design a URL shortener, and then keep each link for 30 days **from its last use**. The interview date isn't known.
> - **Weaker:** a third-party guide lists a URL shortener for Agoda and claims one or two reports. See the [evidence ledger](evidence.md#10-url-shortener-with-idle-expiry).
> - **What it doesn't say:** traffic, targets, or how the follow-up was judged. It isn't a Staff backend report.
> - **Assumed here:** all traffic, what counts as a use, all targets, and every product name.

**Prompt to practice:** Design a URL shortener. A user gives us a long address and gets a short link. A click on the short link leads to the long address. Then the follow-up: delete a link 30 days after somebody used it for the last time.

**The answer in one line:** answer clicks from memory, save "last used" about once a day per link, and let one conditional write decide between "still used" and "ended".

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | What counts as a use |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Clicks, marks, live links |
| 5 | 13–16 | 3 min | Core entities | Link, code, two end dates |
| 6 | 16–20 | 4 min | APIs | Create, click, look, delete |
| 7 | 20–24 | 4 min | Database | One key, one row |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | Codes that never repeat; the 30 days |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a silent database |
| 11 | 42–46 | 4 min | Scaling | A link that everybody clicks |
| 12 | 46–50 | 4 min | Caching, events, repeats | Why not 301 |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 2,290 words to say, or 18 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 19 minutes. That leaves about 23 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** The basic system is small, so I'd spend my questions on the 30 days. First, what is a use? A person who clicks, yes. But chat programs open every link to show a preview, and search robots open everything. If that counts, no link ever ends. I'll count only clicks that look like a person. Second, how exact must it be? I'll promise that a link never ends before 30 full days. It may live up to one day longer. That small freedom makes the system much cheaper. Third, what happens afterwards? The link shows "this link has ended", and its code is never given to another page.

**Board:**

- In scope: create, redirect, end after 30 idle days, delete, block.
- Out of scope: user accounts, detailed click reports (follow-up 4).
- Rule that must never break: a link that was used in the last 30 days works, and an old code never leads to a stranger's page.

**Decision:** Never too early, at most one day too late.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five. The first two are the whole product for most people. The third is the interesting one. The fourth is about control: owners can see when a link will end, and they can delete it earlier. The fifth is safety. People use short links to hide bad pages, so we must be able to stop a link within a minute.

**Board:**

1. Create a short link for a long address, with a random-looking code or an own name.
2. Send a visitor from the short link to the long address.
3. End a link 30 days after its last use.
4. Show the owner the planned end date; let the owner delete the link.
5. Refuse dangerous addresses, and block a link quickly.

**Decision:** Ending is part of the product, not a cleaning job. So the visitor sees a clear page, and the owner knows the date.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** A redirect is a step that nobody wants. So it must be very fast and almost always available. Creating a link may take a moment. For the end rule, I separate two dates. On the first date, the link stops working. Some days later, the row is really deleted. The time between them protects us from mistakes. And if we have to choose between keeping a link too long and ending it too early, we keep it.

**Board:**

| Property | Target (assumed) |
|---|---|
| Redirect | p95 ≤ 20 ms in our servers, 99.99% available |
| Create | p95 ≤ 300 ms, 99.9% available |
| End of an idle link | Never before 30 full days; about 1 day later at most, except after a failure |
| Code used for a second page | Never |
| Blocked link | Stops everywhere within 1 minute |
| Created links | None lost when a zone fails |

**Decision:** Redirects may never wait for bookkeeping. If "last used" can't be saved now, the visitor still goes through.

## 4. Capacity [08–13 min | 5 min]

**Say:** I'll assume ten million new links and one billion clicks a day. That's a hundred clicks for each new link. At a tenfold peak, we have 116,000 clicks a second. If the CDN answers 60% of them, 46,000 reach our servers, and with a good cache, only 4,600 reach the database.

Now the 30 days. The simple solution writes "last used" on every click. That turns 116,000 cheap reads into 116,000 writes a second. But I don't need every click. I need to know if a link was used today. About sixty million different links are clicked in a day. So with one write per link in 23 hours, I have 725 writes a second on average, and 7,250 at peak. That's sixteen times less. I'll explain the 23 hours later.

The rule also helps me. If a link lives 45 days on average, and its row is deleted a week later, there are only 520 million rows. That's 260 gigabytes, and it stops growing.

**Board:** 10M new links and 1B clicks a day, 10× peak. 60M different links clicked per day. A link lives 45 days on average, its row 7 days longer. 500 B per row and per answer. The CDN answers 60% of the clicks, the cache 90% of the rest.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| New links (writes) | 10M ÷ 86,400 | 116/s; peak 1,160/s | Easy |
| Clicks (reads) | 1B ÷ 86,400 | 11,600/s; peak 116,000/s | Answer from memory |
| Clicks at our servers | 116,000 × 40% | 46,300/s at peak | A few servers per region |
| Reads from the database | 46,300 × 10% | 4,630/s at peak | The cache protects it |
| "Last used", every click | 1 write per click | 116,000/s at peak | Too much for no benefit |
| "Last used", once in 23 h | 60M × 24/23 ÷ 86,400 | 725/s; peak 7,250/s | 16 times less |
| Stored links | 10M × 52 days × 500 B | 520M rows, 260 GB; 780 GB with 3 copies | One key-value store |
| Without the end rule | 10M × 365 × 500 B | 1.8 TB more each year | The rule saves money |
| Codes with 7 characters | 62⁷ | 3.5 trillion, enough for 960 years | Never use one twice |
| Network | 116,000 × 500 B | 58 MB/s (0.5 Gbit/s) | Small |

**Decision:** Save the day of the last use, not every use.

## 5. Core entities [13–16 min | 3 min]

**Say:** There's really one entity, the link. Its key is the code. It has the long address, the owner and a state. The important part is three times. `used_at` is the last use that we saved. It can be up to 23 hours older than the real last use. `ends_at` is 31 days after `used_at`. That's the thirty days plus the one day that I may be wrong. From this moment, the link answers "ended". `delete_after` is seven days later. Only then may the database remove the row.

**Board:**

| Entity | Key | Notes |
|---|---|---|
| Link | `code` | Address, owner, state, `used_at`, `ends_at`, `delete_after` |
| Own name | `name` | Points to a link; stays reserved after the end |
| Number block | One counter | Each server takes 10,000 numbers at a time |
| Owner's list | `owner_id, created_at` | For the page "my links" |

`ends_at = used_at + 31 days`. The real last use is at most 23 hours and one minute after `used_at`, so 30 full days are always kept.

**Decision:** Two dates: one for the visitor, and a later one for the database.

## 6. APIs [16–20 min | 4 min]

**Say:** Four calls. Create returns the short link and the date on which it ends if nobody uses it. The click is a normal web request. I answer with 302, not with 301, and I'll explain this later, because it decides whether the 30 days work at all. The header says that a browser must not reuse the answer, but our CDN may keep it for up to sixty seconds.

After the end, the answer is 410, "gone". For a code that we never created, it's 404. The owner can look at a link and delete it.

**Board:**

```http
POST /v1/links                                         Idempotency-Key: k_8
{"long_url":"https://example.com/hotels?city=bangkok","name":null}
201 {"code":"aZ4k9Qp","short_url":"https://sho.example/aZ4k9Qp","ends_if_unused_on":"2027-02-03"}
422 {"code":"UNSAFE_ADDRESS"}        409 {"code":"NAME_TAKEN"}

GET /aZ4k9Qp
302   Location: https://example.com/hotels?city=bangkok
      Cache-Control: max-age=0, must-revalidate, s-maxage=60      (60 or less, section 9B)
410   ended, deleted or blocked      404   never existed           (both with no-store)

GET /v1/links/aZ4k9Qp                (owner)
200 {"long_url":"...","last_used_about":"2027-01-03","ends_if_unused_on":"2027-02-03"}

DELETE /v1/links/aZ4k9Qp             (owner)
204
```

**Decision:** The word "about" in `last_used_about` is honest. We save the day, not every click.

## 7. Database [20–24 min | 4 min]

**Say:** Every question here has the form "give me the row for this code". There are no joins and no ranges. So a key-value store fits well, for example DynamoDB. The code is the partition key, and because codes look random, the load is spread evenly.

I need two abilities from the store. The first is a conditional write: "change this row only if it hasn't ended". The second is automatic deletion by a time in the row. DynamoDB has both. Its deletion is free, but it's slow: usually within a few days after the time. That's fine for me, because the visitor's answer depends on `ends_at`, not on the deletion.

**Board:**

```text
link          key: code
              long_url, owner_id, state (ACTIVE, BLOCKED, DELETED), created_at,
              used_at, ends_at, delete_after,       -- delete_after is the store's own deletion time
              rev                                   -- grows with every change of the row
own_name      key: name       -> code, owner_id, reserved_until      (empty while the link's row exists)
owner_links   key: owner_id, sort: created_at  -> code
number_block  key: "links"    -> next_number
request       key: owner_id + Idempotency-Key  -> code      (kept for one day)
```

**Decision:** The store cleans up slowly, and my own check on `ends_at` is exact. I never trust the deletion to be on time.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw two paths that meet in the database. From the left comes the visitor. The CDN is near her. If somebody clicked the same link in the last minute, the CDN answers, and we don't even notice. Otherwise, the redirect service looks into its memory and into the link cache. If the link isn't there, it reads the database. The cache keeps a link for two days after a click.

Then comes the small extra step. If `used_at` is older than 23 hours, the service saves the new time. This happens once a day per link, so only one visitor waits about five milliseconds longer. If the database doesn't answer within 50 milliseconds, the time goes into a small queue called "late marks", and she goes on anyway. A worker saves it when the database is back.

From the right comes the creator. The link API checks the address against a list of dangerous sites. It takes the next number from its own block, turns it into a code, and saves the row. The block has 10,000 numbers, so the API asks the counter only once every few seconds, even at peak.

If a link is blocked or deleted, the API changes the row and writes the new state into the cache. It doesn't just remove the entry. Otherwise, a server that has read the old row a moment earlier could put it back. The servers' memory and the CDN can still have the old answer, but together for sixty seconds at most. A server tells the CDN only the seconds that are left.

**Board:** diagram 1.

![URL shortener architecture: clicks from the left, new links from the right](diagrams/10-architecture.png)

[Editable SVG](diagrams/10-architecture.svg)

**Decision:** A click needs one lookup in memory. Everything else is rare, or it happens later.

## 9. Deep dives [31–37 min | 6 min]

### A. Codes that never repeat (3 min)

**Say:** The usual answer is: create a random code and check if it's free. Here, that has a hidden problem. We delete rows, so after a while, the table can't tell us which codes were used before. In ten years, we'd have used about 1% of all codes. So one of a hundred new links would get the code of an old, ended link. Somebody still has that old link in an email, and now it leads to a stranger's page.

So I count. Every link gets the next number, and a number never comes back, even when its row is gone. But plain numbers are easy to guess: after 1,000 comes 1,001. So I mix the number with a secret, reversible function, and write the result with 62 characters. Different numbers always give different codes.

And I get a present. I can turn a code back into its number. If the number is far above the counter, this code never existed. So I answer 404 without asking the database. "Far" means ten million. Our servers read the counter once a minute, and even at peak, ten million numbers last for two hours. So a brand-new link never gets a 404.

**Board:** `code = base62( mix(secret, number) )`, 7 characters. `mix` is a permutation of 0 to 62⁷ − 1, so there are no collisions. Blocks: `next_number += 10,000` in one atomic update; numbers of a crashed server are simply lost. A number is "unknown" only above `counter + 10M`. Below the counter, but no row: 410, because it was deleted. (Or it was lost in a crash, and then nobody has this link.)

### B. Thirty days without a write per click (3 min)

**Say:** The rule is: if the saved time is older than 23 hours, save the new time. Otherwise, do nothing. Let me check the promise. The last saved time is S. A click after S plus 23 hours is saved again, except that the CDN can hide clicks from us for one more minute. So the real last use is at most 23 hours and one minute after S. The link ends at S plus 31 days. So at least thirty full days have passed since the real last use, with almost an hour to spare. With 24 hours, that one hidden minute would break the promise.

The write has a condition: only if the link hasn't ended. So a click and the end can't both win. The row decides. And before I say "ended", I look into the cache and the database again, because another server may have seen a click.

Why do I count from the last mark, and not by calendar day? With calendar days, all popular links would write in the first minutes after midnight. This way, each link has its own clock, and the writes are spread over the day.

**Board:**

```text
click on code c at time t
  row = memory, link cache or database
  blocked: answer 410
  t >= row.ends_at: look again in the cache and the database; still ended: answer 410
  if t - row.used_at > 23 h:
      update row: used_at = t, ends_at = t + 31 days, delete_after = t + 38 days
         only if  state = ACTIVE  and  ends_at > t  and  used_at < t - 23 h
      it has ended or is blocked: answer 410
      no answer in 50 ms: put (c, t) into "late marks"
  answer 302, and the CDN may keep it for 60 s minus the age of my copy
```

**Decision:** Count instead of guessing. Save once a day instead of every time.

## 10. Critical flow [37–42 min | 5 min]

**Say:** A user creates a link. The API checks the address, takes the next number and saves the row, with an end date in 31 days. A day later, a visitor clicks. The link isn't in the cache, so we read the row. The last mark is 26 hours old, so we save the new time and move the end. She gets a 302. All other clicks in the next 23 hours come from the cache and write nothing.

Now the failure. The next day, the first click arrives at ten o'clock, and the database doesn't answer. The link is still in the cache, so the visitor can go through. But if we don't save the time and nobody clicks again, this link will end some hours too early. So the time goes into the late marks first, and then she gets her 302. At 10:20, the database is back, and the worker saves the use with its real time, ten o'clock. It doesn't ask if the link has ended since then. She got through, so her click counts.

And the quiet case. Nobody clicks for 31 days after the last mark. For the next visitor, the service asks the database once more, and then it says "this link has ended". The row stays for seven more days, so a late mark still finds it, or the owner can bring the link back. Then the database deletes it.

**Board:** diagram 2.

![Create, click, a late mark, and the end of an idle link](diagrams/10-sequence.png)

[Editable SVG](diagrams/10-sequence.svg)

**Decision:** What counts is when the click happened, not when we managed to save it.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** Think of one link in a television show: 500,000 clicks a second on one code. For the database, that's nothing, because the CDN answers. If the CDN has 300 locations and each one asks us once or twice a minute, we see about ten requests a second. The key point is that no click needs a write. If I had a counter in the row, this one row would break everything.

The second case is somebody who tries random codes to find other people's links. Those codes aren't in any cache, so each try would be a database read. Here the counter helps. After ten years, only 1% of all codes exist. For the other 99%, I see from the number alone that they don't, and answer 404 without a read. An address with many 404s also gets a lower limit.

More data is easy: the store is split by code. More servers are easy too, because a redirect server keeps nothing that matters.

But let me say clearly: a short link isn't a secret. For private documents, I'd offer longer codes under their own path, `/p/`, and a login.

**Decision:** Popular links are the CDN's work. Unknown codes are arithmetic. The database sees only the middle.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** The classic question is 301 or 302. 301 means "moved for good". Browsers may remember it without asking us again. For a normal shortener, that saves traffic. For our rule, it's a trap: a person could use a link every day, and we'd never see it. After 31 days, we'd end a link that's in daily use. So I use 302, and the browser must ask every time.

But I can still use the CDN for sixty seconds. I don't need to see every click. I need to see one per day. If a link is used all the time, one of its clicks reaches us every minute.

**Board:**

| Repeat or late message | What makes it harmless |
|---|---|
| Two servers save the same mark | `used_at < t - 23 h`: only the first one changes the row |
| A late mark is saved twice | `used_at < t`: the second time, nothing changes |
| "Create" is sent twice | One transaction saves the `Idempotency-Key` and the link, so the second call returns the same code |
| An old row reaches the cache after a block | The cache keeps the row with the higher `rev`; for the same `rev`, the later `used_at` |
| A cached row says "ended", but another server has just saved a use | We look into the cache and the database before we answer 410 |
| A blocked link is still in a server's memory or in the CDN | Together for at most 60 s; for dangerous links, we also tell the CDN to remove it |
| A browser or the CDN remembers a 404 or 410 | It can't: `no-store` |
| The database deletes a row late | `ends_at` already gives 410 |

**Decision:** Each cache may hide clicks, but never for as long as a day.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** I sort failures by one question: could a link end too early? If yes, I stop ending links. So there's one switch: "no link ends". It adds five days to all end dates, when we compare them and in the condition of the write. More isn't possible, because the row is deleted after seven days. The switch turns itself on when a late mark is older than a minute. And I turn it on after we lost a region.

I'd watch five signals. The time of a redirect at our servers. The share of clicks that the cache answers. The age of the oldest late mark. The number of links that ended today, compared with a normal day. If it suddenly doubles, we've probably stopped saving marks. And the number of 410 answers. If many people click on ended links, thirty days may be the wrong rule, and the business should know.

**Board:**

| Failure | What happens |
|---|---|
| The database is silent | Links in the cache work, and marks go to the queue. For some minutes, other links show an error, and nobody can create one |
| The link cache is lost | Up to 46,000 reads a second on the database: servers keep links in memory for 60 s and share one read per link |
| Late marks are more than 1 minute old | No link ends until they're saved, for up to 5 days |
| The number counter is down | Each API server still has its block. With 8 servers at peak, that's about a minute, so each one keeps a second block ready |
| The CDN fails | Clicks come to us directly: 116,000/s; servers for this peak must exist |
| A dangerous link gets through | Block it, tell all caches, check all links of the same owner |

**Decision:** When in doubt, a link lives longer. Some extra days hurt nobody.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** For creating, I need strong consistency: the user gets the link only after it's saved in two zones. For clicks, a copy that's a minute old is fine. For "last used", I need something special, and it's easy: the later time is always right. So copies can never really disagree. After losing a region, some seconds of marks and new links are missing. Most of the marks I can get back, because the CDN has a log of the clicks. Until that's done, no link ends. And the counter jumps ahead by ten billion. Even if the old counter is still running somewhere, it needs months to get that far. So no number can appear twice.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Links | 3 zones, saved in 2 before we answer; background copy in another region | 0 for a zone; seconds for a region | Seconds; redirects at once from the copy, creating in 15–30 min |
| Number counter | The same | 0 for a zone; after a region loss, jump ahead by 10 billion (0.3% of all codes) | The same |
| Late marks | Queue with 3 copies | 0 for a zone; for a region, most of them from the CDN's log | Minutes |
| Link cache | None | Not needed | Fills in minutes |

**Decision:** Skipping numbers is free. Repeating one isn't. So after every doubt, I jump ahead.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** A click is one lookup in memory, and the answer is a 302. The database has one row per code. "Last used" is saved at most once in 23 hours, and the link ends 31 days after that. So it's never too early, and I write sixteen times less.

My three main decisions are counted numbers instead of random codes, 302 instead of 301, and two dates: one for the visitor, one for the deletion. The bottleneck would be a write per click. I don't have one.

The main trade-off is precision. The owner sees "last used about the 3rd of January", and a link can live one day longer than thirty days. In return, a link in a television show costs the database almost nothing.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on a click in the last second, or on robots that keep links alive?"

**Decision:** Close on the promise: never too early, never someone else's page.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: a click in the last second

**If asked:** "The link ends at 12:00:00. A click arrives at 11:59:59. What exactly happens?"

**Answer to speak:** The click wins, because the time of the click counts. The server sees that the link hasn't ended, and that the last mark is old. It sends the update with the condition "ends after 11:59:59". The row fulfills it, so the end moves by 31 days, and the visitor goes through. If the click comes one second after twelve, the condition is false, and she gets "ended". There's no moment in which both happen, because one row and one condition decide. And the deletion can't disturb this. The database may remove the row only seven days later. So even if the save is delayed by an hour, the row is still there.

**Deeper explanation:**

| Click at | What the server does | Result |
|---|---|---|
| 11:59:59, database answers | Update with `ends_at > 11:59:59`: true | 302, ends in 31 days |
| 11:59:59, database is silent | Late mark with 11:59:59, then a 302 from the cache | The worker saves it at 12:20: she got through, so it counts |
| 12:00:01 | The cache and the database both say "ended" | 410 |

In the second case, visitors between 12:00 and 12:20 don't notice anything. The new time is also in the link cache, and every server looks there before it says "ended". After one minute, the waiting mark stops all endings anyway. Only if the cache has lost this one entry, in exactly this minute, could somebody see an error. That needs two rare failures at the same time.

These are the exact rules for a silent database. I checked them with a simulation (see the sources below):

| Rule | Without it |
|---|---|
| A late mark needs only `state = ACTIVE` and `used_at < t`; the end isn't checked again | She got through, but the next visitor gets "ended" |
| No answer in the second look: the link lives (up to 5 days longer) | The cache may have missed the newest mark, and we can't check it |
| The five extra days also count in the condition of the update | The link works, but its new use isn't saved, so it ends too early |
| My copy keeps its age, even if I put the time of a late mark into it | A blocked link can live longer than a minute |
| A late mark only changes the time in an existing cache entry; it never adds an old row | An old row can bring a blocked link back |

Clocks matter here. Our servers can differ by some milliseconds, and nobody notices. If a server is wrong by minutes, it could end links too early. So a server with a bad clock takes itself out of service.

**Trade-off and limits:** I could let a click after the end bring the link back. Then the result would depend on when the database cleans up: for some links it works, for others not. A clear end is easier to explain.

**Likely cross-question:** "Why seven days and not one hour?" Because a weekend with a broken worker shouldn't delete anything. The cost is small: seven more days for ended links.

### Follow-up 2: robots that keep links alive

**If asked:** "A monitoring tool opens every link once a day. Now no link ever ends. What do you do?"

**Answer to speak:** Then my definition of "use" is wrong, so I'd look at who clicks. I can recognize many programs: they say who they are in the user agent, they come from known data centers, or they only ask for the header and never load the page. Chat programs that show a preview belong to this group too. They get the redirect as usual, but they don't save a mark. I can't recognize all of them, and that's fine. A wrong guess in one direction keeps a link too long. The other direction is worse: a real person is taken for a robot, and her link ends. So I only ignore visitors when I'm sure.

**Deeper explanation:**

| Visitor | Counts as a use? |
|---|---|
| A browser that follows the link | Yes |
| A preview of a chat or email program | No |
| A search robot that says who it is | No |
| A `HEAD` request | No |
| An unknown program | Yes, but I count how many of these there are |

One case needs care. Some companies open links from emails in a scanner, and the employee clicks later. The scanner doesn't count, but her click does. So nothing is lost.

For the CDN, this means that robots and people need separate entries. Otherwise, a robot's request fills the CDN for a minute and hides a person's click. For a rare link, that could be the only click of the month. And a robot must not keep a link alive in the CDN after its end. That's why the CDN never gets more seconds than the link still has.

**Trade-off and limits:** These rules get old quickly, because new programs appear each month. I'd look at the largest unknown visitors once a month instead of building something clever.

**Likely cross-question:** "What if the owner wants to keep a link for years, for example on a printed poster?" Then the right answer isn't a trick with clicks. It's a paid option: "this link doesn't end".

### Follow-up 3: own names

**If asked:** "Users want their own names, like 'summer-sale'. How do you avoid conflicts, and what happens when such a link ends?"

**Answer to speak:** Own names live in the same address space as the codes, so I separate them by form. A generated code always has exactly seven letters and digits. An own name needs at least eight characters or a hyphen. So they can never collide. Two people may want the same name at the same time. Then one write with the condition "only if this name is free" decides, and the second person gets "taken". When the link ends, I don't free the name at once. People remember names, and old posters still carry them. So it stays reserved for a year. The old owner can use it again, and nobody else can. After that year, it may lead to somebody else's page. So my promise from the start is only for generated codes.

**Deeper explanation:**

```text
create with name "summer-sale", in one transaction:
  request row   Idempotency-Key -> code     a second call gets the same code
  name row      summer-sale -> code         only if the name is new, or its reserved_until is over
  link row      as usual
  all of them or nothing, so there's never a name without a link

the old link's row is deleted, a week after its end:
  the link worker sets reserved_until = today + 1 year; until then, the name isn't free
```

DynamoDB can change up to 100 rows in one such transaction, for twice the normal price. Some names are never allowed: our own pages such as "login" and "help", well-known brands, and insults. This list is checked first. Names are compared in lower case, so "Summer-Sale" and "summer-sale" are the same.

A click on a name needs two lookups: from the name to the code, and from the code to the link. I cache them in two entries. One common entry would be a little faster. But then a block would have to change two places, and one of them could be forgotten.

**Trade-off and limits:** With a year of reservation, good names get rare. One year is a business decision. For a company account, I'd reserve them as long as the account exists.

**Likely cross-question:** "Why not reserve them forever?" For generated codes, we do that: the numbers never come back. For names, forever is too long, because there are only a few good ones.

### Follow-up 4: click statistics

**If asked:** "Marketing wants to know how many clicks each link got per day and country. But your CDN hides most clicks. What now?"

**Answer to speak:** I don't touch the redirect. The CDN sees every click, so it's the right place to count. It writes a log line for each request, and we get these logs as files every minute. A job adds them up by link, day and country, and stores only the sums. The numbers arrive about five minutes late, and that's fine for a report. The row in the link database stays as it is. A counter there would mean one write per click, and a popular link would hit a single row. I'd also keep these two things apart in my head: the end rule needs one click per day, the report needs all of them.

**Deeper explanation:** One billion clicks at 200 bytes are 200 GB of logs a day. The sums are much smaller: 60 million links × about 3 countries × 50 bytes = 9 GB a day.

- The same file can arrive twice. So the job calculates the sums of one hour completely new and replaces the old ones, instead of adding to them.
- The raw logs contain addresses of visitors, and that's personal data. I'd delete them after seven days and keep only the sums.
- Robots are counted separately. Otherwise, marketing sees success where there's only a preview.

**Trade-off and limits:** The report can differ a little from what a customer counts on the own page, because some people close the page before it loads. I'd say that in the help text.

**Likely cross-question:** "Could the logs also give you 'last used'?" Yes, and it would even remove the write from the redirect. But then the end of a link depends on the log job. If that job stops for a day, links end too early. I prefer the direct mark for the promise, and logs for the report and for repairs after we lost a region.

### Follow-up 5: links to dangerous pages

**If asked:** "Criminals use your service to hide fake login pages. How do you protect people?"

**Answer to speak:** I check at three moments. When a link is created, the address is compared with lists of known dangerous sites, and new accounts can create only a few links per hour. Later, I check again, because a page can be harmless today and dangerous tomorrow. A job goes through links that suddenly become popular first, because there the damage is largest. And when somebody reports a link, it's blocked within a minute. Blocking isn't deleting. The row stays, with the state "blocked", and the visitor sees a warning page. If I deleted it, we'd lose the proof, and the owner could say that it never existed.

**Deeper explanation:** How a block reaches every cache:

```text
1. link row: state = BLOCKED, no delete_after  -- the truth, and it isn't cleaned up
2. link cache: the new row with a higher rev   -- at once, an old row can't replace it
3. servers keep a row in memory for ≤ 60 s,    -- together at most a minute
   the CDN gets only the seconds that are left
4. CDN: an explicit removal                    -- usually seconds
```

The block is done only when steps 1 and 2 are both confirmed. If the cache doesn't answer, the API tries again. The mark can't bring a blocked link back, because its condition contains `state = ACTIVE`. Blocked rows stay: with 10,000 a day, that's only 2 GB a year.

If one link is dangerous, others from the same owner probably are too. So a block starts a check of all links of this owner, of the last days.

**Trade-off and limits:** Lists are never complete, and a wrong block hurts an honest user. So there's a way to complain, and a person answers it. For very new sites, I'd show a page with the full address first, instead of redirecting directly.

**Likely cross-question:** "What about redirects to another shortener?" We don't allow links to known shorteners. Otherwise, chains can hide the real target, or even lead back to us in a circle.

### Follow-up 6: three regions

**If asked:** "The service should run in Asia, Europe and the US. Where do you save 'last used'?"

**Answer to speak:** Every link gets a home, the region where it was created. I can see it from the number behind the code. A click is answered in the nearest region from a local copy, so it's always fast. Only the mark travels. Once in 23 hours, the region sends the time of the click to the link's home, through a queue, and no visitor waits for it. So one row still decides, like for the hotel rooms in question 6. The important rule is about the end. Only the home may say "this link has ended", because only the home hears from all regions. If another region thinks so, it asks the home first. And if the home doesn't answer, the link works.

**Deeper explanation:**

| Data | How regions agree |
|---|---|
| "Last used" and the end | One home for each link. A mark from another region is a late mark: every newer time counts |
| New links | Each region has its own counter, some hundred billion apart, so the number shows the home |
| Blocks | A small table that every region can write; a block always wins |
| Own names | One region decides about all names, as in question 6 |

Why don't I save the mark in the nearest region and let the database copy it? Many databases solve conflicts with "the last writer wins". They compare the time of writing, not my `used_at`. A late mark from ten o'clock, saved at 10:20, would then replace a mark from 10:15. With one home, there's no conflict.

The home must also know what it hasn't heard yet. So each region sends a sign of life through the same queue every second. As long as one region is silent, the home ends nothing. That's the switch from section 13, so it works for up to five days.

If a region is lost for good, another one becomes the home of its links. Before it ends anything, it reads the marks of the last minutes from the CDN's log. And it never continues the lost counter.

**Trade-off and limits:** A link that was created in Asia needs a second or two until Europe knows it. If a click is faster, Europe finds nothing. Then it asks Asia, which it knows from the number, before it answers 404. And the automatic deletion is free only in one region. Each copy in another region costs a normal write.

**Likely cross-question:** "What if a region is cut off for two days?" Clicks and new links work everywhere. The marks wait in the queues with their real times, and no link ends. Only a block is harder. Until this region is back, the CDN must refuse the dangerous code.

## Sources and provenance

- **Prompt evidence:** the Reddit thread linked at the top was read on 23 December 2026. The post and the answer have different dates, and neither is the date of the interview. See the [evidence ledger](evidence.md#10-url-shortener-with-idle-expiry).
- **Already in this playbook:** nothing. This question is new here.
- **Books:** Alex Xu, *System Design Interview*, Volume 1, chapter 8, designs a URL shortener with seven characters from 62, compares counting with hashing, and explains 301 against 302 by traffic and by click statistics. The Grokking course has a chapter on the same service. Neither one has the rule "30 days from the last use", and it changes several of the usual answers.
- **Checked while writing (25 December 2026):** [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110#section-15.4), which lets caches keep a 301, a 404 and a 410 without extra headers, but not a 302, and which explains 410 against 404; [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111#section-5.2.2), where `max-age=0` alone still allows an old answer in some cases, and `must-revalidate` forbids it; [DynamoDB's page on automatic deletion](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html): usually within a few days, without cost for writes in the first region, and a row can still be changed until then; and its [`UpdateItem`](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_UpdateItem.html), which can return the row when a condition fails; and [its transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html). I also simulated 400,000 links in one region, with a silent database, lost cache entries and blocks, and 400,000 links in three regions that lose contact. With the rules above, no link ended too early, except in the double failure of follow-up 1. With simpler rules, some did: a mark after 24 hours, a 410 without a second look, or an end that the nearest region decides alone. And I ran a small test of the reversible mix with 200,000 numbers: no two codes were the same, and the first 20,000 codes turned back into their numbers.
- **My own reasoning:** the 23-hour mark with 31 days, the two end dates, counted codes because rows are deleted, late marks, the switch that stops all endings, one home for each link, the numbers and the follow-up answers. None of it describes Agoda's real system.
