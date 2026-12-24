# Evidence ledger for the top ten

This page answers three questions: who reported each prompt, when, and what the report does **not** say. The [priority list](README.md) is a study order. This page is the history, and the two are kept apart on purpose.

Unless a line says otherwise, the pages below were read on 23 December 2026 in an authorized browser session. Two LeetCode reports, 6859065 and 1633238, were read in this playbook's [audit of 29 November 2026](../14-browser-source-audit.md). All of them are anonymous candidate reports or third-party guides. None of them is official Agoda information. This page summarizes them and copies no solution text.

## Evidence grades

| Grade | Meaning |
|---|---|
| **A** | A candidate describes this prompt first-hand and says it was the architecture or system-design round |
| **B** | A candidate-submitted entry linked to Agoda, but the round is not stated or was a different round |
| **C** | A third-party guide or repost; the original report was not found |

**Dates mean different things.** An *interview date* is when the round happened. A *publication date* is when the post appeared. A *site date* on Hello Interview is that site's approximate "last asked" label, such as "late July 2026", which nobody has verified. Hello Interview entries show no location.

## Evidence by question

### 1. Flight search aggregation

**Grade A.**

- [LeetCode 8576144](https://leetcode.com/discuss/post/8576144/): IC5 Backend Lead, location not stated. Round 3, 60 minutes, interviewed 8 October 2026, published 17 October 2026. States 20–200 suppliers; JSON, SOAP, XML and Protobuf; different SLAs; cheapest fare among duplicates; fast first results; suppliers that take minutes; one-hour validity. Follow-ups covered deduplication while streaming, the customer deadline, loss of a streaming pod, the last 1–2% of suppliers, a connector crash with calls in flight, a cache outage of several minutes, and the choice of cache. The technologies in the post were the candidate's own proposal.
- [Reddit 1up1lxm](https://www.reddit.com/r/developersIndia/comments/1up1lxm/agoda_staff_engineer_bangkok_selected_8_years_of/): Staff, Bangkok, selected. Round 3: "Build a flight aggregation system". Published 6 July 2026; interview date unknown. No supplier count. [`sources.md`](../sources.md#public-candidate-reports-and-indexed-summaries) item 6 is a LeetCode post with nearly the same title and the same Round 3 topic. They may be one candidate, so count them as one report.

**Grade B.** [Hello Interview, flight search system](https://www.hellointerview.com/community/questions/flight-search-system/cmqo58osk0wqc09adkzqvpiwr?company=Agoda): the site counts four reports. Three were visible, all Staff: two dated late July 2026 and one early July 2026. One of them says it was the **platform** round. The fourth could not be opened. Here the suppliers charge per call.

**Grade C.** [TechPrep](https://www.techprep.app/companies/agoda/rounds/architecture) lists this prompt and claims three or more reports.

### 2. Ticket and concert booking flash sale

**Grade A.** [LeetCode 7082771](https://leetcode.com/discuss/interview-experience/7082771/): Staff, Bangkok, interviewed July–August 2025, published 15 August 2025. A 60-minute architecture round on concert booking that behaves like a flash sale, covering scale, trade-offs, bottlenecks, metrics and telemetry. It gives no traffic number and no hold time.

**Grade B.** [Hello Interview, ticket booking system](https://www.hellointerview.com/community/questions/ticket-booking-system/cm4szwvht003pnqlrkhad2xjd?company=Agoda): two Staff entries, late July and late June 2026, round not stated. The page's general text covers assigned seats, general admission, holds and flash sales.

**Grade C.** TechPrep groups "Flash Sale / Concert & Hotel Booking" and claims four or more reports.

### 3. Payment gateway for 10 million daily users

**Grade A.** [LeetCode 8487700](https://leetcode.com/discuss/post/8487700/): Staff, Bangkok, May 2026 according to its title, published 28 August 2026. Round 3 was a payment gateway for 10 million daily active users, with transactions, a Stripe-like provider and reconciliation. The flight aggregator in the same post was Round 2.

**Grade B.** [Hello Interview, payment batch processing](https://www.hellointerview.com/community/questions/payment-batch-processing/cmavpegdk0067ad08ujhdbrjk?company=Agoda): one Staff entry, late November 2025. **Read this one carefully.** The page's general text describes 10,000 transactions a second in daily batches. The Agoda entry itself says something else: a payment gateway for 10 million daily users, Stripe integration and reconciliation. Nothing here shows that Agoda asked the 10,000-a-second batch problem.

**Grade C.** TechPrep lists a payment gateway and claims one or two reports.

### 4. Order orchestration

**Grade B.** [Hello Interview, order orchestrator service](https://www.hellointerview.com/community/questions/order-orchestrator-service/cmri6he7p1nyu08adu664c59p?company=Agoda): one Staff entry, mid-July 2026, with no extra note. The page's general text covers coordinating payment, inventory, vendors and customer messages. Round not stated.

### 5. Hotel reservation and inventory search

**Grade B.** [LeetCode 6859065](https://leetcode.com/discuss/interview-experience/6859065), read on 29 November 2026: Senior, Bangkok relocation, published 19 June 2025. A **platform** round on hotel inventory lookup that combines internal data with outside providers. That candidate's Round 3 was culture fit.

**Grade C.** TechPrep shows a "Hotel Reservation" card marked mid-level, and claims three or more reports for hotel reservation or inventory search. No first-hand Round 3 report was found.

### 6. Multi-region failover and replication

**Grade C only.** TechPrep groups several topics into one line: multi-datacenter failover, global replication, and a user in the US looking at a property in India. It claims three reports for the whole group. No original post was found, and no level, date or city is known. It is in the ten because it tests the skills a Staff round looks for, and because every other answer here depends on it.

### 7. Dynamic pricing rules

**Grade B.** [Hello Interview, pricing system](https://www.hellointerview.com/community/questions/pricing-system/cmri6hc6y1o9908adc1e8n2n3?company=Agoda): one Staff entry, mid-July 2026, with no extra note. The page's general text covers configurable prices, discounts, tiers and real-time calculation. Round not stated.

**Related, grade B.** [Hello Interview, flight pricing system](https://www.hellointerview.com/community/questions/flight-pricing-system/cmspdh2ze07gq08ad2s41j7q7?company=Agoda): one Staff entry, mid-August 2026, with no extra note. It is about offering prices **to** outside vendors, with fairness and rate limits. That is a different direction from question 1, so it is treated as an extension of question 7.

### 8. Marketplace payment splits

**Grade B.** [Hello Interview, payment orchestration layer](https://www.hellointerview.com/community/questions/payment-orchestration-layer/cmpsexroz0lar09ad79tx4i9l?company=Agoda): one Staff entry, late June 2026, with no extra note. The page's general text asks for multi-party splits and partial failures, and uses the word "atomic" across outside systems. Round not stated.

### 9. Price tracking and alerts

**Grade B.** [Hello Interview, product price tracker](https://www.hellointerview.com/community/questions/product-price-tracker/cmpele7t907y00ead5ml3e2qc?company=Agoda): one Staff entry, late June 2026, with no extra note. The page's general text covers price history across retailers, comparison and alerts. Round not stated.

### 10. URL shortener with idle expiry

**Grade A for the round, but an adjacent role and an older report.** [Reddit 1aooqat](https://www.reddit.com/r/Thailand/comments/1aooqat/agoda_architecture_interview_invitation_fe_full/): frontend or full-stack, Bangkok, third round, architecture. The candidate posted on 12 February 2024 to ask for advice, and answered on 22 March 2024 with what was asked: design a URL shortener, then keep links for 30 days **from last use**. The interview date itself is unknown. It is not a Staff backend report.

**Grade C.** TechPrep lists a URL shortener and claims one or two reports.

## Timeline, newest first

| Published or site date | Interview date | Source | Level and place | Round | What was asked | Used in |
|---|---|---|---|---|---|---|
| Late Nov 2026 (site) | Unknown | [Hello Interview, promotion system](https://www.hellointerview.com/community/questions/promotion-system-amazon/cmcgmmxxv01c0ad08pao9pe9d?company=Agoda) | Senior | Not stated | Review a booking design and add a promotion service | Not in the ten |
| 17 Oct 2026 | 8 Oct 2026 | LeetCode 8576144 | IC5 Backend Lead, place not stated | Round 3 | Flight search, 20–200 suppliers | 1 |
| 28 Aug 2026 | May 2026, from the title | LeetCode 8487700 | Staff, Bangkok | Round 3 | Payment gateway, 10M daily users | 3 |
| Mid-Aug 2026 (site) | Unknown | Hello Interview, flight pricing | Staff | Not stated | Pricing APIs for outside vendors | 7, extension |
| Late Jul ×2 and early Jul 2026 (site) | Unknown | Hello Interview, flight search | Staff | One says platform; others not stated | Flight search with paid supplier calls | 1 |
| Late Jul and late Jun 2026 (site) | Unknown | Hello Interview, ticket booking | Staff | Not stated | Ticket booking | 2 |
| Mid-Jul 2026 (site) | Unknown | Hello Interview, order orchestrator | Staff | Not stated | Order orchestration | 4 |
| Mid-Jul 2026 (site) | Unknown | Hello Interview, pricing system | Staff | Not stated | Pricing rules | 7 |
| 6 Jul 2026 | Unknown | Reddit 1up1lxm | Staff, Bangkok | Round 3 | Flight aggregation | 1 |
| Late Jun 2026 (site) | Unknown | Hello Interview, price tracker | Staff | Not stated | Price tracking and alerts | 9 |
| Late Jun 2026 (site) | Unknown | Hello Interview, payment orchestration | Staff | Not stated | Marketplace splits | 8 |
| 27 Feb 2026 | None given | [Blind l8tcce03](https://www.teamblind.com/post/tips-for-architecture-round-of-staff-software-engineer-role-frontend-at-agoda-l8tcce03) | Staff frontend | Asks for tips | No prompt named | Context |
| Mid-Feb 2026 (site) | Unknown | [Hello Interview, product data aggregator](https://www.hellointerview.com/community/questions/product-data-aggregator/cmliwsods0fe408admlsfvphw?company=Agoda) | Senior | Not stated | Fetch a product from 100+ vendors, one-hour expiry | Not in the ten |
| 29 Dec 2025 | "Last week", in a comment | [Blind moppf2uq](https://www.teamblind.com/post/agoda-staff-engineer-platform-and-system-design-moppf2uq) | Staff | Unclear | Design, testing and five minutes of code review; no product named | Context |
| Late Nov 2025 (site) | Unknown | Hello Interview, payment batch page | Staff | Not stated | Payment gateway, 10M daily users | 3 |
| 8 Oct 2025 | Unknown | [Reddit 1o157jc](https://www.reddit.com/r/developersIndia/comments/1o157jc/interview_experience_backend_staffsse_agoda/) | Staff/SSE, Bangkok | Round 3 | Compare supplied designs; design an undisclosed product | Supporting exercise |
| 15 Aug 2025 | Jul–Aug 2025 | LeetCode 7082771 | Staff, Bangkok | Architecture | Concert booking as a flash sale | 2 |
| 23 Jun 2025 | None given | [Blind u5a6i7zj](https://www.teamblind.com/post/agoda-staff-full-stack-bangkok-u5a6i7zj) | Staff full-stack, Bangkok | Asks for advice | No prompt; "hotel booking system" is the poster's own guess | Context |
| 19 Jun 2025 | Unknown | LeetCode 6859065 | Senior, Bangkok relocation | Platform | Hotel inventory lookup | 5 |
| 18 Jul 2024 | None given | [Blind l3x4fwwa](https://www.teamblind.com/post/agoda-design-and-architecture-round-l3x4fwwa) | Senior, stated in the reply | Design and architecture | The reply says real team scenarios, not standard prompts; none named | Context |
| Post 12 Feb 2024, answer 22 Mar 2024 | Unknown | Reddit 1aooqat | Frontend/full-stack, Bangkok | Third round | URL shortener, 30 days from last use | 10 |
| 18 Dec 2021 | Dec 2021 | [LeetCode 1633238](https://leetcode.com/discuss/interview-experience/1633238/) | Software Engineer, Bangkok | Round 3; a later manager round | Key-value store; movie seats in the later round | Not in the ten |

**Undated or secondary:** the TechPrep guide (marked as updated December 2026, claims ten sources); a [2daysbeforeinterview page](https://2daysbeforeinterview.com/experiences/fa99a5fe-dc88-11f1-8bbd-d3f8cba1080b) that claims a November 2026 Senior loop in Bangkok; a [Reddit repost](https://www.reddit.com/r/techjobs/comments/1xxgyqg/discussion_agoda_bangkok_senior_software_engineer/) of that same loop; a [Medium post](https://kr-viku.medium.com/%EF%B8%8F-my-agoda-interview-journey-from-first-call-to-offer-086385b03d33) with an unnamed Round 3 design; and a [Reddit thread](https://www.reddit.com/r/leetcode/comments/1rgbga1/agoda_architecture_interview_staff_software/) that only asks for experiences.

## Prompts that are not in the ten

Nothing found was dropped silently. Each prompt below has a reason and a place to prepare it.

| Prompt | Source and grade | Why it is not in the ten | Where to prepare it |
|---|---|---|---|
| Compare two supplied architectures | Reddit 1o157jc, A | First-hand Round 3 at Staff level, so do practice it. It is an exercise format with no named product, not a system to design | [Compare architectures](../individual-solutions/round3/07-compare-architectures.md) |
| Location sharing limited by time and place | 2daysbeforeinterview and its repost, C | One unverified secondary chain, Senior level | No answer in this playbook yet |
| WhatsApp or chat | TechPrep, C; the same secondary loop puts it in Round 4 | Few claims, not tied to Round 3 | No answer in this playbook yet |
| YouTube | TechPrep, C | One or two claims, no original | No answer in this playbook yet |
| Hotel review scraping with an ML summary | TechPrep, C | A targeted search found no original | Collection and parsing overlap with question 9 |
| Promotion or coupon system | Hello Interview, B, Senior, late November 2026, the newest entry found; a Glassdoor snippet | The Hello Interview note is a review of an existing booking design, not a new system | [Coupon design](../08-round3-payments-and-orchestration.md#part-e--coupon-system); question 7 covers the rules |
| Product collector for 100+ vendors | Hello Interview, B, Senior | A smaller variant of question 1 | [Product collector](../individual-solutions/round2/10-ecommerce-product-collector.md) |
| Flight pricing APIs for outside vendors | Hello Interview, B, Staff | Overlaps question 7; the direction differs from question 1 | [Pricing for vendors](../individual-solutions/round2/04-flight-pricing-external-vendors.md) |
| Daily payment batches at 10,000 a second | The general text of one Hello Interview page | The Agoda entry on that page describes the gateway instead | [Daily batches](../individual-solutions/round3/06-daily-batch-payment-10k-tps.md), as general practice |
| Distributed key-value store | LeetCode 1633238, A, 2021 | Five years old and for Software Engineer | [Key-value store](../individual-solutions/round3/09-distributed-key-value-store.md) |
| Movie-seat booking | LeetCode 1633238, a later manager round | The same correctness problem as question 2 | [Movie seats](../individual-solutions/round3/10-movie-seat-booking.md) |
| Flight booking, supplier booking APIs, vendor search and code reviews | Several reports, platform round | Platform-round material | [Round 2 answers](../individual-solutions/README.md#round-2--platform-api-and-code-review) |

## What could not be read

- **TechPrep:** the public guide was read. Its question cards beyond two titles are paid and were not opened. Its report counts are its own claims.
- **Hello Interview:** all ten Agoda system-design question pages and their timelines were read, except the fourth flight-search entry. The list of community solutions was seen; the solutions themselves were not read and are not used here.
- **Blind:** the public posts were read. Some comments need a sign-in and were not read.
- **Coverage:** this is what a careful search found. It is not every Agoda interview report on the internet, and it does not predict what you will be asked.
