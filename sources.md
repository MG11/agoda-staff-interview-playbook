# Public Source Index

Research date: 2026-11-29; technical and regulatory references added 2026-12-03. Reports found on 2026-12-23 are listed in the [evidence ledger of the top ten](system-design-top-10/evidence.md).

Candidate reports are anecdotal. Dates generally reflect the page/report date visible in public search results, not independent verification of when the interview occurred.

The user later supplied the export as readable plain text containing its full HTML body. Its 14 Round 2 and 10 Round 3 summaries and embedded URLs were read and used to verify the question map. All 19 unique destination pages were subsequently opened through the user-authorized Copilot Browser integration connected to Chrome, and their readable main text was audited. See `14-browser-source-audit.md`. Private Notion pages and content outside the rendered source pages remain outside the evidence base.

The December 3, 2026 review added an authenticated Hello Interview catalog audit (dated updates under Round 3 below) and the technical, regulatory, and community references numbered 18–46. Gated content is paraphrased, never copied.

## Beginner entry: select a source for the claim you are making

This is a reference index, not a new audit or a list of technologies you must use.
The sections below deliberately separate **prompt evidence** (“what was asked?”)
from **technical references** (“why is this mechanism correct?”).
An RFC supports HTTP semantics; it cannot prove an Agoda interview asked about GET.
A candidate report supports a reported topic; it is not authoritative documentation
for Kafka durability or a legal obligation.

| Your question | Select | Check before using |
| --- | --- | --- |
| What broad skills/process should I prepare for? | Official Agoda material | Role/seniority variation; no guarantee of exact questions |
| Was this prompt or scale reported? | Exact exported original plus [its audit entry](14-browser-source-audit.md) | Visible role/date/round, constraints, attribution caveats |
| Is this a useful practice variant? | Question map/secondary summary | Label synthesis or weaker evidence; do not upgrade to direct reporting |
| What does HTTP/idempotency mean? | RFC/provider docs and the dated IETF draft below | Standard versus draft; generic protocol versus provider-specific behavior |
| How do replay, locking, or payments recover? | Technical references below | Mechanism, boundary of its guarantee, trade-offs |
| What regulatory rule applies? | Relevant primary regulatory text below | Jurisdiction, scope, date, and Legal/Compliance interpretation |

### Example: cite two different kinds of support

For Palm Hotel's supplier API, use the original LeetCode 8292630 link under
[Round 2](#round-2) and [audit entry 8](14-browser-source-audit.md#8-supplier-booking-api-and-java-review)
for the reported 10–20 suppliers and roughly 100 peak requests/minute.
Use RFC 9110 in the technical section for HTTP semantics, and the outbox/CDC
references for why commit ordering matters. Your chosen read model, schemas, and
freshness targets remain practice assumptions unless the prompt states them.

Do not cite a secondary retelling and its original as two independent experiences.
The numbered public-summary list and the numbered exact Round 2/3 lists use separate
numbering; qualify references by section or URL. Audit entry numbers are another
scheme, so “source 8” alone can be ambiguous outside its context.

### Choose a small reading set, not every reference

- **Platform/API review:** exact supplier report, RFC 9110, relevant idempotency contract,
  then [the explained code-review chapter](05-round2-code-review.md).
- **Flight aggregation:** exact IC5 report; Kafka consumer semantics and “The Tail at Scale”
  for replay/tail-latency reasoning. These do not mandate Kafka or hedging.
- **Booking/payment:** exact concert/gateway report; saga, fencing, and provider
  idempotency/authorization documentation for uncertain side effects.
- **Operations:** Google SRE alerting reference with
  [test layers, SLI/SLO definitions, and recovery examples](10-production-testing-observability.md).
- **Distributed KV:** Dynamo for causal/conflicting versions and Raft for consensus
  boundaries; neither proves every quorum configuration is linearizable.

**Mistake → fix:** “This reference mentions a feature, so I must deploy it” →
state the requirement it satisfies and a simpler alternative.
“This page is indexed, so its hidden solution was reviewed” →
preserve the recorded access limit. Consultation dates below are historical;
no new external reaudit or current availability claim is made here.
Reuse the existing links below rather than padding the index with duplicate URLs.

## Official Agoda material

1. [Agoda's Tech Interview Process: How We Hire](https://careersatagoda.com/blog/how-we-hire-agodas-tech-team-interview-process/)  
   Official broad process, technical expectations, and preparation guidance. It says structure varies by role and seniority and typically includes four rounds.

2. [Agoda Interview Guide](https://careersatagoda.com/interview/)  
   Official general interview phases and competency/CAR guidance.

3. [How We Hire for Tech Roles at Agoda](https://careersatagoda.com/blog/how-we-hire-for-tech-roles-at-agoda/)  
   Official older overview mentioning coding, design, and architecture discussions.

4. [Backend Lead Software Engineer L5](https://careersatagoda.com/job/6603735-backend-lead-software-engineer-l5-bangkok-relocation-provided/)  
   Official role expectations: hands-on architecture, cross-team leadership, scalable distributed systems, product judgment, and operational ownership.

5. [Lead Software Engineer Level 5 — Backend](https://job-boards.greenhouse.io/agoda/jobs/8036127)  
   Public role text emphasizing end-to-end ownership, API standards, event-driven systems, migrations, coding, and code review.

## Public candidate reports and indexed summaries

6. [Agoda Staff Engineer, Bangkok, selected — LeetCode](https://leetcode.com/discuss/post/7755434/agoda-staff-engineer-bangkok-selected-by-ei7m/)  
   Publicly indexed April 2026 report. Round 2: analyze data supplied to airline aggregators, including rate limiting, HTTP methods, scaling, replication, and code review. Round 3: flight aggregation system.

7. [Agoda Staff Software Engineer interview experience — May 2026](https://interviewexperiences.in/experience/agoda/agoda-staff-software-engineer-interview-experience)  
   Supplier booking API with 10–20 suppliers, date windows, approximately 100 requests/minute, pagination, incremental sync, isolation, replicas/CDC, and Java review.

8. [Agoda Staff Backend one-day fast track — September 2026](https://interviewexperiences.in/experience/agoda/agoda-staff-backend-interview-experience-1-day-fast-track)  
   Search service calls multiple vendors, aggregates and stores results valid for one hour; Java code contains vendor-specific logic.

9. [Agoda Staff Software Engineer, Gurgaon, 2026](https://trueinterview.io/interviews/agoda-staff-software-engineer-interview-gurgaon-2026-bdd694a1)  
   Public summary of a weak supplier-pull booking API using `POST /getBookings`; asks about GET pagination, auth, rate limiting, read/write separation, caching, replicas/sharding, and production testing.

10. [Agoda Lead Software Engineer IC5 Backend Lead](https://trueinterview.io/interviews/agoda-lead-software-engineer-ic5-backend-lead-interview-location-not-0dc02e1a)  
    Public summary of existing flight search/booking HLD review and a 20–200 supplier aggregation design with differing SLAs, deduplication, streaming, late responses, and recovery.

11. [Agoda Staff Software Engineer Bangkok — May 2026](https://interviewexperiences.in/experience/agoda/agoda-staff-software-engineer-bangkok-may-2026)  
    Public report summarized as a payment gateway for 10 million daily active users.

12. [Agoda Staff Software Engineer Bangkok — July/August 2025](https://interviewexperiences.in/experience/agoda/agoda-bangkok-interview-experience-staff-software-engineer-july-aug-2025)  
    Public report of a concert-booking/flash-sale architecture discussion and a platform round involving design review, APIs, code review, and QA.

13. [Agoda Staff Software Engineer questions — Glassdoor](https://www.glassdoor.ca/Interview/Agoda-Staff-Software-Engineer-Interview-Questions-EI_IE461386.0,5_KO6,29.htm)  
    Public search snippet lists “Design — Coupon system” and “Architecture design for booking processing.” Constraints are not visible; confidence is low-to-medium.

14. [Agoda Staff SE OA](https://interviewexperiences.in/experience/agoda/agoda-staff-se-oa)  
    Public report of a simple book CRUD REST API with pagination and error handling; categorized as OA, not target design rounds.

## Exact Round 2/3 links extracted from the supplied export

These URLs were present in the readable export. All 19 unique destination pages were later browser-verified; repeated URLs support more than one prompt.

### Round 2

1. [Supplier bookings API review and production testing — LeetCode](http://leetcode.com/discuss/post/8577055/agoda-interview-experience-staff-softwar-2rqj/)
2. [Flight search and booking platform review — LeetCode](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4)
3. [Vendor search with one-hour validity — LeetCode](https://leetcode.com/discuss/post/8540150/agoda-staff-backend-interview-experience-g36h)
4. [Flight pricing for external vendors — Hello Interview](https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda)
5. [Flight search with metered vendor APIs — Hello Interview](https://www.hellointerview.com/community/questions/flight-search-system/cmqo58osk0wqc09adkzqvpiwr?company=Agoda)
6. [Pricing rules system — Hello Interview](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda)
7. [Price tracking and comparison — Hello Interview](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda)
8. [Supplier booking API and Java review — LeetCode](https://leetcode.com/discuss/post/8292630)
9. [Improve a flight aggregator — LeetCode](https://leetcode.com/discuss/post/8487700)
10. [E-commerce product information collector — Hello Interview](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda)
11. [Flight booking system — Reddit](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda)
12. [Booking/data-fetching design and code review — LeetCode](https://leetcode.com/discuss/interview-experience/7082771)
13. [Vendor bookings API — Jointaro](https://www.jointaro.com/interviews/companies/agoda/experiences/senior-software-engineer-bangkok-july-16-2025-no-offer-negative-01bd1ff6/)
14. [Hotel inventory aggregation — LeetCode](https://leetcode.com/discuss/interview-experience/6859065)

### Round 3

1. [Flight search across 20–200 suppliers — LeetCode](https://leetcode.com/discuss/post/8576144/agoda-interview-experience-ic5-backend-l-74o4)
2. [Ticket booking system — Hello Interview](https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda) — prompt readable. Update (December 3, 2026 authenticated audit): the Agoda-filtered catalog includes it, and its timeline lists Agoda Staff reports from late July and late June 2026; round unspecified. The concert flash-sale variant is also reported in LeetCode post 7082771. Community reports, not official Agoda confirmation.
3. [Order orchestration service — Hello Interview](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda)
4. [Payment orchestration layer — Hello Interview](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda)
5. [Payment gateway for 10M DAU — LeetCode](https://leetcode.com/discuss/post/8487700)
6. [Daily-batch payment system — Hello Interview](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda) — prompt readable. Update (December 3, 2026 authenticated audit): the catalog includes it, and its timeline lists an Agoda Staff report from late November 2025, but that report describes a 10M-DAU payment gateway, not the generic 10k-TPS daily-batch specification. Confidence: medium for the page association, limited for the exact constraints.
7. [Compare architectures — Reddit](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda)
8. [Concert booking / flash sale — LeetCode](https://leetcode.com/discuss/interview-experience/7082771)
9. [Distributed key-value store — LeetCode](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer)
10. [Movie-seat booking — LeetCode](https://leetcode.com/discuss/interview-experience/1633238/agoda-software-engineer-bangkok-thailand-december-2021-offer) — reported in a later development-manager round, not Round 3

## Secondary preparation summaries

15. [Agoda Interview: HackerRank OA, Platform Round — Calibrd](https://www.calibrd.com/interview-prep/agoda-interview)  
    Secondary aggregation of official and candidate-report material. Useful for format triangulation; not independent evidence.

16. [Agoda Software Engineer Interview Guide — InterviewQuery](https://www.interviewquery.com/guides/agoda-software-engineer)  
    Secondary guide reporting hotel inventory availability and broad round sequencing.

17. [Agoda's Interview Process — TechPrep](https://www.techprep.app/blog/agoda-interview-process)  
    Secondary guide mentioning concert/flash sale, telemetry, and generic API prompts. Treat as lower confidence.

## Technical and regulatory references — December 3, 2026 review

Sources behind the December 3, 2026 correctness and Staff-depth review (`13-three-pass-review-and-coverage.md`). Dates are publication dates where known; otherwise the source was consulted on December 3, 2026. Regulatory lines are summaries, not legal advice. This list is not an exhaustive survey.

18. [RFC 9110 §15.3.7, 206 Partial Content](https://www.rfc-editor.org/rfc/rfc9110#section-15.3.7) (June 2022): `206` is for range requests and requires `Content-Range`; partial supplier results use `200` with `status: "PARTIAL"` (E9). The same RFC's [§13.1.2–§13.1.3](https://www.rfc-editor.org/rfc/rfc9110#section-13.1.3) define conditional GET with `If-None-Match` and `If-Modified-Since`; a recipient ignores `If-Modified-Since` when `If-None-Match` is present (ch03 and R2-10).
19. [`draft-ietf-httpapi-idempotency-key-header-09`](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header-09) (Internet-Draft, published November 21, 2026, expires May 25, 2027; a draft, not a standard): `400` missing key, `422` key reused with a different payload, `409` original request in progress (E15).
20. [RFC 9309, Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309) (September 2022): crawler guidance in ch03, R2-07, and R2-10. Rechecked December 3, 2026 (§2.3.1.3–§2.4): an unavailable (4xx) robots.txt means the crawler may access any resource, an unreachable one (5xx or network error) means assume complete disallow, and a cached copy should not be used for more than 24 hours unless robots.txt is unreachable (R2-10).
21. [DeCandia et al., “Dynamo: Amazon's Highly Available Key-value Store,” SOSP 2007](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf), §4.1: `get` returns conflicting versions with a context, and `put` carries that context (E8).
22. [Diego Ongaro, “Consensus: Bridging Theory and Practice,” Stanford PhD dissertation, 2014](https://web.stanford.edu/~ouster/cgi-bin/papers/OngaroPhD.pdf), §6.4: ReadIndex and lease-based linearizable reads (E14).
23. [Martin Kleppmann, “How to do distributed locking”](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html) (February 8, 2016): fencing tokens for leases, refreshers, and projectors.
24. [microservices.io, “Pattern: Saga”](https://microservices.io/patterns/data/saga.html): local transactions with compensations; supports the saga pivot and forward-recovery wording in ch08 and R3-03.
25. [Apache Kafka consumer configuration, `isolation.level`](https://kafka.apache.org/documentation/#consumerconfigs_isolation.level): `read_committed` consumers read only up to the last stable offset (E3 alternative and batch watermarks).
26. [Tom Wang, “Transactional Outbox in Postgres: Polling vs CDC”](https://tomcn.uk/news/2026-11-06-transactional-outbox-postgres-polling-vs-cdc) (November 6, 2026): insert-time sequences can commit out of order; Watermill's Postgres adapter keys on `(transaction_id, offset)` (E3).
27. PostgreSQL documentation: [`pg_current_xact_id` and `pg_snapshot_xmin`](https://www.postgresql.org/docs/current/functions-info.html) (PostgreSQL 13+) and [`transaction_timeout`](https://www.postgresql.org/docs/current/runtime-config-client.html) (PostgreSQL 17+): the direct-polling alternative in E3.
28. Stripe documentation, retrieved December 3, 2026: [placing a hold on a payment method](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method) (authorization windows by network and `capture_before`), [Search](https://docs.stripe.com/search) (data is typically searchable within about 1 minute and can be delayed during outages, so “not found” does not mean “no charge”), and [idempotent requests](https://docs.stripe.com/api/idempotent_requests) (API v1 saves the first response for a key, including `500` errors, and replays it on retries; API v2 instead retries failed work when possible). This supports the payment retry-key rule in ch08, ch12, R2-09, R3-03, R3-04, and R3-05 (same key only to resend an unknown outcome; a new key after a definite failure or soft decline), and by analogy the supplier-ticketing retry in R2-11 and the generic retry policy in ch11.
29. [Google SRE Workbook, “Alerting on SLOs”](https://sre.google/workbook/alerting-on-slos/): multiwindow burn-rate alerts (14.4×, 6×, and 1× for a 30-day window) in ch10.
30. [14 CFR 399.84 on eCFR](https://www.ecfr.gov/current/title-14/section-399.84) and [DOT final rule, 91 FR 40368](https://www.federalregister.gov/documents/2026/07/02/2026-13450/increasing-flexibility-on-disclosure-of-airline-ancillary-fees) (July 2, 2026): advertised air fares show the entire price; the rule restored the 2011 ancillary-fee standards after the Fifth Circuit vacated the 2024 rule.
31. [Regulation (EC) No 1008/2008](https://eur-lex.europa.eu/eli/reg/2008/1008/oj), Article 23: the final air price includes unavoidable, foreseeable taxes, charges, and fees; optional supplements are opt-in.
32. [FTC Rule on Unfair or Deceptive Fees, 16 CFR Part 464](https://www.federalregister.gov/documents/2025/01/10/2024-30293/trade-regulation-rule-on-unfair-or-deceptive-fees) (90 FR 2066, published January 10, 2025; effective May 12, 2025): total-price display for short-term lodging and live-event tickets.
33. [BOTS Act, 15 U.S.C. 45c](https://www.law.cornell.edu/uscode/text/15/45c): prohibits circumventing ticket issuers' access controls and purchase limits.
34. [Directive (EU) 2019/2161](https://eur-lex.europa.eu/eli/dir/2019/2161/oj) (Omnibus Directive): inserted CRD Article 6(1)(ea), disclosure of prices personalized through automated decision-making.
35. Commission Notice 2021/C 526/02 on Article 6a of the Price Indication Directive (snippet-only; full text not reviewed): the prior-price rule applies to goods, not services.
36. [CJEU Case C-330/23, Aldi Süd](https://curia.europa.eu/juris/liste.jsf?num=C-330/23) (judgment of September 26, 2024): price-reduction announcements.
37. [PCI DSS v4.0.1](https://www.pcisecuritystandards.org/document_library/) (published June 2024): v4.0 future-dated requirements mandatory since March 31, 2025.
38. [ISO 4217 currency codes](https://www.iso.org/iso-4217-currency-codes.html): minor-unit exponents such as JPY 0, USD 2, and KWD 3.
39. [OpenTravel Alliance specifications](https://opentravel.org/): hotel availability and rate push messages such as `OTA_HotelAvailNotifRQ` and `OTA_HotelRateAmountNotifRQ` (R2-14 ARI push).
40. IATA-commissioned look-to-book study, 2019, as reported by secondary sources (primary not reviewed): roughly 100–300:1 on airline sites and 1,000+:1 for OTAs (R2-02 sensitivity and R2-05 cost per booking).
41. Hello Interview Staff+ problem breakdowns for Ticketmaster, payment system, flash sale, distributed cache, CamelCamelCamel, and web crawler: accessed through an authenticated session on December 3, 2026 and paraphrased only; Staff-depth calibration for the matching chapters.
42. [Agoda Staff Engineer backend interview — LeetCode post 8516551](https://leetcode.com/discuss/post/8516551/agoda-staff-engineer-backend-interview-a-utzd/) (published September 12, 2026): community report, cited by the December 3, 2026 review as additional Staff-level evidence; not official confirmation.
43. [Agoda job posting 6775382](https://careersatagoda.com/job/6775382) (updated November 25, 2026): official current role text.
44. Directive 2011/83/EU (Consumer Rights Directive), [consolidated text of September 27, 2026](https://eur-lex.europa.eu/eli/dir/2011/83/2026-09-27/eng) (CELEX 02011L0083-20260927), read through the EU Publications Office Cellar service on December 3, 2026: Article 3(3)(k), as replaced by Directive (EU) 2019/2161 Article 4(2)(c), excludes passenger transport services from the Directive except Articles 8(2), 19, 21, and 22, so the Article 6(1)(ea) personalized-price disclosure does not reach flight-only contracts (ch04, R2-04, R2-06).
45. [Apache Cassandra `conf/cassandra.yaml`](https://github.com/apache/cassandra/blob/trunk/conf/cassandra.yaml) (trunk, retrieved December 3, 2026): the default `commitlog_sync: periodic` with `commitlog_sync_period: 10000ms` may acknowledge writes before the commit log syncs (ch09, R3-09 acknowledgment durability).
46. [Jeffrey Dean and Luiz André Barroso, “The Tail at Scale,” *Communications of the ACM* 56(2), February 2013](https://research.google/pubs/the-tail-at-scale/): hedged and tied requests for tail latency; generic/supplemental support for the hedging rules in ch06 and R3-01.

Also cited by this review and already indexed above, so not duplicated: LeetCode posts 8576144, 8487700, 7082771, and 1633238 (2021), and Reddit r/developersIndia post 1o157jc.

## Access caveat

Shell and isolated-browser access remained restricted, but the user-authorized Copilot Browser integration loaded all 19 main source pages. The guide summarizes those rendered pages without reproducing gated or copyrighted source text. It does not claim exhaustive comments, hidden expansions, Premium solutions, or private Notion content.

