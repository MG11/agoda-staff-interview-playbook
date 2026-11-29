# Public Source Index

Research date: 2026-11-29

Candidate reports are anecdotal. Dates generally reflect the page/report date visible in public search results, not independent verification of when the interview occurred.

The user later supplied the export as readable plain text containing its full HTML body. Its 14 Round 2 and 10 Round 3 summaries and embedded URLs were read and used to verify the question map. All 19 unique destination pages were subsequently opened through the user-authorized Copilot Browser integration connected to Chrome, and their readable main text was audited. See `14-browser-source-audit.md`. Private Notion pages and content outside the rendered source pages remain outside the evidence base.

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
2. [Ticket booking system — Hello Interview](https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda) — prompt readable, but Agoda was not visible in the rendered company list
3. [Order orchestration service — Hello Interview](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda)
4. [Payment orchestration layer — Hello Interview](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda)
5. [Payment gateway for 10M DAU — LeetCode](https://leetcode.com/discuss/post/8487700)
6. [Daily-batch payment system — Hello Interview](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda) — prompt readable, but Agoda was not visible in the rendered company list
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

## Access caveat

Shell and isolated-browser access remained restricted, but the user-authorized Copilot Browser integration loaded all 19 main source pages. The guide summarizes those rendered pages without reproducing gated or copyrighted source text. It does not claim exhaustive comments, hidden expansions, Premium solutions, or private Notion content.

