# Browser-Verified Source Audit

Audit date: 2026-11-29

Update: 2026-12-03 — the dated updates below record authenticated Hello Interview audit findings for sources 15 and 18.

The 19 unique URLs from the supplied question bank were opened through the user-authorized Copilot Browser integration connected to Chrome. All 19 exposed readable main post or question text. Temporary tabs were closed afterward.

This audit summarizes the rendered pages rather than reproducing copyrighted or gated text. “Full” means the main prompt/post was readable, not that every collapsed comment or worked solution was inspected.

## Beginner entry: read each entry as a bounded observation

This page records what was visible on the stated audit dates. It is not a live
browser status page, a list of official interview promises, or a system-design answer.
The explanatory guidance here adds no new external verification; the November 29
observations and December 3 updates below retain their original dates and limits.

| Field/term | What it establishes | What it does not establish |
| --- | --- | --- |
| Access: Full main post/prompt | The main text was readable in the recorded audit | Exhaustive comments, hidden solutions, or current access |
| Visible metadata | The page's stated role/date/outcome | Independent verification of the interview or candidate |
| Agoda association | A visible company attribution/catalog/timeline signal | Official company confirmation or exact round/constraints |
| Reported discussion | What the candidate account says was discussed | Mandatory technologies or Agoda's internal design |
| Practice synthesis | Our proposed solution to prepare with | Additional facts from the original report |
| Caveat/update | A limit or later observation that qualifies earlier evidence | Permission to erase the earlier observation |

### Walk through a real entry without adding assumptions

[Entry 8](#8-supplier-booking-api-and-java-review) records 10–20 suppliers and
roughly 100 peak requests/minute. It also lists CDC, pagination, isolation, and
Java review discussion. It does not provide every starting component, the full code,
or a mandatory 30-second freshness SLO.

A careful explanation is: “The report states the scale and review themes. In my
practice design, I assume bounded freshness and choose a monitored replica or
CDC projection depending on isolation needs.” An incorrect explanation is:
“Agoda requires Kafka and a 30-second SLO for this API.”
The first distinguishes observation from recommendation; the second invents requirements.

### Understand the two dated attribution updates

For [ticket booking](#15-ticket-booking), preserve both statements:
Agoda was not visible in the November 29 rendered company list; the December 3
authenticated catalog/timeline showed association and Staff reports, with round unspecified.
Those observations can coexist because visibility and access context differed.

For [daily-batch payments](#18-daily-batch-payment-system), the later association
does not prove that the attached Agoda report used the generic 10k-TPS daily-batch
constraints. It describes a 10M-DAU gateway. A query parameter is merely a filter,
not independent evidence; catalog membership is stronger attribution evidence but
still not proof of every specification on the question page.

**Trade-off:** a compact family map is convenient for study, while this entry-level
audit is needed for precise claims. Use [the research map](01-research-and-question-map.md)
to navigate, [the source index](sources.md) to locate originals, and the individual
answer's “Source boundary” for reported versus assumed requirements.
Summarize only the visible finding; do not reproduce gated source text or infer
an undisclosed question from an interview-stage label.

## Important corrections

- The original HTTP form of source 1 failed; its HTTPS version loaded.
- The two most detailed current reports clearly distinguish a **Round 2 platform/review** round from a **Round 3 architecture** round.
- On November 29, 2026, the Hello Interview ticket-booking and daily-batch-payment pages did not visibly list Agoda in the rendered company list. Their `company=Agoda` query parameter alone is not independent attribution.
  - **Update (December 3, 2026):** An authenticated browser audit found the ticket-booking question in the Agoda-filtered catalog; its detail timeline visibly lists Agoda Staff reports from late July and late June 2026, so the Agoda association is visible, though the exact round is unspecified (the concert flash-sale variant is also reported in LeetCode post 7082771). The catalog also includes the daily-batch question, whose timeline lists an Agoda Staff report from late November 2025; that report describes a 10M-DAU payment gateway, not the generic 10k-TPS daily-batch specification (confidence: medium for the page association, limited for the exact constraints). These are community reports, not official Agoda confirmation.
- The 2021 **distributed key-value store** was Round 3, but **movie-seat booking** appeared later in a development-manager round, not Round 3.
- The 2025 **hotel inventory** problem appeared in the platform round; that report’s Round 3 was culture fit.
- Several Hello Interview pages provide only the prompt and company association—no visible interview date, role, round, or numeric scale beyond what the prompt states.

## Source-by-source findings

### 1. Supplier bookings API review

- **URL:** <https://leetcode.com/discuss/post/8577055/agoda-interview-experience-staff-softwar-2rqj/>
- **Access:** Full main post through HTTPS.
- **Visible metadata:** Posted October 18, 2026; Staff Software Engineer; six years of experience; candidate reported rejection after platform feedback that they were better suited to Senior.
- **Round:** Platform/HackerRank, 60 minutes.
- **Prompt:** Suppliers pull bookings through an external API layered over an internal booking API/database, while checkout writes through the internal API. Existing retrieval used `POST /getBookings`.
- **Discussion:** Authentication, rate limiting, read/write separation, cache, replicas, sharding, `GET /bookings`, pagination, production testing.
- **Code review:** Repositories created inside methods rather than injected; missing cache TTL; supplier conditionals instead of Strategy; exception handling and logging.
- **Caveat:** The report lists a later system-design stage but does not disclose its actual question.

### 2. IC5 flight platform and 20–200-supplier architecture

- **URL:** <https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4>
- **Access:** Full main post.
- **Visible metadata:** Posted October 17, 2026; interview September–October 2026; Lead Software Engineer/IC5 Backend Lead; selected.
- **Round 2:** Improve an existing flight search/booking HLD, contracts, external-failure behavior, QA, and NFR validation. Python review covered supplier Strategy and correct booking HTTP methods.
- **Round 3:** Flight-search API across 20–200 suppliers. Each supplier accepts one route query with source, destination, date, passengers, and cabin. Protocols and SLAs differ; duplicate flights require cheapest-fare selection; some suppliers take minutes; early UI results and one-hour data validity are required.
- **Follow-ups:** Intermediate-stream deduplication, customer latency, SSE reconnection/resume, retaining late answers, connector/in-flight failure, several-minute cache outage/recovery, cache technology, and backend/supplier P99 metrics.
- **Evidence boundary:** Gateway, orchestrator, connectors, cache, SSE, and canonical identity were the candidate’s proposed design, not stated mandatory technologies.

### 3. Vendor search service

- **URL:** <https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h>
- **Access:** Full main post.
- **Visible metadata:** September 26, 2026; Staff Backend; one-day fast track; candidate did not reach architecture/hiring-manager rounds.
- **Round:** Platform and code review, 60 minutes.
- **Prompt:** Call multiple vendors, aggregate/store/return results valid for one hour.
- **Discussion:** Redis one-hour TTL; `(productId, vendorId)` key; database fallback; separate Vendor Service; expiration stampede; distributed coordination; indexes; authentication.
- **Code review:** Replace supplier branches with Strategy; SRP, DI, separation, maintainability, and parallel calls.

### 4. Flight pricing for external vendors

- **URL:** <https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda>
- **Access:** Full prompt.
- **Visible evidence:** Agoda appeared in “Asked at.” No visible date, role, or round.
- **Prompt:** External pricing APIs, dynamic pricing, fairness/consistency, high throughput/availability, rate limiting, and access control.
- **No numeric scale stated.**

### 5. Metered flight search

- **URL:** <https://www.hellointerview.com/community/questions/flight-search-system/cmqo58osk0wqc09adkzqvpiwr?company=Agoda>
- **Access:** Full prompt.
- **Visible evidence:** Agoda association; no visible date, role, or round.
- **Prompt:** Aggregate real-time flight prices from third-party vendors while each API call has a cost.
- **No supplier count or TTL stated on this page.**

### 6. Pricing rules

- **URL:** <https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda>
- **Access:** Full prompt.
- **Visible evidence:** Agoda association; no visible date, role, or round.
- **Prompt:** Define, manage, and apply discounts, tiered prices, and real-time pricing rules.
- **No numeric constraints stated.**

### 7. Price tracking

- **URL:** <https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda>
- **Access:** Full prompt.
- **Visible evidence:** Agoda, Meta, and Expedia association; no visible date, role, or round.
- **Prompt:** Track prices across retailers over time, alert on drops, and display historical trends.
- **No polling frequency or scale stated.**

### 8. Supplier booking API and Java review

- **URL:** <https://leetcode.com/discuss/post/8292630>
- **Access:** Full main post.
- **Visible metadata:** May 25, 2026; Staff; candidate did not clear the platform/system-design round.
- **Round:** Platform/System Design, 60 minutes.
- **Prompt constraints:** 10–20 suppliers and peak around 100 requests/minute. Filters include recent booking windows and future check-in windows.
- **Discussion:** Core-service isolation, OLTP versus replicas, CDC/events, cursor pagination, incremental tokens, throttling, cache, authentication, and supplier isolation.
- **Code review:** SRP/DI, duplicated cache logic, enum behavior, validation, errors/logging, cache keys, and mapper responsibilities.
- **Do not reuse these scale figures for the separate 20–200 flight-supplier prompt.**

### 9. Flight aggregator and 10M-DAU payment gateway

- **URL:** <https://leetcode.com/discuss/post/8487700>
- **Access:** Full main text.
- **Visible metadata:** Page title says May 2026; post date is August 28, 2026; Staff/Bangkok.
- **Round 2:** Improve an incomplete flight search/booking aggregator and API: freshness, cache, cursor versus offset, batching to reduce downstream calls, deduplication, authentication, and double-booking prevention. Booking-service review mentioned missing exceptions and nonstandard structure.
- **Round 3:** Payment gateway for 10 million DAU with payment transactions, an external provider such as Stripe, and reconciliation.
- **No additional exact TPS or transaction protocol stated.**

### 10. Product data aggregator

- **URL:** <https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda>
- **Access:** Full prompt.
- **Visible evidence:** Agoda association; no visible date, role, or round.
- **Prompt:** Given a product ID, fetch and aggregate details from 100+ vendors; data expires every hour.

### 11. Staff/SSE flight booking and architecture comparison

- **URL:** <https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda>
- **Access:** Full main post; collapsed comments were not treated as exhaustive evidence.
- **Visible metadata:** October 2025 post; Staff candidate reported down-level to SSE after a roughly 3.5-month loop.
- **Round 2:** Flight booking platform—contention, payments, failures, and synchronization with aggregators.
- **Round 3:** Compare supplied designs, discuss pros/cons/use cases, find bottlenecks/fixes, and design high-level components for an undisclosed problem.
- **Do not invent a specific Round 3 product from this report.**

### 12. Booking review and concert flash sale

- **URL:** <https://leetcode.com/discuss/interview-experience/7082771>
- **Access:** Full main post.
- **Visible metadata:** Posted August 15, 2025; interviews July–August 2025; Staff/Bangkok.
- **Platform round:** Existing booking/data-fetching architecture, REST/auth/connectivity, Strategy/error handling, and QA.
- **Architecture round:** Concert booking resembling a flash sale, emphasizing bottlenecks, trade-offs, scale, metrics, and telemetry.
- **No traffic count or hold duration stated.**

### 13. Vendor bookings API

- **URL:** <https://www.jointaro.com/interviews/companies/agoda/experiences/senior-software-engineer-bangkok-july-16-2025-no-offer-negative-01bd1ff6/>
- **Access:** Main experience text readable despite login/Premium navigation.
- **Visible metadata:** July 16, 2025; Senior/Bangkok; no offer.
- **Technical 2 HLD:** Expose vendor-specific Agoda functionality so each vendor retrieves its respective bookings.
- **No supplier count, date filters, TTL, traffic, or detailed follow-ups stated.**

### 14. Hotel inventory aggregation

- **URL:** <https://leetcode.com/discuss/interview-experience/6859065>
- **Access:** Full main post.
- **Visible metadata:** June 19, 2025; Senior Software Engineer/Bangkok relocation.
- **Platform round:** Project architecture/technology deep dive followed by hotel inventory lookup combining internal Agoda data with external providers; design for scalability and fault tolerance.
- **Round-placement correction:** The report’s Round 3 was culture fit, not another system-design round.
- **No vendor count or refresh interval stated.**

### 15. Ticket booking

- **URL:** <https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda>
- **Access:** Full prompt.
- **Prompt:** Ticketmaster-like system with high traffic, seated and general-admission tickets, flash sales, limited inventory, and concurrency.
- **Attribution caveat (November 29, 2026):** Agoda was not visible in the rendered company list; the URL query parameter alone is not independent evidence. Treat this as useful practice corroborated by the separately reported concert flash-sale question.
- **Update (December 3, 2026):** The authenticated browser audit found this question in the Agoda-filtered catalog; its detail timeline visibly lists Agoda Staff reports from late July and late June 2026. The association is now visible, but the exact round is unspecified. Community reports, not official Agoda confirmation.

### 16. Order orchestration

- **URL:** <https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda>
- **Access:** Full prompt.
- **Visible evidence:** Agoda association; no visible date, role, or round.
- **Prompt:** Coordinate payment, inventory, vendors, and user communication with distributed consistency and reliability.
- **No volume, SLA, or mandated workflow protocol stated.**

### 17. Payment orchestration

- **URL:** <https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda>
- **Access:** Full prompt.
- **Visible evidence:** Agoda and PayPal association; no visible date, role, or round.
- **Prompt:** Multi-party marketplace splits across internal services, external processors, banks, and tax APIs at high throughput, with an atomic business outcome and robust partial-failure strategy.
- **No numeric throughput stated.**

### 18. Daily-batch payment system

- **URL:** <https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda>
- **Access:** Full prompt.
- **Prompt:** External approval/denial, hold approved amounts, batch all transactions daily for final processing, and support 10,000 transactions/second.
- **Attribution caveat (November 29, 2026):** Agoda was not visible in the rendered company list; the URL query parameter alone is not independent evidence.
- **Update (December 3, 2026):** The authenticated browser audit found this question in the catalog; its timeline lists an Agoda Staff report from late November 2025, but that report describes a 10M-DAU payment gateway, not the generic 10k-TPS daily-batch specification. Confidence: medium for the page association, limited for the exact constraints. Community report, not official Agoda confirmation.

### 19. Distributed key-value store and movie-seat flow

- **URL:** <https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer>
- **Access:** Full main post.
- **Visible metadata:** December 18, 2021; Software Engineer/Bangkok; offer; rounds reported as one hour.
- **Round 3:** Distributed key-value store, including CAP/eventual consistency and key-range routing.
- **Round-placement correction:** Movie-seat booking appeared in the final 15 minutes of a later development-manager round. It covered payment-to-confirmation, simultaneous claims, and database locks; it was not a Round 2/3 design question.

## Evidence conclusion

The strongest current evidence for the target rounds is:

1. Supplier booking/vendor platform review with API, cache, CDC, testing, and code review.
2. Flight aggregation across heterogeneous suppliers with incremental results and recovery.
3. Flight/concert booking under contention.
4. Payment gateway and reconciliation.
5. Architecture comparison rather than one disclosed product.

The playbook retains all 24 user-supplied prompts, but evidence labels now distinguish directly reported target-round questions from useful variants whose Agoda attribution or round placement is weaker.

