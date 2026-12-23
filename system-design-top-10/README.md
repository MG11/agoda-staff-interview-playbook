# Agoda system design: the top ten in study order

Ten system-design questions in the order I'd study them. Each answer fits one 60-minute interview: 15 timed steps, two diagrams, and four to six follow-up answers for deeper questions.

**The order is a recommendation.** It weighs how direct the evidence is, how well the topic fits a Staff backend role at a travel company, and how much new ground each question covers. It is not a measured frequency, and it does not predict your interview.

## Study order

| # | Question | Evidence | Most relevant report | Why it sits here | Answer |
|---|---|---|---|---|---|
| 1 | Flight search across 20–200 suppliers | **A** | Oct 2026, IC5 Backend Lead, and Jul 2026, Staff, Bangkok; both Round 3 | Two first-hand reports of the core travel problem | [Read](01-flight-search-aggregation.md) |
| 2 | Ticket and concert booking flash sale | **A** | Aug 2025, Staff, Bangkok, architecture round | The clearest test of correct booking under heavy load | [Read](02-ticket-booking-flash-sale.md) |
| 3 | Payment gateway for 10 million daily users | **A** | Aug 2026, Staff, Bangkok, Round 3 | Tests what you do when a payment result is unknown | [Read](03-payment-gateway-10m-dau.md) |
| 4 | Order orchestration | **B** | Jul 2026, Staff, round not stated | Joins inventory, payment and suppliers in one workflow | [Read](04-order-orchestration.md) |
| 5 | Hotel reservation and inventory search | **B** | Jun 2025, Senior, platform round | Agoda's main product; date ranges behave differently from seats | Not written yet |
| 6 | Multi-region failover and replication | **C** | A third-party guide only | Weakest evidence, but it decides the recovery section of every other answer | Not written yet |
| 7 | Dynamic pricing rules | **B** | Jul 2026, Staff, round not stated | Correctness of money without a money movement | Not written yet |
| 8 | Marketplace payment splits | **B** | Jun 2026, Staff, round not stated | Builds on question 3: one payment, several people to pay | Not written yet |
| 9 | Price tracking and alerts | **B** | Jun 2026, Staff, round not stated | Collection, time series and alert fan-out | Not written yet |
| 10 | URL shortener, deleted 30 days after last use | **A**, adjacent role | Mar 2024, frontend/full-stack, Bangkok, architecture round | Looks easy; the "last use" rule is the real question | Not written yet |

**Grades:** **A** means a candidate said this was asked in the architecture round. **B** means a candidate-submitted report where the round is not stated or was a different one. **C** means a third-party guide only.

So only questions 1, 2, 3 and 10 have a first-hand report from the architecture round, and question 10's is for a frontend role. Dates, links and everything the reports leave out are in the [evidence ledger](evidence.md), together with [the prompts that did not make the ten](evidence.md#prompts-that-are-not-in-the-ten) and why.

## How to use an answer

Every timed section has the same three parts:

- **Say** is what you speak. It is written to be read aloud.
- **Board** is what you write or draw. The JSON, SQL and tables are complete so that you can revise from them. In the interview, write about half.
- **Decision** is the point the section must leave behind. If you run short of time, say only this.

The **workload check** under each agenda counts the spoken words and estimates the writing time. It exists so that "60 minutes" is a claim you can check. Practice with a timer once; your own pace may differ.

The **revision appendix** is outside the 60 minutes. Use it for deeper questions, and read it the day before.

All traffic numbers, targets and product choices are practice assumptions unless the answer says a report stated them. In the interview, say "I'll assume" and then ask.

## Also practice: comparing two designs

One first-hand Staff report from Bangkok describes a Round 3 that compared supplied architectures, found bottlenecks and then designed an undisclosed product. It isn't one of the ten because there is no named system to design. Practice it after question 3 with [Compare architectures](../individual-solutions/round3/07-compare-architectures.md).

## Diagrams

Each diagram is a PNG so that it displays anywhere, with an editable SVG of the same name beside it in [`diagrams/`](diagrams/). Solid arrows are calls that wait for an answer. Dashed arrows are messages that don't.
