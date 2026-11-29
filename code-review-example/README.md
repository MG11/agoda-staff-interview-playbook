# Runnable code-review refactor

This is a deliberately small Python example of the principles discussed in `../05-round2-code-review.md`:

- Supplier connectors and cache are injected.
- Cache keys include partner, suppliers, schema version, and canonical query.
- TTL units are explicit.
- Supplier calls use per-supplier isolation, one absolute monotonic deadline, and a connector timeout contract so a slow supplier cannot starve fast suppliers or later requests.
- Partial failure is visible.
- Partial results are not cached as falsely complete results.
- Typed cache failures degrade to live search instead of failing or discarding a valid result.
- A total supplier outage is not returned as a successful empty result.
- Comparable offers are deterministically grouped while retaining every supplier alternative and provenance.

Run:

```bash
cd code-review-example
python3 -m unittest -v
```

This is interview teaching code, not a full production connector platform. A real implementation would add per-supplier timeout/bulkhead/circuit-breaker policies, tracing, a durable result model, request coalescing, cancellation-aware async I/O, and authorization at the API boundary.

