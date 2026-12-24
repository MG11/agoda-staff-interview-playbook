# 8. Marketplace payments: one charge, many partners

> **Evidence: one Staff entry on a question site, round not stated.**
>
> - **Best match:** [Hello Interview, payment orchestration layer](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda), Staff, late June 2026 by the site's own dating. The candidate left no note. The general text on the page asks for payments that are split between several parties, for partial failures, and for an "atomic" result across outside systems.
> - **What it doesn't say:** the round, the city, the parties, or any number. See the [evidence ledger](evidence.md#8-marketplace-payment-splits).
> - **Not the same as question 3:** the gateway makes sure that one charge is correct. This question starts when the money of one charge belongs to several parties.
> - **Assumed here:** the trip with a hotel and a taxi, when partners are paid, all numbers, and every product name.

**Prompt to practice:** Design the payment layer of a travel marketplace. A guest pays once for a trip with several parts. The money belongs to a hotel, a taxi partner, the tax office and us. The result should be "atomic", although banks and partners are separate systems, and some of them fail.

**The answer in one line:** charge the guest once, write in our own books in one transaction who is owed what, and then pay every partner separately until nothing is open.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | What "atomic" can mean |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Payments, shares, payouts |
| 5 | 13–16 | 3 min | Core entities | Split, journal, share, payout |
| 6 | 16–20 | 4 min | APIs | Pay, refund, statement |
| 7 | 20–24 | 4 min | Database | By payment and by partner |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | The balanced journal; paying once |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a closed account |
| 11 | 42–46 | 4 min | Scaling | Large partners, busy accounts |
| 12 | 46–50 | 4 min | Caching, events, repeats | Why a repeat is harmless |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 2,330 words to say, or 18 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 20 minutes. That leaves about 22 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** The word "atomic" needs an honest answer first. Banks, card providers and tax offices are separate systems. Nobody can undo a bank transfer because another one failed. So I can't promise that all of them happen together. I can promise three things, and I think they're what the business needs. The guest is charged once for the full amount, or not at all. In our own books, the split is complete, or it doesn't exist. And every partner gets each share once, at its own time. If one partner can't be paid today, the others don't wait, and the guest doesn't notice. My next question is when we pay the partners. I'll assume after the service: the hotel after the stay, the taxi after the ride.

**Board:**

- In scope: the split, our books, payouts, refunds, and comparing with the banks.
- Out of scope: how one card charge works (question 3), and the order of the booking steps (question 4).
- Rule that must never break: every baht that we have collected has exactly one owner.

**Decision:** Atomic inside our database. Outside, step by step, with proof for every step.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five. The first two happen while the guest is waiting, so they must be fast. The third happens days or weeks later, at night. The fourth is where many designs break: a guest wants money back after we've already paid the partner. The fifth is for the people who work with money. A partner must see which bookings are inside a payout, and finance must be able to explain every difference with the bank.

**Board:**

1. Take one payment with a split plan: who gets how much, and from which date.
2. Refuse a plan that doesn't add up, before any money moves.
3. Pay each partner what's due, together in one transfer, if the partner's bank details are checked.
4. Refund all or a part, also after a partner was paid.
5. Show statements to partners, and compare our books with the providers and banks every day.

**Decision:** Collecting money and paying it out are two processes. One takes seconds, the other takes days.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** Correctness comes first. Paying a partner twice is worse than paying late, because we may never get the money back. So when we're not sure, we wait and ask. The second point is independence: 200,000 payouts each night go to many banks, and some of them always fail. One failure must not stop the others. And the third point is history. In accounting, we never correct a line. We add a new one that explains the correction.

**Board:**

| Property | Target (assumed) |
|---|---|
| Books | The lines of every journal add up to 0, always |
| Guest charged twice for one order | 0 |
| One share paid twice | 0 |
| Due shares paid on their day | 99.9%, if the bank details are correct |
| Answer to the order service | p95 ≤ 300 ms without the provider's time, 99.95% available |
| Differences with a bank that nobody can explain | 0 older than 2 days |
| History | Never changed, kept for 10 years |

**Decision:** Late is acceptable. Twice isn't.

## 4. Capacity [08–13 min | 5 min]

**Say:** I'll take the ten million payments a day from question 3, now each with a split. At a tenfold peak, that's 1,160 payments a second. For each payment, I count the rows in my own tables: seventeen in the payment database and three shares for the partners. So the payment database gets 19,700 row writes a second at peak, and I split it into eight parts.

The payouts look small next to that: 200,000 on a normal night, about 28 a second. But each one is large, and we can't take it back. So for payouts, I don't care about speed. I care about never doing one twice.

The number that surprised me is the open shares. If guests book on average twenty days ahead, 600 million shares are waiting. That's fine for a database, but the payout job must not read all of them each night. It needs a small index with only the open ones.

**Board:** 10M payments a day, 10× peak. 4 shares per payment on average, one of them our own fee. 17 rows in the payment database per payment: 3 changes of the payment, 4 split lines, 1 journal, 5 ledger lines, 2 for the outbox, 2 incoming events. Refunds are rare and not counted here. 4 status reads per payment. 500,000 partners look at their statement twice a day. 200,000 payouts on a normal night, 1M on the busiest, each with about 6 rows. 2 KB per payment with its journals, 150 B per share.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Payments | 10M ÷ 86,400 | 116/s; peak 1,160/s | The guest path is small |
| Row writes, payments | 17 × 1,160 | 19,700/s at peak | 8 shards, 2,460/s each |
| Row writes, shares | 3 × 1,160 | 3,480/s at peak | 4 shards, 870/s each |
| Reads: status, statements | (40M + 1M) ÷ 86,400 | 475/s; peak 4,750/s | The main copies can answer |
| Open shares | 30M a day × 20 days × 150 B | 600M rows, 90 GB | An index with open rows only |
| Payouts | 200,000 in 2 h; 1M in 8 h | 28/s; 35/s | The banks' limits decide |
| Marking shares at night | 30M ÷ 2 h | 4,170 rows/s | 4 shards, 1,040/s each |
| Provider reports at night | 10M × 5 rows ÷ 6 h | 2,300 rows/s | Load them after the peak |
| Storage | 10M × (2 KB + 450 B) | 24.5 GB a day, 8.9 TB a year; 27 TB with 3 copies | Monthly parts; archive after 13 months |
| Network | 1,160 × 10 KB | 12 MB/s (0.1 Gbit/s) | Not a problem |

**Decision:** Size the database for the payments. Design the payouts for safety, not for speed.

## 5. Core entities [13–16 min | 3 min]

**Say:** The split plan says who gets how much. We save it before the charge, and its amounts never change after that. When the money arrives, we write a journal. A journal is one event with money, and it has several lines. A plus means that somebody owes us or that we have it. A minus means that it belongs to somebody else, or that it's our income. The lines add up to zero. If they don't, money has appeared or disappeared.

A share is what we owe one partner from one journal. It can be negative, after a refund. A payout is one bank transfer with all shares that are due.

**Board:**

| Entity | Key | Notes |
|---|---|---|
| Split plan | `payment_id` | Partner, amount, date from which it's due |
| Journal | `journal_id` | For a payment: charge, refund, dispute, money received. For a payout: paid, or returned |
| Ledger line | `journal_id, line_no` | Account, amount, currency; never changed |
| Share | `party_id, journal_id, line_no` | Open, or part of a payout |
| Payout | `payout_id` | `READY → SENT → PAID`, `FAILED`, `UNKNOWN`, or `RETURNED` |

**Decision:** A payment status says what happened. Only the ledger says whose money it is. I need both.

## 6. APIs [16–20 min | 4 min]

**Say:** The order service sends the total and the split in one call. If the parts don't add up to the total, we refuse before we touch the card. The idempotency key comes from the order, so a repeated call can't charge twice. "Collect" is a separate call, because question 4 first holds the money and collects it only after the supplier has confirmed.

A refund must say from which partner the money comes. "Give the guest 1,200 back" isn't enough, because somebody has to pay for it. The last call is the partner's statement. It shows what's open, what's planned and what was paid.

**Board:**

```http
POST /v1/split-payments                                     Idempotency-Key: ord_5-pay
{"order_id":"ord_5","total_minor":1200000,"currency":"THB","card_token":"tok_9",
 "split":[{"party":"hotel_7","amount_minor":900000,"due_from":"2027-01-14"},
          {"party":"taxi_22","amount_minor":120000,"due_from":"2027-01-11"},
          {"party":"tax_th", "amount_minor": 60000,"due_from":"2027-02-01"},
          {"party":"us",     "amount_minor":120000}]}
202 {"payment_id":"pay_9","status":"PROCESSING"}
422 {"code":"SPLIT_DOES_NOT_ADD_UP","total_minor":1200000,"sum_minor":1190000}

POST /v1/split-payments/pay_9/collect                       Idempotency-Key: ord_5-collect

POST /v1/split-payments/pay_9/refunds                       Idempotency-Key: ref_2
{"from":[{"party":"taxi_22","amount_minor":120000}],"reason":"DRIVER_DID_NOT_COME"}
202 {"refund_id":"rf_31","status":"PROCESSING"}

GET /v1/partners/hotel_7/statement?month=2027-01
200 {"open_minor":2100000,"next_payout_on":"2027-01-15",
     "payouts":[{"payout_id":"po_1","amount_minor":5400000,"status":"PAID"}]}
```

**Decision:** No plan, no charge. We never collect money that we can't assign.

## 7. Database [20–24 min | 4 min]

**Say:** There are two different questions. "Is this payment complete?" needs all lines of one payment in one place. "What do we owe this hotel?" needs all shares of one partner in one place. One way of splitting the data can't serve both.

So I use two PostgreSQL databases. The payment database is split by payment. All lines of one journal are on one shard, so the split is one local transaction. The partner database is split by partner. The shares travel from the first to the second as events. The same share can arrive twice, but its key makes the second one harmless. Each database keeps its own journals. The payment database books what we owe. The partner database books what we have paid, because one payout covers many payments. Every night, I check the two against each other, for each partner: what we owe, minus what we have paid, must be exactly the shares that aren't paid yet.

**Board:**

```sql
-- payment database, split by payment_id; the ID starts with the shard number
payment(payment_id PK, order_id, total_minor, currency, state, idem_key UNIQUE)
split_line(payment_id, line_no, party_id, amount_minor, refunded_minor, due_from,
      PRIMARY KEY (payment_id, line_no))
refund(refund_id PK, payment_id, idem_key, lines, state,
       UNIQUE (payment_id, idem_key))          -- PENDING, DONE or REFUSED
journal(journal_id PK, payment_id, kind, reason, created_at)
ledger_line(journal_id, line_no, account, amount_minor, currency, PRIMARY KEY (journal_id, line_no))
inbox(event_id PK)      outbox(id PK, payload, published_at)

-- partner database, split by party_id
party(party_id PK, bank_ref, checked_at, hold_reason)
share(party_id, journal_id, line_no, amount_minor, currency, due_from, payout_id,
      PRIMARY KEY (party_id, journal_id, line_no))
                        -- small index: (party_id, currency, due_from) WHERE payout_id IS NULL
payout(payout_id PK, party_id, currency, pay_date, part, amount_minor, state, bank_ref,
      UNIQUE (party_id, currency, pay_date, part))
failed_payout_share(payout_id, journal_id, line_no, amount_minor)       -- what was inside a failed payout
payout_journal(journal_id PK, payout_id, kind, UNIQUE (payout_id, kind))      -- PAID, RETURNED
payout_line(journal_id, line_no, account, amount_minor, currency, PRIMARY KEY (journal_id, line_no))
```

The payment's shard is calculated from the order ID, so a repeated call always finds the same shard and the same key.

**Decision:** One database for "is it complete", one for "who gets it". An event connects them, and a nightly sum for each partner proves it.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw three paths. The first one is the guest's money. The order service sends the total and the split. My service checks the sum, saves the plan, and asks the payment gateway for one charge. The plan travels with the charge as a short text. So the provider has a copy that we can read after a disaster. The gateway is question 3: it talks to the card provider and takes care of missing answers. Later, it tells us "captured". Then one transaction writes the journal with all lines.

The second path is the partners' money. The outbox publishes the shares. The partner accounts save each one in the partner database. At night, the payout job looks for partners with due shares, creates one payout for each partner, and sends it to the bank. Partners can see all of that in their statement. They also enter their bank details there, and we check these before the first payout.

The third path is the proof. Each morning, the card provider and the banks send reports. The reconciliation compares every line with our books: did the provider really send us this money, and did the bank really pay this partner? What doesn't match becomes a task.

There's one box that I don't have: a big transaction manager over all of them. No bank would take part in it. The ledger does that job. It always knows what's still open.

**Board:** diagram 1.

![Split payment architecture: charge, shares, payouts and reconciliation](diagrams/08-architecture.png)

[Editable SVG](diagrams/08-architecture.svg)

**Decision:** The guest's path ends with the journal. Everything after that can be slow, and can be repeated.

## 9. Deep dives [31–37 min | 6 min]

### A. What "atomic" means here (3 min)

**Say:** Our example is a trip for 12,000 baht. The hotel gets 9,000, the taxi 1,200, the tax office 600, and we keep 1,200. When the gateway says "captured", one local transaction does everything: it saves the event, changes the payment, writes one journal with five lines, and puts one message with all shares into the outbox. If the server dies in the middle, none of it exists, and the event comes again. If it commits, all of it exists. So there's never a moment in which the hotel is in our books and the taxi isn't.

Percentages create fractions. So I round every share except ours, and our fee is the rest: the total minus all others. Then the sum is always exact.

**Board:**

| Journal for `pay_9`: charge | Baht |
|---|---|
| The card provider owes us | +12,000 |
| We owe the hotel, due from 14 January | −9,000 |
| We owe the taxi, due from 11 January | −1,200 |
| We owe the tax office, due from 1 February | −600 |
| Our fee | −1,200 |
| **Sum** | **0** |

### B. Pay each share once (3 min)

**Say:** For each partner, one transaction marks the due shares with a payout ID and creates the payout with their sum. A marked share is never picked again. So the job can crash and start again without paying twice. The same transaction locks the partner's row and copies the checked bank account into the payout. So a change of the bank details comes before it or after it, never in the middle.

Then we send it, with the payout ID as the key. "Paid" is clear. One transaction marks the payout as paid and writes its journal: we owe the hotel less, and our bank account has less. "Refused" is clear too: we note which shares were inside, they become open again, and the next try is a new payout with a new ID. No answer isn't clear. Then we ask the bank about this ID, and we wait, even if it takes a day. If the bank has never seen it, we send the same payout again, with the same ID. And there's a fourth case that people forget. A transfer can come back days after "paid", because the account was closed. So "paid" isn't the end. Then a second journal turns the first one around, and the shares become open again too.

**Board:**

```sql
-- one transaction on the partner's shard
SELECT bank_ref FROM party WHERE party_id = :p AND hold_reason IS NULL FOR UPDATE;     -- 0 rows: stop
WITH due AS (
  UPDATE share SET payout_id = :po
   WHERE (party_id, journal_id, line_no) IN (
         SELECT party_id, journal_id, line_no FROM share
          WHERE party_id = :p AND currency = 'THB' AND payout_id IS NULL AND due_from <= :today
          ORDER BY (amount_minor >= 0), amount_minor DESC LIMIT 10000)     -- refunds first
  RETURNING amount_minor)
INSERT INTO payout (payout_id, party_id, currency, pay_date, part, amount_minor, state, bank_ref)
SELECT :po, :p, 'THB', :today, :next_part, sum(amount_minor), 'READY', :bank_ref FROM due
HAVING sum(amount_minor) >= :smallest_payout;       -- 0 rows: too small or negative, ROLLBACK
```

| Journal for `po_1`: paid | Baht |
|---|---|
| We owe the hotel | +9,000 |
| Our bank account | −9,000 |
| **Sum** | **0** |

Together with the −9,000 from the charge, we owe the hotel nothing for this trip.

**Decision:** Mark and sum the same rows in one statement. If I read the sum first and mark later, a share could arrive in between.

## 10. Critical flow [37–42 min | 5 min]

**Say:** The order service sends 12,000 baht and four shares. We check the sum and save the plan. The gateway holds the money on the card, once. When all suppliers have confirmed, the order service says "collect". After "captured", one transaction writes the five lines. The order service hears "paid", and for the guest, the story ends here.

After the stay, the shares are due. The job creates payout one for the hotel, 9,000 baht, and the bank says "paid".

Now the failure. Payout two is for the taxi partner, 1,200 baht, and the bank refuses it. The account is closed. What do we undo? Nothing. The hotel keeps its money, and the guest had her ride. In our books, 1,200 baht for the taxi are simply open again. The partner gets a message and enters a new account. We check it and wait three days, because new bank details can also be a fraud. Then there's a new payout with a new ID.

This time, the bank doesn't answer. Now I don't create another payout. I ask the bank: "What happened to payout five?" It says "paid". So the taxi has nothing open any more. Only the tax is left, and it's due on the first of February. It took some days longer. But nobody was paid twice, and nobody had to repair our books by hand.

**Board:** diagram 2.

![One charge, four shares, and a payout that fails](diagrams/08-sequence.png)

[Editable SVG](diagrams/08-sequence.svg)

**Decision:** A failed payout is an open share, not a failed order. We go forward, never back.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** The first hot spot is our own fee account. Every payment writes a line to it, 1,160 a second. If I kept its balance in one row, all payments would wait for that row. So I only add lines. The balance of our own accounts is calculated later, because nobody has to decide anything with it in that second.

The second one is a very large partner. A hotel chain with 5% of all bookings gets half a million shares a day. Marking half a million rows in one transaction takes too long and blocks other work. So one payout has at most 10,000 shares, and this chain gets fifty payouts. They're numbered parts, and that's why `part` is in the unique key. A second run on the same day takes the next number.

The third limit is outside. Each bank has a daily end time and a request limit. So every bank has its own queue, and the largest and most urgent payouts go first. If one bank is slow, only its own queue grows.

If payments grow ten times, I add shards from a fixed day on. The order ID contains the day of the order. Older orders keep the old layout, and new orders use the new one. So no row moves, and a repeated call always finds the same shard.

**Decision:** Add lines, don't update balances. Cut very large payouts into parts.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** I don't cache amounts. A wrong balance on the screen creates a support call, and a wrong balance in a decision creates a loss. Statements come from the partner database directly.

What I do need is protection against repeats, because every connection here can repeat a message. The table shows them. The pattern is always the same: each action has a name that both sides know, and the receiver remembers it.

One more rule about events. The shares message contains the complete list of one journal, not single changes. And if the partner database was down for an hour, nothing is lost. The messages wait, and the payouts run at night anyway.

**Board:**

| Repeat | What makes it harmless |
|---|---|
| The order service asks twice | The same `idem_key` returns the same payment |
| "Captured" arrives twice | `inbox` knows the event ID |
| A shares message is read twice | The key `(party, journal, line)` exists already |
| The payout job runs twice | The shares already have a payout ID; the partner's row lets only one job in |
| We send a payout again after a crash | The bank knows the payout ID |
| The bank says "paid" twice | `UNIQUE (payout_id, kind)`: only one journal of each kind |
| Somebody clicks "refund" twice | The refund is saved with its key first, so the second click finds the first refund |
| Two people refund the same ride | `refunded_minor` can't be higher than this part of the trip |

**Decision:** Every step has its own ID, saved before the step happens.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** One row in this table isn't about technology. The most expensive attack on such a system is simple: somebody takes over a partner's account and changes the bank details one day before a large payout. So after a change, we wait three days, and we ask for a confirmation in a second way, for example by phone.

I'd watch five signals. For each partner, the difference between what we owe in the payment database, what we have paid, and the shares that are still open. It should be zero every morning. The age of the oldest payout without a clear result. The money that's due but not paid, by reason. The lines in the bank reports that match nothing. And the sum of negative balances, because this is money that partners owe us, and we may lose it.

**Board:**

| Failure | What happens |
|---|---|
| The tax service doesn't answer | No plan, so no charge. For known countries, we use the last approved table |
| The card is refused | Nothing was split; the order ends |
| The topic is down | Charges continue; the shares arrive later, before the night |
| One bank is down | Its payouts wait; other banks continue |
| A payout comes back after days | The shares are open again; the partner gets a message |
| Bank details were just changed | Payouts wait for 3 days and a second confirmation |
| Our payout account is almost empty | The largest payouts wait for a person; an alert goes to finance |

**Decision:** If the result is unclear, wait and ask. If it's clear and bad, make the share open again.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** Inside one payment, everything is strictly consistent. Between the two databases, it takes some seconds, and nobody sees that. With the banks, it takes days, and that's normal in this business. After losing a region, I stop all payouts first. Every payout is sent only after its copy has reached the second region. At night, nobody waits for that second. So the new region knows each payout that a bank can know, but maybe not the result. We ask the banks about all open ones, and only then we continue. A payout that's one day late is much better than a night of double payouts.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Payments, plans, journals | Synchronous standby in a second zone | 0 for a zone loss | 1–2 min per shard |
| The same, region lost | Background copy in another region | Seconds, filled from the provider, because each charge carries its plan | 15–30 min |
| Shares | The same two copies | Can be sent again from the payment database | 1 h |
| Payouts, region lost | Copied to another region before they're sent | 0 for sent payouts; the results are asked again | Next night, after the comparison |
| Reports from banks | Object storage in two regions | None needed: download again | Hours |

**Decision:** Collecting money comes back in minutes. Paying out waits until we're sure.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** The guest is charged once. In our own books, one transaction writes who owns every part of the money, and the lines add up to zero. After that, each partner is paid separately. A payout marks its shares, has its own ID, and is never sent under a new name while the result is unclear.

My three main decisions are one charge instead of many, a ledger instead of a status, and two databases: one by payment, one by partner. The bottleneck isn't the database. It's the banks, with their limits, their opening hours and their late answers. So every bank has its own queue.

The main trade-off is that "atomic" ends at our own door. For some days, one partner may be paid and another not. I accept that, because the books always show what's open, and because the guest never feels it.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on refunds after a payout, or on comparing with the bank?"

**Decision:** Close on the promise: charged once, split completely, paid once.

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: why not charge the card once for each partner?

**If asked:** "Wouldn't it be simpler to charge the card separately for the hotel, the taxi and the tax? Then nobody has to split anything."

**Answer to speak:** Then the guest's card has to say yes three times. The hotel's charge may work and the taxi's may be refused, and we have a half-paid trip. The guest sees three lines on her statement and wonders which one is real. And many providers take a fixed fee for each charge, so we pay it three times. With one charge, there's one clear yes or no, and the split happens in our own books, where we can use a transaction. I'd still use separate charges in two cases. The first is the law or a contract: the hotel itself must be the seller. The second is time: a deposit today, and the rest on arrival. But those are two payments on purpose, each with its own split.

**Deeper explanation:**

| | One charge, split inside | One charge per partner |
|---|---|---|
| Results for the guest | Paid or not paid | Paid, partly paid, not paid |
| Fee at 2% plus 10 baht each | 240 + 10 = 250 | 240 + 30 = 270 |
| Who carries refunds and disputes | We do, first | Each partner |
| Who holds the money until the stay | We do | Nobody |

The last two rows are the price of the simple design. If we hold other people's money, we may need a license, and rules may say how to keep it separate from ours. Legal and finance must confirm the model before we build it.

**Trade-off and limits:** One charge makes us responsible for the whole amount, also when a partner makes a mistake. We need contracts that say who pays in the end.

**Likely cross-question:** "Could you use two-phase commit for all partners?" No bank offers a "prepare" step that waits for our other partners. And even if one did, one slow partner would block the money of all others.

### Follow-up 2: a refund after the partner was paid

**If asked:** "The taxi never came, and the guest wants 1,200 baht back. But the taxi partner was paid yesterday. What do you do?"

**Answer to speak:** The guest gets her money now. She shouldn't wait because of our business with the partner. In our books, the refund is a new journal: the card provider gets 1,200 back from us, and the taxi partner owes us 1,200. For the partner, that's a share with a minus. The next payout adds up all shares. So if the partner has five new rides for 6,000, it receives 4,800, and the statement shows both numbers. If there are no new rides, the balance stays negative. After some weeks, we send an invoice. And if the partner disappears, it's our loss. That's why new partners get their money a bit later.

**Deeper explanation:** Save the refund and reserve the amount in one transaction, before calling the gateway. The key stops the same refund from running twice. The reserved amount stops two support agents from refunding the same ride with two different keys. So I reserve it on this part of the trip, not on the whole payment.

```sql
BEGIN;
INSERT INTO refund (refund_id, payment_id, idem_key, lines, state)
VALUES ('rf_31', 'pay_9', :key, :lines, 'PENDING')
ON CONFLICT (payment_id, idem_key) DO NOTHING;        -- 0 rows: a repeat, return that refund
UPDATE split_line s SET refunded_minor = refunded_minor + 120000
  FROM payment p                                      -- one update for each part of the refund
 WHERE s.payment_id = 'pay_9' AND s.line_no = 2 AND p.payment_id = s.payment_id AND p.state = 'CAPTURED'
   AND refunded_minor + 120000 <= amount_minor;       -- 0 rows: already refunded, ROLLBACK everything
COMMIT;
-- then ask the gateway to refund, with the key rf_31
-- "refunded": DONE, journal  provider -1,200, taxi +1,200, and a share of -1,200 for the taxi
-- "refused":  REFUSED, refunded_minor - 120000, and a task for support
-- both only while the refund is PENDING, so a repeated answer changes nothing
-- a crash before the call: a job finds refunds that are PENDING for a minute, and asks again with the same key
```

If the share was still open, the plus and the minus meet in the same payout, and the taxi gets nothing for this ride. The code is the same in both cases.

**Trade-off and limits:** The refund must say which partner pays. If the hotel says "it's the taxi's fault" and the taxi says "the hotel's", support needs a rule. Until then, we can book it on our own account.

**Likely cross-question:** "What about our fee and the tax?" The contract and the law decide that. The refund can have several lines, for example the taxi's 1,200, and our fee for that part.

### Follow-up 3: a dispute after the stay

**If asked:** "Two months after the stay, the guest's bank takes back the full 12,000 baht. Everyone has been paid. What happens?"

**Answer to speak:** The bank takes the money from us first, so we book it at once: the provider's account goes down by 12,000, and a special account called "in dispute" goes up. The partners' money isn't touched yet, because we don't know who is right. Then we have some days to send proof: the booking, the hotel's confirmation, the check-in. If we win, the money comes back, and we close the dispute account. If we lose, the contract decides. If the guest never got the room, the hotel pays, as a negative share. If the card was stolen, it's usually our loss, because checking the card was our job.

**Deeper explanation:** Travel has a special risk with time. Stripe's documentation says that a dispute usually comes within 120 days. For a reservation, this time generally starts at the date of the service, not at the payment. So a booking in January for August can still be disputed in December.

Three protections, from cheap to expensive:

1. Pay partners after the stay, not after the booking. This design already does it.
2. For new partners, keep 5% of each share until 120 days after the stay. It's one more share with a later date.
3. Ask for a deposit when a partner has many disputes.

With one dispute per thousand payments, we'd have 10,000 a day. So the proof must be collected automatically.

**Trade-off and limits:** Keeping money back hurts small hotels. I'd do it for new or risky partners only, and make the rule public in the contract.

**Likely cross-question:** "What if the guest already got a refund and also starts a dispute?" Then we could lose twice. So the dispute process first checks for a refund on this payment and sends it as proof.

### Follow-up 4: several currencies

**If asked:** "The guest pays in US dollars, and the hotel wants baht. How does your ledger handle that?"

**Answer to speak:** Dollars and baht are never in the same sum. A journal must add up to zero for each currency. So I add a special account called "exchange". On the dollar side, the provider owes us 342.86, and the exchange account gets minus 342.86. On the baht side, the exchange account gets plus 12,000, and the partners get their shares as before. Both sides are zero. The rate is saved with the payment. The exchange account now shows something useful: how many baht we still have to buy. Finance can do that once a day for all bookings together, instead of 100 times a second.

**Deeper explanation:** At 35.00 baht per dollar:

| Account | USD | THB |
|---|---|---|
| The card provider owes us | +342.86 | |
| Exchange | −342.86 | +12,000 |
| Hotel, taxi, tax, our fee | | −12,000 |
| **Sum** | **0** | **0** |

For a refund, the guest expects exactly 342.86 dollars, even if the rate has moved. The difference between the old and the new rate is our cost or our gain, and it gets its own line. It should never be hidden inside a partner's share.

**Trade-off and limits:** Between the booking and the payout, we carry the risk of the rate. With 20 days in between, it's worth asking finance about a margin or a fixed-rate contract.

**Likely cross-question:** "What about rounding?" It happens once, when we convert the total. The baht shares are whole amounts already. The rest of less than one cent goes to the exchange account.

### Follow-up 5: our books and the bank disagree

**If asked:** "In the morning, the bank says one number and your ledger says another. How do you find the reason?"

**Answer to speak:** I never compare only the totals, because two mistakes can hide each other. I compare line by line, with our own IDs. There are three lists: our ledger, the provider's report, and the bank statement. Almost everything matches automatically. The rest falls into a few groups. Most of it is only time: it's in today's books and in tomorrow's report. So I wait two days before anybody looks at it. Then come fees that are different from the plan, and money that we never heard about because an event was lost. And a few cases are really strange, and those go to a person. We never change an old line. A correction is a new journal, with a reason and a name.

**Deeper explanation:** Ten million payments a day are fifty million lines. If 0.01% of them stay open, that's 5,000 lines, or about 1,000 payments, each morning. Too many for people, so most need an automatic answer.

| What we see | Likely reason | Action |
|---|---|---|
| In our books, not in the report | The report is one day behind | Wait 2 days, then ask the provider |
| In the report, not in our books | We lost an event | Create the event again, the normal way |
| Same payment, other amount | The provider's fee | Journal "fee difference"; an alert if it repeats |
| Payout "paid" with us, "returned" at the bank | A closed account | `RETURNED`, the shares are open again |
| The same payout twice at the bank | Our bug, or the bank's | A person, immediately |

**Trade-off and limits:** Matching by amount and date is tempting when an ID is missing. But two guests can pay the same amount on the same day. So such a match is only a suggestion for a person.

**Likely cross-question:** "Who may write a correction?" One person proposes it, and another one approves it. The system can do it alone only for small, well-known types, up to a daily limit.

### Follow-up 6: build it, or use the provider's split?

**If asked:** "Payment providers offer marketplace products that split the money for you. Why would you build this yourself?"

**Answer to speak:** I wouldn't build all of it at the start. A provider can do the parts that are slow and full of rules: checking the identity of partners, storing their bank details, and paying them in many countries. That saves us a lot of time and legal work. But I'd keep our own ledger from the first day. The provider knows what it has moved. It doesn't know why the hotel gets 9,000, when it's due, or which refund belongs to which partner. And if we change the provider or add a second one, our books stay the same. Later, when we have many payouts in one country, we can connect a bank there directly. Only the last box in my picture changes.

**Deeper explanation:** Stripe's product for this is a good example. It can charge the guest on our account and then make separate transfers to several partners. Its documentation also shows what stays our job:

- A transfer fails if it's larger than our available balance, and it isn't tried again automatically. It can be tied to its charge to avoid that.
- A refund to the guest doesn't touch the transfers. We have to take the money back from the partners ourselves.
- Fees, refunds and disputes are taken from our balance first.

So even with such a product, somebody must know who is owed what. That's the ledger.

**Trade-off and limits:** The provider takes a fee for each partner and payout, and some countries or bank types aren't supported. I'd compare that with the cost of a team for payouts, licenses and support.

**Likely cross-question:** "When would you move away from it?" When its fees for one country are clearly higher than our own costs there, or when it can't pay partners in a country that we need.

## Sources and provenance

- **Prompt evidence:** the page linked at the top was read on 23 December 2026. It shows a level and an approximate month, and no note from the candidate. The demand for an "atomic" result is in the site's general text. See the [evidence ledger](evidence.md#8-marketplace-payment-splits).
- **Already in this playbook:** [the older answer on payment orchestration](../individual-solutions/round3/04-payment-orchestration-layer.md) and [Part B of the payments chapter](../08-round3-payments-and-orchestration.md#part-b--multi-party-payment-orchestration). This answer keeps their main position: one charge, balanced entries in our own ledger, and payouts that finish later. It adds the second database by partner, the payout transaction and the flow for a returned payout. They assume 100 million operations a day; here it's the ten million payments of question 3.
- **Checked while writing (25 December 2026), all from Stripe's documentation:** [separate charges and transfers](https://docs.stripe.com/connect/separate-charges-and-transfers) for what a provider's split does and doesn't do, [payouts](https://docs.stripe.com/payouts#payout-failures), where a failed payout can come back up to five more business days later, [how disputes work](https://docs.stripe.com/disputes/how-disputes-work) for the 120 days and the special rule for reservations, and [metadata](https://docs.stripe.com/api/metadata), with up to 50 keys of 500 characters each, for the copy of the split plan.
- **Tested on PostgreSQL 17:** the payout transaction with 120,000 shares, 2,000 refunds and two jobs at the same time (12 parts, every share once, the sum is exact), a change of the bank details during a payout, a payout that comes back, and two people who refund the same ride.
- **My own reasoning:** the two databases, marking and summing shares in one statement, the waiting time after new bank details, the numbers and the follow-up answers. None of it describes Agoda's real system.
