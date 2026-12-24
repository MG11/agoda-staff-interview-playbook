# Agoda system design: the top ten in study order

Ten system-design questions in the order I'd study them. Each answer fits one 60-minute interview: 15 timed steps, two diagrams, and four to six follow-up answers for deeper questions.

**The order is a recommendation.** It weighs how direct the evidence is, how well the topic fits a Staff backend role at a travel company, and how much new ground each question covers. It is not a measured frequency, and it does not predict your interview.

## Question, date, location and source

| # | Question | Date | Level and location | Round | Source | Grade | Answer |
|---|---|---|---|---|---|---|---|
| 1 | Flight search across 20–200 suppliers | **Interview** 8 Oct 2026, published 17 Oct 2026<br>**Published** 6 Jul 2026, interview date unknown | IC5 Backend Lead, location not stated<br>Staff, Bangkok | Round 3<br>Round 3 | [LeetCode 8576144](https://leetcode.com/discuss/post/8576144/)<br>[Reddit 1up1lxm](https://www.reddit.com/r/developersIndia/comments/1up1lxm/agoda_staff_engineer_bangkok_selected_8_years_of/) | **A** | [Read](01-flight-search-aggregation.md) |
| 2 | Ticket and concert booking flash sale | **Interview** Jul–Aug 2025, published 15 Aug 2025 | Staff, Bangkok | Architecture | [LeetCode 7082771](https://leetcode.com/discuss/interview-experience/7082771/) | **A** | [Read](02-ticket-booking-flash-sale.md) |
| 3 | Payment gateway for 10 million daily users | **Interview** May 2026, from the post's title; published 28 Aug 2026 | Staff, Bangkok | Round 3 | [LeetCode 8487700](https://leetcode.com/discuss/post/8487700/) | **A** | [Read](03-payment-gateway-10m-dau.md) |
| 4 | Order orchestration | **Site date** mid-Jul 2026 | Staff, location not shown | Not stated | [Hello Interview](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda) | **B** | [Read](04-order-orchestration.md) |
| 5 | Hotel reservation and inventory search | **Published** 19 Jun 2025, interview date unknown | Senior, Bangkok relocation | Platform | [LeetCode 6859065](https://leetcode.com/discuss/interview-experience/6859065) | **B** | [Read](05-hotel-reservation-search.md) |
| 6 | Multi-region failover and replication | **No date** given | Not given | Architecture, says the guide | [TechPrep guide](https://www.techprep.app/companies/agoda/rounds/architecture) | **C** | [Read](06-multi-region-failover.md) |
| 7 | Dynamic pricing rules | **Site date** mid-Jul 2026 | Staff, location not shown | Not stated | [Hello Interview](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda) | **B** | [Read](07-dynamic-pricing-rules.md) |
| 8 | Marketplace payment splits | **Site date** late Jun 2026 | Staff, location not shown | Not stated | [Hello Interview](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda) | **B** | [Read](08-marketplace-payment-splits.md) |
| 9 | Price tracking and alerts | **Site date** late Jun 2026 | Staff, location not shown | Not stated | [Hello Interview](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda) | **B** | [Read](09-price-tracking-alerts.md) |
| 10 | URL shortener, deleted 30 days after last use | **Published** 22 Mar 2024, in an answer to a post of 12 Feb 2024; interview date unknown | Frontend/full-stack, Bangkok | Third round, architecture | [Reddit 1aooqat](https://www.reddit.com/r/Thailand/comments/1aooqat/agoda_architecture_interview_invitation_fe_full/) | **A**, adjacent role | [Read](10-url-shortener-idle-expiry.md) |

**How to read the dates.** *Interview* is when the round took place. *Published* is when the post appeared. *Site date* is Hello Interview's own approximate "last asked" label, which nobody has verified; that site shows no location.

**Grades.** **A** means a candidate said this was asked in the architecture round. **B** means a candidate-submitted report where the round is not stated or was a different one. **C** means a third-party guide only. So only questions 1, 2, 3 and 10 have a first-hand report from the architecture round, and question 10's is for a frontend role.

Each row shows the most relevant report. Every other report, everything the reports leave out, and [the prompts that did not make the ten](evidence.md#prompts-that-are-not-in-the-ten) are in the [evidence ledger](evidence.md).

## Why this order

1. **Flight search:** two first-hand Round 3 reports of the core travel problem.
2. **Ticket sale:** the clearest test of correct booking under heavy load.
3. **Payment gateway:** tests what you do when a payment result is unknown.
4. **Order orchestration:** joins inventory, payment and suppliers in one workflow.
5. **Hotel reservation:** Agoda's main product; date ranges behave differently from seats.
6. **Multi-region:** the weakest evidence, but it decides the recovery section of every other answer.
7. **Pricing rules:** correct prices, without moving any money.
8. **Marketplace splits:** builds on question 3, with one payment and several people to pay.
9. **Price tracking:** collection, history and alert fan-out.
10. **URL shortener:** looks easy; the "last use" rule is the real question.

## How to use an answer

Every timed section has the same three parts:

- **Say** is what you speak. It is written to be read aloud.
- **Board** is what you write or draw. The JSON, SQL and tables are complete so that you can revise from them. In the interview, write about half.
- **Decision** is the point the section must leave behind. If you run short of time, say only this.

The **workload check** under each agenda counts the spoken words and estimates the writing time. It exists so that "60 minutes" is a claim you can check. Practice with a timer once; your own pace may differ.

The **revision appendix** is outside the 60 minutes. Use it for deeper questions, and read it the day before.

All traffic numbers, targets and product choices are practice assumptions unless the answer says a report stated them. In the interview, say "I'll assume" and then ask.

## Also practice: comparing two designs

One first-hand Staff report from Bangkok ([Reddit 1o157jc](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda/), published 8 October 2025) describes a Round 3 that compared supplied architectures, found bottlenecks and then designed an undisclosed product. It isn't one of the ten because there is no named system to design. Practice it after question 3 with [Compare architectures](../individual-solutions/round3/07-compare-architectures.md).

## Diagrams

Each diagram is a PNG so that it displays anywhere, with an editable SVG of the same name beside it in [`diagrams/`](diagrams/). Solid arrows are calls that wait for an answer. Dashed arrows are messages that don't.
