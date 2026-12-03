# Round 2 — Code Review Playbook

The reported platform rounds often end with 10–15 minutes of Python or Java code containing supplier-specific branches. Review the supplied code before replacing it.

## 1. Speak in severity order

Use this order:

1. **Correctness and data/security risk**
2. **Failure handling and resource safety**
3. **API/contract semantics**
4. **Concurrency and performance**
5. **Testability and extensibility**
6. **Readability/style**

Opening:

> I will start with issues that can return incorrect data, leak tenant data, or amplify a dependency failure. Then I will cover testability and extensibility. I will distinguish required fixes from optional cleanup.

For every finding state:

```text
observation -> production impact -> minimum correction -> test
```

Example:

> The cache key omits supplier identity. Two suppliers with the same search parameters can receive each other's negotiated data. Add the authenticated tenant and data-shape version to the key, then add a negative cross-tenant test. This is a correctness/security fix, not an optimization.

## 2. High-value defects to find

### Correctness/security

- Tenant/supplier missing from cache key or database predicate.
- Client-provided supplier ID trusted instead of authenticated identity.
- Cached search treated as authoritative booking inventory.
- Money represented as `float`/`double`.
- Nonunique ordering used for pagination.
- Mutation performed by GET.
- Retried booking/payment call lacks idempotency.
- Shared mutable object or non-thread-safe map used by request threads.
- Stale update overwrites a newer version.
- Exception converted to an empty successful response.

### Reliability

- HTTP call without connect/read timeout.
- Retry of every exception or non-idempotent operation.
- Retry budget longer than caller deadline.
- New HTTP/DB client per request.
- Missing connection pooling/cleanup.
- Unbounded fan-out or thread creation.
- Sequential supplier calls.
- No per-supplier quota, concurrency limit, or circuit breaker.
- Queue with no bound/backpressure/DLQ.

### Cache

- TTL unit mismatch.
- No TTL or no freshness metadata.
- Cache key missing dimensions.
- Permanent caching of transient error or empty result.
- Stampede on expiry.
- Cache failure treated as service failure.
- Mutable cached value returned and modified by callers.

### Design/testability

- Service constructs concrete suppliers, clock, cache, or repository internally.
- Long `if/else` or `switch` on supplier.
- Supplier protocol/auth/normalization mixed into orchestration.
- Static/global state prevents isolation.
- Broad interface exposes methods clients do not need.
- Business logic depends directly on HTTP/JSON shape.

## 3. Example: flawed Java supplier search

```java
public List<Result> search(String vendor, SearchRequest request) {
    String key = request.getCity() + request.getDate();
    CacheEntry entry = CACHE.get(key);
    if (entry != null && entry.expiresAt > System.currentTimeMillis()) {
        return entry.results;
    }

    List<Result> results = new ArrayList<>();
    try {
        if (vendor.equals("A")) {
            VendorAClient client = new VendorAClient();
            results = client.call(request);
        } else if (vendor.equals("B")) {
            VendorBClient client = new VendorBClient();
            results = client.call(request);
        }
    } catch (Exception ignored) {
        return Collections.emptyList();
    }

    CACHE.put(key, new CacheEntry(results,
        System.currentTimeMillis() + 3600));
    return results;
}
```

## 4. Exact review

### Critical: cache isolation and key correctness

`vendor` and other result-affecting fields are absent. `city + date` is also collision-prone.

Impact:

- Vendor/tenant data can be mixed.
- Occupancy, currency, locale, membership, and filters can reuse an invalid result.

Minimum correction:

- Use a structured canonical key containing authenticated tenant/vendor and every result-affecting input.
- Include schema/config version.

Test:

- Same city/date but different tenant, occupancy, currency, and filters never collide.

### Critical: exceptions become false “no availability”

`catch (Exception)` returns an empty list, making vendor outage indistinguishable from a valid empty result.

Impact:

- Silent revenue loss.
- No retry signal or operational alert.
- The `catch` returns before `CACHE.put`, so a transient failure is not cached; it is returned as a false empty result. The cache-poisoning path is different: an unrecognized `vendor` falls through the `if/else if`, which has no `else`, so the empty `results` list is cached for the TTL as legitimate emptiness. Because the key also omits vendor, valid vendors with the same city and date then receive that empty entry.

Minimum correction:

- Catch typed transport/timeout/protocol exceptions.
- Reject an unknown vendor with a typed error before any call or cache write; a connector registry (§5) removes the branch entirely.
- Log/metric with request and supplier correlation.
- Return a partial-result error or throw a domain exception.
- Cache only validated successful responses; negative-cache genuine no-result briefly if desired.

Test:

- A supplier timeout yields a failure or partial signal, not `[]`.
- An unknown vendor is rejected, and nothing is written to the cache.

### High: TTL unit bug

`System.currentTimeMillis() + 3600` adds 3.6 seconds, not one hour.

Minimum correction:

```java
System.currentTimeMillis() + Duration.ofHours(1).toMillis()
```

Better: inject a `Clock` and use `Instant`.

Boundary tests:

- Valid immediately before expiry.
- Invalid at expiry.
- No dependence on wall-clock sleeps.

### High: concrete clients are created inside business logic

Impact:

- No shared connection pool.
- Hard to configure timeouts/auth.
- Unit tests require real constructors or static mocking.
- Every supplier requires modifying this method.

Minimum correction:

- Inject `Map<SupplierId, SupplierConnector>` or a registry.
- Reuse configured clients.

### High: no timeout/deadline or isolation

The shown `call` may block indefinitely. Add connect/read timeout, caller deadline propagation, per-supplier concurrency limit, retry policy, and circuit breaker in the connector layer.

### Medium: mutable cache result

Returning the same mutable `List` lets callers corrupt cached state. Store/return an immutable copy.

### Medium: global cache and concurrency

The code does not establish thread safety, capacity, eviction, or distributed behavior. Prefer an injected cache abstraction and an implementation with explicit limits/metrics.

## 5. Focused Java refactor shape

Sketch only: it has not been compiled, and helper types such as `SearchKey`, `Deadline`, and `FanOutResult` are assumed.

```java
public interface SupplierConnector {
    SupplierId id();
    List<Offer> search(SearchQuery query, Deadline deadline)
        throws SupplierException;
}

public final class SearchService {
    private final Map<SupplierId, SupplierConnector> connectors;
    private final SearchCache cache;
    private final Duration ttl;
    private final Clock clock;

    public SearchService(
        Collection<SupplierConnector> connectors,
        SearchCache cache,
        Duration ttl,
        Clock clock
    ) {
        this.connectors = connectors.stream()
            .collect(Collectors.toUnmodifiableMap(
                SupplierConnector::id,
                Function.identity()));
        this.cache = cache;
        this.ttl = ttl;
        this.clock = clock;
    }

    public SearchResponse search(
        AuthenticatedPartner partner,
        SearchQuery query,
        Deadline deadline
    ) {
        SearchKey key = SearchKey.from(partner.id(), query);
        Optional<CachedOffers> hit = cache.get(key, clock.instant());
        if (hit.isPresent()) {
            return SearchResponse.cached(hit.get());
        }

        // Orchestrate configured connectors in parallel with bounded concurrency.
        // Invalid responses count as supplier failures; throw
        // SearchUnavailableException if no supplier succeeds.
        FanOutResult result = fetchAndNormalize(partner, query, deadline);
        if (!result.complete()) {
            // Partial results are returned with failure metadata, never cached.
            return SearchResponse.partial(result.offers(), result.failedSuppliers());
        }
        cache.put(key, List.copyOf(result.offers()), clock.instant().plus(ttl));
        return SearchResponse.fresh(result.offers());
    }
}
```

Do not spend the interview implementing a framework. Explain that connector construction/configuration can use the application's existing DI container; the important boundary is the interface and ownership.

## 6. Example: flawed Python booking code

```python
cache = {}

def create_booking(user_id, offer_id, extras=[]):
    try:
        offer = cache.get(offer_id)
        response = requests.get(
            f"https://supplier/book?offer={offer_id}&user={user_id}"
        )
        if response.status_code == 200:
            db.execute(
                f"INSERT INTO bookings VALUES ('{user_id}', '{offer_id}')"
            )
            extras.append("booked")
            return True
    except Exception:
        return False
```

## 7. Exact Python review

- `GET` performs a booking mutation. Use a supplier booking/hold `POST`.
- User and offer are placed in the URL, leaking data to logs and enabling encoding/injection issues.
- No timeout, auth, retry classification, or idempotency key.
- Cached offer is not checked for absence, age, owner, or authoritative inventory.
- Booking is persisted only after supplier success, but a timeout can leave supplier success/local failure as an unknown outcome.
- SQL string interpolation is injection-prone and lacks a transaction.
- Broad exception handling destroys the distinction between decline, timeout, unknown, and local failure.
- Mutable default `extras=[]` leaks state across calls.
- Boolean return is too weak for a durable workflow.
- Global cache and database dependencies prevent focused tests.

Minimum correction before architectural refactor:

```python
def create_booking(user_id: str, offer_id: str, extras: list[str] | None = None):
    extras = [] if extras is None else extras
    ...
```

That fixes only the mutable default. It does **not** make the workflow production-safe. Say this explicitly.

## 8. Better booking boundary

```python
class SupplierGateway(Protocol):
    def create_hold(
        self,
        offer: Offer,
        idempotency_key: str,
        timeout_seconds: float,
    ) -> Hold:
        ...


class BookingRepository(Protocol):
    def get_or_create(
        self,
        customer_id: str,
        idempotency_key: str,
        request_hash: str,
    ) -> Booking:
        ...

    def transition(
        self,
        booking_id: str,
        expected_version: int,
        new_state: BookingState,
        details: Mapping[str, object],
    ) -> Booking:
        ...
```

The service should persist workflow state before/around external calls, use stable downstream idempotency keys, represent `UNKNOWN`, and let reconciliation resolve uncertain outcomes.

## 9. Dependency injection: what to say

Dependency injection is not valuable merely because it enables mocks. It:

- Makes ownership/lifetime of HTTP and DB clients explicit.
- Centralizes configuration, timeouts, authentication, and pooling.
- Allows connector implementations to vary behind a stable contract.
- Enables deterministic clock/cache/failure tests.
- Removes hidden global state.

Avoid turning every data object into an interface. Inject side-effecting boundaries and policy that genuinely varies.

## 10. Exception handling: what to say

Create a small domain taxonomy:

```text
InvalidRequest          -> 400, no retry
Unauthorized/Forbidden  -> 401/403, no retry until credentials change
SupplierRejected        -> business result, usually no automatic retry
SupplierRateLimited     -> retry after declared delay if deadline permits
SupplierTimeout         -> transient or UNKNOWN depending on operation
SupplierUnavailable     -> transient
ProtocolViolation       -> alert/quarantine; usually no blind retry
InternalInvariantError  -> 500 and page/alert
```

For reads, a timeout can yield partial results. For writes, timeout may mean the operation succeeded remotely; query status or reconcile before retrying unless the same idempotency key is guaranteed.

Never:

- Catch `Exception` and return success-shaped empty data.
- Log and rethrow at every layer, causing duplicate noisy logs.
- Include secrets or full PII in exceptions.
- Retry validation or authorization failures.

## 11. Cache TTL review

Ask:

- What business freshness does TTL represent?
- Is it seconds, milliseconds, or a duration type?
- Is expiry based on wall clock or monotonic duration?
- Is stale-while-revalidate permitted?
- Are failures/empty results cached differently?
- Is TTL jittered?
- Does a write invalidate or version the key?
- Can clock movement produce incorrect behavior?

Prefer duration types and an injected clock:

```python
expires_at = clock.now() + timedelta(hours=1)
```

Tests should advance a fake clock; do not sleep.

## 12. Extensibility without overengineering

Use:

- `SupplierConnector` strategy interface for protocol differences.
- Registry/map for selecting a connector.
- Factory/DI configuration at application composition time.
- Shared decorators/middleware for metrics, quota, retry, and circuit breaking.

Avoid:

- A new subclass for every tiny rule.
- One generic connector with dozens of nullable settings.
- `if supplier == ...` in orchestration.
- A factory that still contains all supplier business logic.

## 13. Review summary template

> The first required fixes are tenant-safe keys/queries, correct mutation semantics, bounded dependency calls, and preserving failure state instead of returning empty success. Next I would inject long-lived connector/cache/repository boundaries and replace supplier branches with a registry. I would verify this through cross-tenant, timeout/unknown-outcome, TTL-boundary, idempotency, and partial-result tests. Parallel fan-out and cache optimizations come after correctness and isolation.

