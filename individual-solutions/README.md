# Individual Staff-Level Question Solutions

Every supplied prompt has its own standalone answer using the 15-step HLD structure in `../00-complete-interview-framework.md`. This preserves the user-supplied list even where browser verification found weaker Agoda attribution or different round placement; see `../14-browser-source-audit.md`.

Each answer starts with its respective original source link and a **What was asked** summary. The linked source audit identifies reported constraints and evidence caveats; the remaining solution is practice synthesis, not a source-provided answer. Numeric estimates, SLOs, APIs, and technology choices are design assumptions unless explicitly identified as reported constraints.

## Newer 60-minute versions of some questions

*Added 2026-12-25.* Eight topics on this page also have a newer answer that is written to be spoken in 60 minutes, in [the top ten in study order](../system-design-top-10/README.md). Read the newer one first if you prepare for a system design round. The pages below stay useful for more depth.

| Topic | On this page | Newer version |
|---|---|---|
| Flight search across suppliers | Round 3, question 1 | [1](../system-design-top-10/01-flight-search-aggregation.md) |
| Ticket and concert booking | Round 3, questions 2 and 8 | [2](../system-design-top-10/02-ticket-booking-flash-sale.md) |
| Payment gateway | Round 3, question 5 | [3](../system-design-top-10/03-payment-gateway-10m-dau.md) |
| Order orchestration | Round 3, question 3 | [4](../system-design-top-10/04-order-orchestration.md) |
| Hotel inventory | Round 2, question 14 | [5](../system-design-top-10/05-hotel-reservation-search.md), with the reservation added |
| Pricing rules | Round 2, question 6 | [7](../system-design-top-10/07-dynamic-pricing-rules.md) |
| Payment orchestration | Round 3, question 4 | [8](../system-design-top-10/08-marketplace-payment-splits.md) |
| Price tracking | Round 2, question 7 | [9](../system-design-top-10/09-price-tracking-alerts.md) |

Multi-region failover (6) and the URL shortener (10) exist only there.

## How to read each solution

Start with the **beginner guide**: the concrete story, actors, scope, and glossary. Then read the **HLD walkthrough** to understand each component and trace a request, background processing, and failure recovery. Read the **issue explanations** next: each connects a risk to an example, business impact, fix, and trade-off. Finally, return to the original 15-step solution for capacity, contracts, deeper design, and interview practice.

All 24 solutions include these question-specific explanations and **learning resources**. Original prompt links establish what was asked; technical references explain implementation concepts and do not establish Agoda's internal design. The existing diagrams and full solutions remain in place.

## Round 2 — Platform, API, and code review

| # | Question and answer | Original source |
|---|---|---|
| 1 | [Supplier bookings API review and production testing](round2/01-supplier-bookings-api-production-testing.md) | [LeetCode Staff report](https://leetcode.com/discuss/post/8577055/agoda-interview-experience-staff-softwar-2rqj/) |
| 2 | [Flight search and booking platform review](round2/02-flight-search-booking-platform-review.md) | [LeetCode IC5 report](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) |
| 3 | [Vendor search with one-hour results](round2/03-vendor-search-one-hour-cache.md) | [LeetCode Staff fast-track report](https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h) |
| 4 | [Flight pricing for external vendors](round2/04-flight-pricing-external-vendors.md) | [Hello Interview](https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda) |
| 5 | [Flight search with metered vendor APIs](round2/05-metered-vendor-flight-search.md) | [Hello Interview](https://www.hellointerview.com/community/questions/flight-search-system/cmqo58osk0wqc09adkzqvpiwr?company=Agoda) |
| 6 | [Dynamic pricing rules](round2/06-dynamic-pricing-rules.md) | [Hello Interview](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda) |
| 7 | [Price tracking and comparison](round2/07-price-tracking-comparison.md) | [Hello Interview](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda) |
| 8 | [Supplier booking API and Java review](round2/08-supplier-booking-api-java-review.md) | [LeetCode Staff report](https://leetcode.com/discuss/post/8292630) |
| 9 | [Improve a flight aggregator](round2/09-improve-flight-aggregator.md) | [LeetCode Staff Bangkok report](https://leetcode.com/discuss/post/8487700) |
| 10 | [E-commerce product collector](round2/10-ecommerce-product-collector.md) | [Hello Interview](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda) |
| 11 | [Flight booking system](round2/11-flight-booking-system.md) | [Reddit Staff/SSE report](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) |
| 12 | [Booking/data-fetching design and code review](round2/12-booking-data-fetching-design-code-review.md) | [LeetCode Staff Bangkok report](https://leetcode.com/discuss/interview-experience/7082771) |
| 13 | [Vendor bookings API](round2/13-vendor-bookings-api.md) | [Jointaro Senior report](https://www.jointaro.com/interviews/companies/agoda/experiences/senior-software-engineer-bangkok-july-16-2025-no-offer-negative-01bd1ff6/) |
| 14 | [Hotel inventory aggregation](round2/14-hotel-inventory-aggregation.md) | [LeetCode Senior report](https://leetcode.com/discuss/interview-experience/6859065) |

## Round 3 — Architecture and scale

Evidence caveats: concert flash sale is directly reported. The separate Hello Interview ticket and daily-batch pages showed no Agoda attribution in the rendered company list on November 29, 2026. Update (December 3, 2026 authenticated audit): the ticket page is in the Agoda-filtered catalog, and its timeline lists Agoda Staff reports from late July and late June 2026 (round unspecified); the daily-batch page's timeline lists a late-November-2025 Agoda Staff report describing a 10M-DAU payment gateway rather than the 10k-TPS batch specification (medium confidence for the association, limited for the exact constraints). These are community reports, not official Agoda confirmation. Movie-seat booking was reported in a later development-manager round rather than Round 3.

| # | Question and answer | Original source |
|---|---|---|
| 1 | [Flight search across 20–200 suppliers](round3/01-flight-search-20-200-suppliers.md) | [LeetCode IC5 report](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4) |
| 2 | [High-traffic ticket booking](round3/02-ticket-booking-system.md) | [Hello Interview prompt](https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda); [directly reported Agoda concert variant](https://leetcode.com/discuss/interview-experience/7082771) |
| 3 | [Order orchestration service](round3/03-order-orchestration-service.md) | [Hello Interview](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda) |
| 4 | [Payment orchestration layer](round3/04-payment-orchestration-layer.md) | [Hello Interview](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda) |
| 5 | [Payment gateway for 10M DAU](round3/05-payment-gateway-10m-dau.md) | [LeetCode Staff Bangkok report](https://leetcode.com/discuss/post/8487700) |
| 6 | [Daily-batch payment system at 10k TPS](round3/06-daily-batch-payment-10k-tps.md) | [Hello Interview prompt](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda) |
| 7 | [Compare architectures](round3/07-compare-architectures.md) | [Reddit Staff/SSE report](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda) |
| 8 | [Concert booking / flash sale](round3/08-concert-booking-flash-sale.md) | [LeetCode Staff Bangkok report](https://leetcode.com/discuss/interview-experience/7082771) |
| 9 | [Distributed key-value store](round3/09-distributed-key-value-store.md) | [LeetCode 2021 report](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) |
| 10 | [Movie-seat booking](round3/10-movie-seat-booking.md) | [LeetCode 2021 report](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) |

The longer shared chapters remain useful for cross-question deep dives, code examples, testing, and follow-up practice.

