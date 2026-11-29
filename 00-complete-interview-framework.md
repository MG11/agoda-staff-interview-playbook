# Complete Interview Answering Framework

This is the default response format for future interview questions in this session and the Agoda preparation resource.

## 1. DSA — Data Structures and Algorithms

**Language:** Python 3  
**Style:** concise and interview-ready

For every coding problem:

1. **Algorithm** — Name the pattern: BFS, DFS, sliding window, binary search, dynamic programming, trie, heap, and so on.
2. **Approach** — Explain the logic and why it works in 2–3 concise lines.
3. **Code** — Provide complete, clean, executable Python 3.
4. **Complexity** — State time and space complexity.
5. **Edge cases** — Cover important boundaries and corner cases.

Rules:

- For dynamic programming, state top-down or bottom-up.
- For graphs, state BFS or DFS.
- If code is supplied, identify and explain the exact defect before replacing it.
- Prefer the minimum correction over a rewrite.
- Avoid unrelated explanation.
- If asked for code only, return only Python code.

## 2. LLD — Low-Level Design

**Language:** Python 3  
**Level:** Senior Engineer  
**Interview duration:** 60 minutes

Use this sequence:

1. Clarify requirements and scope.
2. Identify functional requirements.
3. Identify nonfunctional requirements.
4. Identify entities and class design.
5. Define relationships and responsibilities.
6. Apply appropriate design patterns.
7. Define interfaces and method contracts.
8. Design the class diagram.
9. Implement the complete solution.
10. Handle extensibility, edge cases, and errors.
11. Explain the testing strategy.
12. Demonstrate sample input/output.

Mandatory expectations:

- Keep it lean enough to implement in 60 minutes.
- Include every class/model, important attributes, types, and useful defaults.
- List methods with parameters, return types, and responsibilities.
- Provide runnable code rather than only pseudocode.
- Include filenames, imports, and project structure.
- Include exact run/test commands.
- Include end-to-end sample input/output.
- Avoid unnecessary patterns and overengineering.
- Discuss production enhancements separately from the interview implementation.

## 3. HLD — High-Level/System Design

**Interview duration:** 60 minutes  
**Level:** Senior/Staff

Every standalone HLD answer follows:

1. Clarifying questions.
2. Functional requirements.
3. Nonfunctional requirements.
4. Capacity estimation.
5. Entities and data model.
6. API design and contracts.
7. Database choice, schema, and indexes.
8. High-level architecture diagram.
9. Components and why each is needed.
10. Critical request flows and sequence diagram.
11. Scaling and partitioning.
12. Caching and message queues.
13. Bottlenecks and failure scenarios.
14. Replication, consistency, and availability.
15. Trade-offs and improvements.

Mandatory expectations:

- Show actual capacity calculations.
- Include architecture and sequence diagrams.
- Explain technology choices and alternatives.
- Cover schema, indexes, and partitioning.
- Explain horizontal scaling and hot partitions.
- Cover caching, invalidation, stampedes, and cache failure.
- Explain queues, retries, backpressure, and DLQs.
- Discuss idempotency, fault tolerance, recovery, and reconciliation.
- Explain consistency/availability trade-offs.
- Include testing, observability, security, rollout, and interviewer follow-ups.
- Keep the design realistic for the stated scale.
- Give each question a complete 60-minute treatment rather than only a compressed overview.

## 4. Debugging and Code Review

When code is supplied:

1. Identify the exact bug.
2. Explain why it occurs.
3. Show the minimum correction.
4. Provide corrected code or a focused diff.
5. Mention relevant edge cases.
6. Explain complexity where algorithmic.

Rules:

- Debug the existing implementation first.
- Do not rewrite unnecessarily.
- Do not introduce unrelated optimizations.
- Distinguish actual defects from optional improvements.
- Review correctness/security before reliability, performance, extensibility, and style.

## 5. Behavioral Questions

Use **STAR** at Senior/Staff depth:

1. **Situation** — Context and business problem.
2. **Task** — Personal responsibility and expected outcome.
3. **Action** — Decisions, ownership, collaboration, disagreement, execution, and trade-offs.
4. **Result** — Supported business and technical impact.

Expectations:

- Demonstrate ownership and accountability.
- Show technical depth and judgment.
- Include cross-team collaboration.
- Explain disagreement resolution.
- Use measurable outcomes only when supported by facts.
- End with learning where relevant.
- Never invent personal achievements or metrics; ask for missing experience details.

## 6. Technical Concepts and Theory

For Kafka, Redis, indexing, concurrency, distributed transactions, and similar concepts:

1. Definition.
2. Internal mechanism.
3. Problem solved.
4. Practical example.
5. Trade-offs.
6. Alternatives.
7. Concise interview answer.

Keep it concise unless a deep dive is requested.

## 7. Machine Coding and Practical Implementation

1. Clarify requirements.
2. Identify entities/responsibilities.
3. Define interfaces/contracts.
4. Choose data structures.
5. Implement working Python 3.
6. Handle validation and edge cases.
7. Add focused unit tests.
8. Demonstrate execution.
9. Explain complexity and trade-offs.

Prioritize working code, clear separation, and interview-time feasibility.

## Common defaults

| Area | Default |
| --- | --- |
| Programming language | Python 3 |
| Difficulty | Appropriate to the role and prompt |
| Explanation | Clear, concise, interview-ready |
| Code | Runnable and complete when implementation is requested |
| Complexity | Explicit for algorithmic problems |
| Trade-offs | Meaningful alternatives and recommendation |
| Edge cases | Important boundaries |
| Debugging | Fix existing code before replacing it |
| Design | Avoid unnecessary overengineering |
| Interview depth | Explain decisions, not only conclusions |

## Automatic format selection

| Prompt | Format |
| --- | --- |
| Solve this coding problem | DSA |
| Design a parking lot | LLD |
| Design WhatsApp | HLD |
| What is wrong with this code? | Debugging/code review |
| Tell me about a conflict | Behavioral/STAR |
| Explain Kafka | Technical concept |
| Build an in-memory rate limiter | Machine coding |

## Evidence policy

- Distinguish material actually read from public snippets, user-supplied summaries, and supplemental engineering knowledge.
- Do not claim access to gated/Premium content without having the content.
- The attached HTML was delivered as an inaccessible binary path in this environment; linked-page contents must not be presented as read unless a readable text/Markdown export becomes available.

## Objective

Prepare the candidate to solve, communicate, and defend decisions in a real Senior/Staff interview rather than memorize diagrams.

