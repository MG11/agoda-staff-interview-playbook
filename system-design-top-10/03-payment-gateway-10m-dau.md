# 3. Payment gateway for 10 million daily users

> **Evidence: first-hand, Staff level, Round 3.**
>
> - **Best match:** [LeetCode 8487700](https://leetcode.com/discuss/post/8487700/), Staff, Bangkok, May 2026 according to its title, published 28 August 2026. Round 3 was a payment gateway for 10 million daily active users, with transactions, a Stripe-like provider and reconciliation. It gives no transaction rate.
> - **Supporting:** a Staff entry on Hello Interview from late November 2025 describes the same gateway. The page's general text about 10,000 transactions a second in daily batches is a different problem. See the [evidence ledger](evidence.md#3-payment-gateway-for-10-million-daily-users).
> - **Assumed here:** one payment per daily user, two providers, the latency targets and every product name.

**Prompt to practice:** Design a payment gateway for 10 million daily active users. It takes payments through an outside provider such as Stripe, handles failures safely, and reconciles its records with the provider and the bank.

**The answer in one line:** save every operation before sending it, treat a missing answer as unknown, and find the truth before doing anything else with that payment.

## 60-minute agenda

| Step | Time | Budget | Section | On the board |
|---|---|---|---|---|
| 1 | 00–02 | 2 min | Clarify scope | Gateway or processor, who calls us |
| 2 | 02–05 | 3 min | Functional requirements | Five requirements |
| 3 | 05–08 | 3 min | Non-functional requirements | Target table |
| 4 | 08–13 | 5 min | Capacity | Rate, provider calls, storage |
| 5 | 13–16 | 3 min | Core entities | Payment, operation, ledger |
| 6 | 16–20 | 4 min | APIs | Pay, capture, refund, webhook |
| 7 | 20–24 | 4 min | Database | Keys, shards, limits |
| 8 | 24–31 | 7 min | Architecture | Diagram 1 |
| 9 | 31–37 | 6 min | Deep dives | The missing answer; reconciliation |
| 10 | 37–42 | 5 min | Critical flow | Diagram 2, with a lost reply |
| 11 | 42–46 | 4 min | Scaling | Shards, slow providers |
| 12 | 46–50 | 4 min | Caching, events, repeats | Why a repeat is harmless |
| 13 | 50–54 | 4 min | Failures and signals | What fails, what to watch |
| 14 | 54–57 | 3 min | Consistency and recovery | RPO and RTO |
| 15 | 57–60 | 3 min | Recap and questions | Spoken summary |

<!-- workload -->
**Workload check:** about 1,950 words to say, or 15 minutes at 130 words a minute. Writing about half of the board text and drawing both diagrams adds an estimated 18 minutes. That leaves about 27 minutes for questions, pauses and redirection.

## 1. Clarify scope [00–02 min | 2 min]

**Say:** Four questions. Are we a gateway in front of providers like Stripe, or do we process cards ourselves? Do only our own booking products call us, or outside merchants too? Do we take the money at once, or reserve it first and collect it later? And how many of the ten million users actually pay each day? I'll assume a gateway in front of two providers, used by our own products. Reserve and collect are separate steps, because a hotel may not have confirmed the room yet. I'll assume one payment per daily user. That's probably high, but the design is the same from one million to thirty million a day.

**Board:**

- In scope: authorize, capture, void, refund, status, provider events, reconciliation.
- Out of scope: paying hotels (question 8), currency exchange, subscriptions, the bank's own systems.
- Rule that must never break: one intended payment never takes money twice.

**Decision:** The hard part isn't the traffic. It's knowing what happened when an outside company doesn't answer.

## 2. Functional requirements [02–05 min | 3 min]

**Say:** I'd keep five. The third one is unusual but important: "we're still checking" is a real status. If we show "failed" when we don't know, the customer pays again, and now we have two charges. I'd leave out fraud scoring details and assume a risk service gives us a yes, a no or "ask for more proof".

**Board:**

1. Take a payment with a card token: reserve now and collect later, or both at once.
2. Void a reservation; refund all or part of a payment.
3. Show the true status at any time, including "still checking".
4. Receive the provider's events and recover any missing answer.
5. Every day, compare our records, the provider's report and the bank.

**Decision:** Unknown is a status we store and show, not an error we hide.

## 3. Non-functional requirements [05–08 min | 3 min]

**Say:** Speed is not the strongest target. The strongest is that a retry or a failover never charges twice. The next one is that no captured payment stays invisible to us for more than a day, even if every message about it was lost. For availability, I'd report two numbers. Our API can be up while a provider is down, so "we accepted the request" and "the payment succeeded" must be measured separately.

**Board:**

| Property | Target (assumed) |
|---|---|
| Double charge | 0 caused by a retry or a failover |
| Lost payment | Every captured payment is in our ledger within 24 hours |
| API availability | 99.99%, about 4 minutes a month |
| Added latency | p95 ≤ 300 ms on top of the provider's own time |
| Consistency | Strong within one payment; dashboards may lag by seconds |
| Audit | Every money change is a permanent record |
| Card data | Card numbers never reach ordinary services or logs |

**Decision:** Correct money first, then availability, then latency.

## 4. Capacity [08–13 min | 5 min]

**Say:** Ten million payments a day is 116 a second, or 1,160 at a tenfold peak. That's a modest number for a database. Each payment needs two provider calls, one to reserve and one to collect, so about 2,300 calls a second at peak. If a provider takes one second, 2,300 calls are open. If it slows to five seconds, that becomes 11,600. So a slow provider can hurt us more than our own traffic can, and I need a limit per provider.

Storage grows by about 50 GB a day. The most interesting number is the last one. If only one payment in a thousand has no clear answer, that's 10,000 a day. People can't fix that by hand, so recovery must be automatic.

**Board:** 10M payments a day, 10× peak. Per payment: 2 provider calls, 5 status reads, 5 KB stored, and 22 row writes: 4 for keys, 4 for the payment, 4 for its two operations, 2 for the ledger, 4 for the outbox, 4 for provider events. 5 KB per request in, 2 KB per status answer out.

| Quantity | Calculation | Result | What it decides |
|---|---|---|---|
| Payments (writes) | 10M ÷ 86,400 | 116/s; peak 1,160/s | Throughput isn't the hard part |
| Status reads | 50M ÷ 86,400 | 579/s; peak 5,790/s, or 724/s per shard | The primary answers, so a status is never old |
| Provider calls | 1,160 × 2 | 2,320/s | Limits agreed per provider |
| Calls open at once | × 1 s; × 5 s when slow | 2,320; 11,600 | A cap per provider |
| Rows written | 1,160 × 22 | 25,500/s | 8 shards, about 3,200/s each |
| Storage | 10M × 5 KB × 365 | 50 GB a day; 18 TB a year; 55 TB with 3 copies | Monthly partitions |
| Network | in: 1,160 × 2 × 5 KB; out: 5,790 × 2 KB | 11.6 MB/s each (93 Mbit/s) | Not a concern |
| Unclear results | 10M × 0.1% | 10,000 a day | Automatic recovery |

**Decision:** A few database shards are enough. The effort goes into recovery and into protecting ourselves from slow providers.

## 5. Core entities [13–16 min | 3 min]

**Say:** I separate the payment from its operations. The payment says what we intended and how much money has moved. An operation is one request to a provider: authorize, capture, void or refund. Each operation has its own ID, and that ID is the key we send to the provider.

Money facts only move forward. A captured payment can't become "failed" later; it can only be refunded. An operation, on the other hand, can be unknown. That's a normal state with its own recovery.

**Board:**

| Entity | States | Notes |
|---|---|---|
| Payment | `CREATED → AUTHORIZED → CAPTURED → PARTLY_REFUNDED → REFUNDED`; or `DECLINED`, `VOIDED`, `EXPIRED` before money moves | Amounts: authorized, captured, refunded |
| Operation | `PENDING → SUCCEEDED`, `FAILED` or `UNKNOWN` | One request to one provider |
| Ledger entry | Never changed or deleted | Debits equal credits, per currency |
| Provider event | Saved once per event ID | Proof of what the provider told us |
| Difference | `OPEN → EXPLAINED` or `FIXED` | Found by reconciliation; has an owner and an age |

**Decision:** Payment state answers "how much money moved?". Operation state answers "do we know yet?".

## 6. APIs [16–20 min | 4 min]

**Say:** Every call that can move money needs an idempotency key. The payment ID is calculated from the caller and that key, so the same request always gets the same ID, whichever server handles it. Capture, void and refund have their own keys, because a booking can be refunded twice in two parts. If we don't know the result, we return 202 and the client reads the status or waits for our event. The card number never appears in this API.

**Board:**

```http
POST /v1/payments                    Idempotency-Key: bk_77-pay-1
{"order_ref":"bk_77","amount_minor":1200000,"currency":"THB",
 "card_token":"tok_9","capture":"LATER"}
201 {"payment_id":"p3_8f2c","status":"AUTHORIZED",
     "auth_expires_at":"2027-01-16T09:00:00Z"}
202 {"payment_id":"p3_8f2c","status":"PROCESSING"}        we don't know yet
422 {"code":"PAYMENT_DECLINED","can_retry_same_card":false}

POST /v1/payments/p3_8f2c/captures   Idempotency-Key: bk_77-cap-1
{"amount_minor":1200000}
202 {"status":"PROCESSING"}

POST /v1/payments/p3_8f2c/void       Idempotency-Key: bk_77-void-1
202 {"status":"PROCESSING"}      409 {"code":"CAPTURE_STARTED"}, and a capture gets 409 VOID_STARTED

POST /v1/payments/p3_8f2c/refunds    Idempotency-Key: bk_77-ref-1
{"amount_minor":400000,"reason":"ONE_NIGHT_CANCELLED"}

POST /v1/provider-events/stripe      signed by the provider
{"id":"evt_5","type":"captured",
 "metadata":{"payment_id":"p3_8f2c","op_id":"op_2"}}
200                                  as soon as the event is saved; it is applied afterwards
```

Key errors: `400` missing key, `422` same key with a different body, `409` first request still running, or this order already has an open payment under another key. If the bank asks the customer for more proof, the answer contains `next_action`.

**Decision:** The caller's key gives one payment. Our operation ID gives one effect at the provider.

## 7. Database [20–24 min | 4 min]

**Say:** I'd use PostgreSQL. A payment change, its ledger entries and its outgoing message must be saved together or not at all, and that's a transaction. I'd start with eight shards. The shard is chosen by the caller and its order reference, and the shard number is part of the payment ID. So a retry always lands on the same shard, where a unique rule catches it. A second rule allows only one open payment per order. So even a retry with a new key can't start a second charge. Provider events find their shard the same way: every request we send carries the payment ID and the operation ID as metadata, and the event brings them back. The limits on captures and refunds are database checks, and we reserve the amount before we call the provider. So two refunds at the same moment can't both use the last hundred baht. If a call clearly fails, the same transaction gives the amount back. And a capture and a void exclude each other: while one of them is open, the other one is refused.

**Board:**

```sql
payment(payment_id PK, caller_id, order_ref, currency, status, provider,
        authorized_minor, captured_minor, capture_pending_minor,
        refunded_minor, refund_pending_minor, void_pending, auth_expires_at, version,
        UNIQUE (caller_id, order_ref) WHERE status NOT IN ('DECLINED','VOIDED','EXPIRED'),
        CHECK (captured_minor + capture_pending_minor <= authorized_minor),
        CHECK (refunded_minor + refund_pending_minor <= captured_minor),
        CHECK (NOT void_pending OR captured_minor + capture_pending_minor = 0))
idempotency(caller_id, idem_key, request_hash, payment_id, response,
        PRIMARY KEY (caller_id, idem_key))
operation(op_id PK, payment_id, type, amount_minor, provider, provider_ref,
        state, next_check_at)                    -- index (state, next_check_at)
ledger_entry(journal_id, line_no, account, debit_minor, credit_minor, currency,
        PRIMARY KEY (journal_id, line_no))
provider_event(provider, event_id, payment_id, payload, processed_at,
        PRIMARY KEY (provider, event_id))        -- index on rows not processed yet
outbox(id PK, payment_id, type, payload, published_at)
```

`shard = hash(caller_id, order_ref) mod 8`; `payment_id = shard + hash(caller_id, idem_key)`. For a payment, `op_id = hash(caller_id, order_ref, attempt number)`; for a capture, void or refund, it uses the key of that call. A deposit and the rest are two order references.

**Decision:** IDs are calculated, not random, so a retry after a crash sends the provider the same key as before.

## 8. Architecture [24–31 min | 7 min]

**Say:** I'll draw the payment path left to right. The browser sends the card number straight to a token vault, inside a field that the vault serves. Our booking services only ever see a token. That keeps most of our systems away from card data and its rules.

A booking service calls the Payment API with a key. The API saves the payment and a pending operation. Then the router asks the risk service and chooses a provider. The adapter for that provider gets the card from the vault and makes the call.

Now the part people forget: how we learn the result. There are three ways. The first is the direct reply. The second is a signed event from the provider. Our webhook receiver saves it, answers 200, and applies it right after. The third is the settler, a worker that looks for operations with no answer and asks the provider. All three write through the same conditional update, so the order doesn't matter.

Results leave through the outbox to an events topic, and booking services listen there. Finally, once a day, the reconciler reads the provider's report and the bank statement and compares them with our ledger.

**Board:** diagram 1.

![Payment gateway architecture: payment path, three ways to learn a result, and daily reconciliation](diagrams/03-architecture.png)

[Editable SVG](diagrams/03-architecture.svg)

**Decision:** Three independent ways to learn the truth, and one rule for writing it down.

## 9. Deep dives [31–37 min | 6 min]

### A. The answer that never comes (3 min)

**Say:** Each operation is saved as PENDING before we call. So a crash can't leave a charge that we don't know about. Then there are two kinds of unclear result, and both are saved as UNKNOWN.

The first is no answer at all. The settler looks up the operation. If it can't, it sends the same request with the same key. The provider returns its first result, or runs the request once, so it can't charge twice. That's safe only while the provider remembers the key. Stripe, for example, can forget a version 1 key after 24 hours, so after that we only look up.

The second is a 500. The money may have moved before the error. Here the same key doesn't help, because Stripe stores the 500 and simply repeats it. So we look up the payment, or wait for the provider's event.

While an operation is unknown, we never try the second provider. It doesn't know about the first one, and both could take the money.

**Board:**

| What happened | What we know | Next step |
|---|---|---|
| Couldn't connect | Nothing was sent | Retry, or use the other provider |
| Clear decline | No money moved | New operation with a new key, if the decline allows it |
| No answer (timeout) | Nothing for certain | `UNKNOWN`: look up, or resend the same key within 24 hours |
| A `5xx` answer | Nothing for certain | `UNKNOWN`: look up, or wait for the event. The same key only repeats the error |
| Unknown for 24 hours | Nothing for certain | Look up only; open a case for a person |

### B. Reconciliation (3 min)

**Say:** Reconciliation finds what everything else missed. It compares three records. First, our ledger with the provider's report, line by line, matched on our operation ID, amount and currency. Second, the provider's report with the bank. The provider pays us one net amount per day, so here I compare the batch total after fees with one line on the bank statement.

Each difference becomes a record with a type, an owner and an age. Some fix themselves. If the provider shows a capture that we marked unknown, we apply it through the same rule as a webhook. Others need a person. The other direction needs patience. If we have a payment that isn't in the provider's file, it may be in tomorrow's, because it was made just before midnight. So I wait for two files before I call it missing.

**Board:**

| Difference | Likely cause | What happens |
|---|---|---|
| The provider has it, we don't | Lost reply and lost event | Applied automatically, then counted |
| We have it, the provider doesn't | A late file, or a wrong fix | Wait for the second file, then Finance |
| Amounts differ | Fee, exchange rate, partial capture | Small and explained: book it. Otherwise Finance |
| The provider paid, the bank didn't | Payout delayed | Treasury, after the due date plus two days |
| Two captures for one order | A bug | Page someone now, refund one |

**Decision:** The gateway is correct because it can prove what happened, not because nothing ever fails.

## 10. Critical flow [37–42 min | 5 min]

**Say:** A guest books a room for 12,000 baht. We save the payment and operation one as pending, and then we authorize. The provider approves and says the reservation is valid for seven days. We save that and return AUTHORIZED. When the hotel confirms the room, the booking service asks us to capture. We save operation two as pending and call the provider.

Now the failure. The provider takes the money, but its reply is lost. We save UNKNOWN and return "processing". A few seconds later the provider's event arrives. We save it and answer 200. Right after that, one transaction marks the operation as succeeded, moves the payment to CAPTURED, writes balanced ledger entries, and marks the event as processed. If the event were lost too, the settler would ask the provider and make the same update. Whichever comes second changes nothing. The booking service hears about it through our own event.

**Board:** diagram 2.

![Payment sequence with a lost capture reply](diagrams/03-sequence.png)

[Editable SVG](diagrams/03-sequence.svg)

**Decision:** Every path to a result ends in the same conditional update, so it can be applied only once.

## 11. Scaling and hot spots [42–46 min | 4 min]

**Say:** The API has no state, so I add servers. The data is split by payment, and one payment never needs two shards. Eight shards give about 3,200 row writes a second each at peak, with room to grow.

The first bottleneck is outside: a provider that slows down. At five seconds per call, 11,600 calls would be open and every server would be waiting. So each provider has its own pool, for example 4,000 open calls. When the pool is full, or errors rise, a circuit breaker opens. New payments then go to the other provider. Payments that already started stay where they are.

A large refund day is the other peak, for example when an airline cancels a hundred flights. Refunds aren't urgent to the second, so they go through a queue at a steady speed and don't block people who are paying.

**Decision:** Move new payments away from a sick provider. Never move a payment that is already in progress.

## 12. Caching, events and repeats [46–50 min | 4 min]

**Say:** I'd cache only settings: routing rules, limits and provider configuration, each with a version. I never cache a payment's state as the truth, because an old answer here costs money.

Our events go through the outbox, at least once. Provider events come in at least once too, and in any order. So I don't trust order. I check whether the change is allowed from the current state. If "captured" arrives before "authorized", I apply both facts, because a capture proves that there was an authorization.

**Board:**

| Repeat | What makes it harmless |
|---|---|
| The caller retries | `PRIMARY KEY (caller_id, idem_key)` returns the stored response |
| The caller retries with a new key | One open payment per order, so it gets the first one back |
| Capture and void at the same moment | Both change the payment's row first; the second one sees the first and gets `409` |
| We resend to the provider | Same `op_id`, so the provider runs it only once |
| The provider's event comes twice | `PRIMARY KEY (provider, event_id)` |
| The event and the settler both report success | `UPDATE … WHERE state IN ('PENDING','UNKNOWN')` changes a row only once |
| The booking service gets our event twice | It keeps the last `version` for each payment |

**Decision:** I can't deliver a message exactly once. I can make its effect happen once.

## 13. Failures and signals [50–54 min | 4 min]

**Say:** The rule for our own database is strict: if we can't save an operation, we don't call the provider. A refused payment is better than a payment we can't remember.

I'd watch six signals. The approval rate per provider, card type and country, because a drop there is lost business even when nothing is "down". The number of unknown operations and the age of the oldest. Declines after a retry. Ledger entries that don't balance, which must be zero. Open differences by age. And our own API's error rate. The first signal I'd page on is the oldest unknown operation passing 15 minutes, because behind it is a customer who doesn't know whether they paid.

**Board:**

| Failure | What we do |
|---|---|
| A provider is slow or down | Open its breaker, send new payments to the other one, keep settling the old ones |
| Our database shard fails | Its payments pause for 1–2 minutes; the other seven shards continue |
| Provider events stop arriving | The settler finds the results, a little later; alert on silence |
| The events topic is down | Payments still complete; callers read the status; the outbox catches up |

**Decision:** Fail before the money moves, or finish the story afterwards. Never forget in between.

## 14. Consistency and recovery targets [54–57 min | 3 min]

**Say:** One payment has one home shard in one region, and its changes are strictly ordered. I don't let two regions write the same payment. Inside the region, a commit waits for a second zone, so losing a zone loses nothing. Across regions, the copy is a second or two behind. If the region is lost, those last seconds are missing from our side but not from the provider's. So after the switch we ask the providers for every operation of the last 15 minutes and fill the gap before our settler sends anything again.

**Board:**

| Data | Copies | RPO | RTO |
|---|---|---|---|
| Payments, ledger, keys | Synchronous standby in a second zone | 0 for a zone loss | 1–2 min per shard |
| The same data, region lost | Asynchronous copy in a second region | Seconds, refilled from the providers | 15–30 min |
| Routing settings | Every server keeps the last version | Not needed | None |
| Provider and bank files | Object storage in two regions | Minutes | Re-download |

**Decision:** The provider is our second copy of the truth. That's what makes a small RPO acceptable.

## 15. Recap and questions [57–60 min | 3 min]

**Say (1 minute):** The gateway saves each operation before it calls a provider. The answer can come back in three ways: the direct reply, a signed event, or our settler asking for it. All three use one conditional update, so the effect happens once. Once a day, we compare our ledger with the provider and the bank, and every difference gets an owner.

My three main decisions are to separate payments from operations, to calculate IDs so that a retry always carries the same key, and never to switch providers while a result is unknown. The bottleneck is a slow provider. I handle it with a separate pool and a breaker for each one.

The main trade-off is patience. When a provider doesn't answer, one customer may see "processing" for a few minutes, although another provider is healthy. I accept that, because the alternative is charging twice.

**Then (2 minutes):** take questions. If there are none, offer one: "Would you like to go deeper on reconciliation or on losing a region?"

**Decision:** End on the rule: a timeout is not a "no".

---

# Revision appendix: follow-ups (outside the 60 minutes)

### Follow-up 1: why not use the second provider?

**If asked:** "Provider A timed out. Provider B is healthy. Why don't you just send the payment there?"

**Answer to speak:** Because a timeout doesn't tell me that A did nothing. A may have charged the card and lost the reply. B knows nothing about A, so it would happily charge the card again. No shared key works across two companies. So I split the cases. If I couldn't even connect, nothing was sent, and B is safe. If A clearly declined, B is allowed, if the type of decline permits a retry. If A timed out after I sent the request, the payment stays with A until I know. Meanwhile, all new payments can go to B. So one customer waits a few minutes, but the business keeps running, and nobody pays twice.

**Deeper explanation:** You can shorten the wait. Ask A to cancel the payment. If the cancel succeeds, A can never charge it later, and B becomes safe. If A says it was already captured, you're done. If A can't be reached at all, set a limit that fits the product. For a hotel booking, hold the room for 15 minutes and tell the guest. After that, let a person decide.

**Trade-off and limits:** I lose some sales during a long outage, because those customers may give up. The number is small: only payments that were in the air at the start of the outage. At 2,300 open calls, that's about two seconds' worth of payments.

**Likely cross-question:** "What if the business insists on trying B?" Then I'd ask for a written policy: the maximum amount, automatic detection of double captures through the order reference, and an immediate refund. It's a business risk with a known cost, not a technical trick.

### Follow-up 2: events that arrive early, twice or out of order

**If asked:** "The provider's webhook arrives before your own API call has returned. Then it arrives again. What happens?"

**Answer to speak:** Nothing bad, because the event finds a row that already exists. We saved the operation as PENDING before calling the provider, and the event carries our payment ID and operation ID. So the event can finish the operation even if the direct reply is still on its way. When the reply arrives later, its update finds the operation already succeeded and changes nothing. The second copy of the event is stopped by its event ID, which we store before we answer the provider. If events come in the wrong order, I don't compare timestamps. I check whether the new fact is allowed from the current state, and I keep the furthest state.

**Deeper explanation:**

```text
receive(event):
  verify the signature on the raw body, else 400
  shard = the shard number inside metadata.payment_id
  INSERT provider_event(provider, event_id, payment_id, payload)   -- repeat: return 200, stop
  return 200                                           -- fast; the work happens next
process(event), in one transaction on that shard:
  UPDATE operation SET state = :s, provider_ref = :ref   -- SUCCEEDED or FAILED, from the event's type
   WHERE op_id = :op AND state IN ('PENDING','UNKNOWN')
  1 row, SUCCEEDED: pending amount -> done, add ledger entries, add an outbox row
  1 row, FAILED:    give the pending amount back, add an outbox row, no ledger entry
  UPDATE provider_event SET processed_at = now()       -- also for 0 rows and for other types
```

Stripe's documentation says that order isn't guaranteed, that duplicates happen, and that failed deliveries are retried for up to three days. If we were down for longer, the settler and the daily report still find everything.

**Trade-off and limits:** Answering before processing means that a crash in between leaves saved events that nobody has handled. A small job looks for events that still have no `processed_at` after one minute and processes them again. That's safe, because the update changes a row only once.

**Likely cross-question:** "What if the event has no payment ID?" We always send it as metadata, so that would be strange. I'd save the event on a shard chosen by its event ID, search all eight shards for the provider's reference, and alert if nothing matches. It may be a charge that we didn't start.

### Follow-up 3: our ledger and the provider disagree

**If asked:** "Reconciliation says the provider captured 12,000 baht that you don't have. Walk me through it."

**Answer to speak:** If the provider shows a capture, I believe it at once. I look for our operation. Usually I find it in the UNKNOWN state: the reply and the event were both lost. Then the fix is automatic. We apply the capture through the same rule as a normal event, the ledger gets its entries, and the booking service is told. If there's no operation at all, that's serious. Somebody charged through our account outside this system. I'd stop, open a case and involve Finance and Security, not write an entry to make the numbers match. The opposite case needs patience. If we have a capture and the file doesn't, it may be in tomorrow's file, so I wait for one more.

**Deeper explanation:** What the ledger looks like for this payment:

| Step | Debit | Credit | Amount |
|---|---|---|---|
| Capture | Owed to us by the provider | Owed to the hotel booking | 12,000 |
| Payout arrives | Bank | Owed to us by the provider | 11,640 |
| Fee | Provider fees | Owed to us by the provider | 360 |

After all three, "owed to us by the provider" is zero for this payment. If it isn't zero after the due date, something is missing. That one account is the fastest health check for the whole gateway.

The size of the job: 20 million lines a day. Split them by a hash of the operation ID over 16 workers. At 5,000 lines a second each, the comparison takes about four minutes.

**Trade-off and limits:** Reconciliation is only as good as the provider's file. It finds problems a day later, so it's the safety net, not the main method.

**Likely cross-question:** "Can you do it more often?" Yes. Many providers have an API that lists recent charges. I'd compare the last hour every 15 minutes and keep the daily file as the final word.

### Follow-up 4: the capture fails after the room is confirmed

**If asked:** "The hotel confirmed the room, but the capture fails. Now what?"

**Answer to speak:** We've made a promise to the guest and to the hotel, so I try to save the payment before I cancel anything. First, I make sure it really failed and isn't unknown. If it's a soft decline, such as the bank being unavailable, I try again later with a new operation and a new key. The old key would only repeat the old answer. If the reservation of the money has expired, I authorize again. If the card is refused for good, we ask the guest for another card, with a clear deadline. Only when that deadline passes do we cancel the room. That deadline must be before the hotel's free-cancellation limit, or we pay for the room ourselves.

**Deeper explanation:** Card reservations don't last long. Stripe lists seven days for most online card payments. We store `auth_expires_at` for each payment, and a scanner handles anything that expires within 12 hours: capture it, or authorize again.

For a stay that is three months away, don't reserve money at all. Save the card with the guest's permission, and charge it a few days before the free-cancellation deadline. If that charge fails, there is still time to ask for another card.

**Trade-off and limits:** Collecting at the time of booking is much simpler, and it's right for non-refundable rates. Collecting later is friendlier to guests and brings more bookings, but it needs all of these recovery steps.

**Likely cross-question:** "Who decides the deadline?" Product and Finance, using the hotel's contract. Engineering makes it a setting and makes sure that it's always earlier than the cancellation limit.

### Follow-up 5: the region fails with payments in the air

**If asked:** "Your main region dies at peak with two thousand payments in progress. What happens to them?"

**Answer to speak:** Some of them were charged, and the new region may not know it yet. The copy is one or two seconds behind. So the order of steps matters. First, we make sure the old region can't write any more. Then we promote the copy, ask each provider for everything from the last 15 minutes, and fill in what's missing. Callers may retry before we finish, and that's safe, because the operation ID is calculated from the order. Even if the new region has never seen the payment, it sends the same provider the same key, so the provider can't charge again. If I'm not sure which provider had it, the caller hears "processing" until the comparison is done.

**Deeper explanation:**

1. Fence: wait until the old region's permission to write has run out, because we may not be able to reach it. Then raise the writer epoch, so its late messages are refused. [Question 6](06-multi-region-failover.md#9-deep-dives-3137-min--6-min) shows how.
2. Promote the copy, and open it for new payments. We don't have to repair first, as we do for hotel rooms in question 6: a new payment doesn't depend on the missing ones, but a free room does.
3. For each provider, list all operations since "last copied time minus 15 minutes". Compare by the payment ID and operation ID in the metadata.
4. Insert missing payments and operations, then hand everything PENDING to the settler.
5. Allow refunds for that period only after this comparison, because a refund needs the full history.

At peak, two seconds of lag is about 2,300 payments and 4,600 operations. The comparison takes minutes, not hours.

**Trade-off and limits:** It depends on sending the retry to the **same provider** with the same key. So the routing choice must be repeatable: it's calculated from the payment and the version of the routing rules, not picked at random. If the rules or a breaker changed in the last minutes before the failure, a repeat could go to the wrong provider. Then I look up the order at both. An empty answer isn't proof, because the first request may still be on its way. So this caller gets `202`, and we continue after step 3.

**Likely cross-question:** "Why not copy synchronously to the second region?" It would make the RPO zero, but every commit would wait for another region. With a second region a few milliseconds away, I'd do it. Across an ocean, I wouldn't.

### Follow-up 6: ten times the payments

**If asked:** "You grow to 100 million payments a day. What breaks first?"

**Answer to speak:** The payment rows scale well, because each payment lives on one shard. I'd go from 8 shards to about 80. What breaks is anything that all payments share. The best example is a balance. If every capture updates one row called "owed to us by provider A", that row gets up to 11,600 updates a second, and one row can't do that. So I never keep a live balance in one row. Each capture only adds ledger entries, and a job adds them up per shard every minute. The second problem is the provider's own limit. At 23,000 calls a second, I'd need more provider accounts and an agreement about peaks.

**Deeper explanation:**

| Part | Today | 10× | Change |
|---|---|---|---|
| Peak payments | 1,160/s | 11,600/s | 80 shards; the shard number is already in the ID |
| Provider calls | 2,320/s | 23,200/s | More providers or accounts, spread by country |
| Ledger | 18 TB a year | 180 TB a year | Keep 90 days in the database, older months in columnar files |
| Report lines a day | 20M | 200M | 64 workers at 10,000 lines/s: about 5 minutes |
| Unclear results a day | 10,000 | 100,000 | The settler scales with shards; people see only what's older than 24 hours |

Adding shards: new payments use the new layout, and old ones stay where they are, because the shard number is in the ID. One trap is a retry that arrives after the change. It would be sent to a different shard, where the unique rule can't see the first request. So before creating a payment, I also look for its order reference in the old shard. That's one cheap read, and I'd never switch it off: the provider forgets our keys after some time, but a caller can still retry. And during the change itself, new payments wait some seconds until all requests with the old layout are finished. Otherwise, the look could miss a payment that isn't saved yet. The operation ID doesn't include the shard, so even a mistake here sends the provider the same key.

**Trade-off and limits:** Balances are up to one minute old. That's fine for reports. For a decision such as "may we pay this out?", read the entries of that one account directly.

**Likely cross-question:** "Why not a distributed SQL database?" It's a fair choice at that size, because it moves data between nodes by itself. I'd compare its commit latency and cost with 80 PostgreSQL shards. The design above the database doesn't change.

## Sources and provenance

- **Prompt evidence:** the reports linked at the top, read on 23 December 2026 in an authorized browser session. Details and limits are in the [evidence ledger](evidence.md#3-payment-gateway-for-10-million-daily-users).
- **Already in this playbook:** [the longer payments chapter](../08-round3-payments-and-orchestration.md) and [the gateway walkthrough](../individual-solutions/round3/05-payment-gateway-10m-dau.md). This answer keeps their rules for money states and retry keys. The walkthrough assumes three payment attempts per user per day; this answer assumes one, like the chapter. Say which one you use.
- **Checked while writing (23 December 2026):** Stripe's pages on [idempotent requests](https://docs.stripe.com/api/idempotent_requests), [low-level errors](https://docs.stripe.com/error-low-level), [webhooks](https://docs.stripe.com/webhooks) and [authorization holds](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method). They support the 24-hour key rule, treating a `500` as unknown, the stored `500` that a repeated key returns, unordered and repeated events, and the seven-day window. The [capture](https://docs.stripe.com/api/payment_intents/capture) and [metadata](https://docs.stripe.com/api/metadata) pages (24 December 2026) show that a request can carry our own IDs. Other providers differ, so check the contract.
- **Tested on PostgreSQL 17:** four parallel calls with one key, three keys for one order, a capture that is reported four times, a failed capture that is told twice, a capture against a void, and parallel refunds. I also simulated 100,000 payments that were lost with a region. When every fifth caller retried with a new key, about 20% were charged twice as long as the provider's key came from the caller. With the key from the order, and "processing" when we aren't sure, none was.
- **My own reasoning:** the calculated IDs, the settler, the recovery order after losing a region, the numbers and the follow-up answers. None of it describes Agoda's real system.
