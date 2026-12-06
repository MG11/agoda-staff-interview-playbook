# Runnable code-review refactor

## Start here: what this example teaches

Imagine Palm Hotel asks for comparable USD room offers from suppliers A and B.
A succeeds; B times out. The service should return A's valid offers with an explicit
partial signal, not say “there are no rooms” or cache that incomplete response as complete.
This is **search teaching code**, not booking/payment implementation or proof of inventory availability.

Read [the original review observations](../05-round2-code-review.md) first,
then [the service](supplier_service.py), [behavior tests](test_supplier_service.py),
and [regressions](test_review_regressions.py). The Java sketches are illustrative,
not the historical Python baseline. No exact original interview implementation is claimed.

### Follow a request without an architecture diagram

1. Build a canonical cache key: the same logical query has the same representation;
   partner identity, selected suppliers, and schema version prevent incorrect reuse.
2. Begin one monotonic deadline (elapsed time unaffected by wall-clock adjustments).
   Try the bounded cache lookup; a typed cache failure degrades to live search.
3. Call connectors (supplier-specific adapters) within remaining time and per-supplier
   bulkheads (limited independent worker capacity).
4. Validate currency, group comparable offers, retain supplier alternatives, and rank deterministically.
5. Return complete or explicit partial results; cache only complete validated results.
   A total supplier failure is an error, while a successful empty response is legitimately empty.

Injected cache/connectors/clocks let tests control failures and expiry without real
partner calls. Partner-aware cache keys protect reuse, but **do not authenticate callers**:
the production API must establish trusted partner identity before invoking this service.

### Historical observations → impact → correction → test

These findings were recorded in the December 3, 2026 review, not discovered by a new external audit.

| Observation | Business impact | Focused correction already implemented | How the existing test demonstrates it |
| --- | --- | --- | --- |
| E1: one worker serialized same-supplier requests | Healthy concurrent searches waited unnecessarily | Bounded multi-worker pool per supplier | `test_e1_concurrent_searches_do_not_queue_behind_one_worker` submits eight calls and verifies all succeed within their request budgets, which serial processing would not allow |
| E2: a different currency could enter ranking | Numerically cheap amounts looked cheaper despite incomparable units | Fail that supplier's whole response; do not cache it | `test_e2_other_currency_is_not_ranked_against_query_currency` verifies only USD alternatives remain and the JPY supplier is marked failed; it does not directly assert cache contents |
| E4: cache work was outside the request budget | Slow cache consumed the latency guarantee | Start deadline first; bound cache reads and writes | `test_e4_slow_cache_is_bounded_by_request_deadline` uses a slow cache and checks elapsed time |
| Saturated supplier capacity could invite queueing | Waiting work worsens overload | Skip immediately and mark response partial | `test_full_supplier_bulkhead_fails_fast_instead_of_queueing` occupies capacity then checks rejection without waiting |

The behavior suite separately proves exact TTL expiry, partner isolation, partial
versus total outage, valid emptiness, and cache-failure degradation. Those distinctions
are more meaningful than asserting that every internal helper was called.

**Trade-off:** skipping a saturated supplier loses coverage to preserve latency and
resource bounds. Threads remain occupied until a connector returns; the wrapper cannot
kill Python threads. Production adapters must enforce transport timeouts; async I/O
reduces thread cost but still needs concurrency limits and cancellation semantics.
Rejecting mixed currency is intentionally conservative; FX normalization is an alternative
only with an explicit rate/version/time contract.

Resources: [production test layers](../10-production-testing-observability.md),
[the dated review record](../13-three-pass-review-and-coverage.md), and
[audited technical references](../sources.md#technical-and-regulatory-references--december-3-2026-review).
The run command below checks the example; passing it does not certify a production platform.

This is a deliberately small Python example of the principles discussed in `../05-round2-code-review.md`:

- Supplier connectors and cache are injected.
- Cache keys include partner, suppliers, schema version, and canonical query.
- TTL units are explicit.
- Each request has one absolute monotonic deadline; every supplier call receives only the remaining time.
- Each supplier has a bounded bulkhead: its own pool of `supplier_concurrency` workers (default 16) guarded by a non-blocking `BoundedSemaphore`. A slow supplier is isolated from other suppliers. When its bulkhead is full, later calls to that supplier are skipped immediately (`supplier bulkhead full; skipped`) and the response is partial instead of queued. Python threads cannot be killed, so connectors must honor `timeout_seconds`. By Little's Law, 50 requests/s per instance × a 2 s supplier timeout ≈ 100 in-flight calls per supplier, or about 2,000 threads across 20 suppliers, which is why production uses async I/O with per-supplier semaphores.
- An offer in a currency other than the query currency invalidates that supplier's whole response with `InvalidSupplierResponseError`. The supplier is marked failed and nothing is cached, so mixed-currency totals are never ranked against each other (fail closed). The production alternative is normalization with a versioned FX snapshot that records `fx_rate_id` and `rate_as_of`.
- The deadline starts before the cache read. Every cache call runs on a dedicated bounded executor (`cache_concurrency=16`), waits at most `min(cache_timeout_seconds=0.05, remaining)`, and raises `CacheTimeoutError` on timeout or when the cache bulkhead is full. In production, prefer the cache client's own socket timeouts, keep the cache budget to about 5–10% of the deadline, and make writes asynchronous and best-effort.
- Partial failure is visible.
- Partial results are not cached as falsely complete results.
- Typed cache failures degrade to live search instead of failing or discarding a valid result.
- A total supplier outage is not returned as a successful empty result.
- Comparable offers are deterministically grouped while retaining every supplier alternative and provenance.

Run:

```bash
cd code-review-example
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v
```

The 15 tests are the 11 behavior tests in `test_supplier_service.py` plus `test_review_regressions.py`: three regressions for the December 3, 2026 review findings (same-supplier calls queued behind one worker, cross-currency ranking, and slow cache calls not bounded by the request deadline), which fail on the earlier code, and one test that a full supplier bulkhead fails fast.

This is interview teaching code, not a full production connector platform. The per-supplier bulkhead now exists; a real implementation would still add circuit breaking, tracing, async I/O, a durable result model, request coalescing, and authorization at the API boundary.

