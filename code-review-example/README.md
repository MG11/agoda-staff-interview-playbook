# Runnable code-review refactor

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

