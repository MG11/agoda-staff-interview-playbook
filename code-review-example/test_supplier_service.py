from __future__ import annotations

import time
import unittest
from decimal import Decimal

from supplier_service import (
    CacheError,
    Offer,
    OfferGroup,
    SearchQuery,
    SearchService,
    SearchUnavailableError,
    TransientSupplierError,
)


class FakeCache:
    def __init__(self) -> None:
        self.now = 0
        self.values: dict[str, tuple[int, tuple[OfferGroup, ...]]] = {}

    def get(self, key: str) -> tuple[OfferGroup, ...] | None:
        entry = self.values.get(key)
        if entry is None:
            return None
        expires_at, offers = entry
        if self.now >= expires_at:
            self.values.pop(key)
            return None
        return offers

    def set(
        self,
        key: str,
        offer_groups: tuple[OfferGroup, ...],
        ttl_seconds: int,
    ) -> None:
        self.values[key] = (self.now + ttl_seconds, offer_groups)

    def advance(self, seconds: int) -> None:
        self.now += seconds


class FakeSupplier:
    def __init__(
        self,
        offers: tuple[Offer, ...] = (),
        error: Exception | None = None,
        delay_seconds: float = 0,
    ) -> None:
        self.offers = offers
        self.error = error
        self.delay_seconds = delay_seconds
        self.calls = 0

    def search(
        self, query: SearchQuery, timeout_seconds: float
    ) -> tuple[Offer, ...]:
        self.calls += 1
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        if self.error is not None:
            raise self.error
        return self.offers


class FailingCache(FakeCache):
    def __init__(self, *, fail_get: bool = False, fail_set: bool = False) -> None:
        super().__init__()
        self.fail_get = fail_get
        self.fail_set = fail_set

    def get(self, key: str) -> tuple[OfferGroup, ...] | None:
        if self.fail_get:
            raise CacheError("cache unavailable")
        return super().get(key)

    def set(
        self,
        key: str,
        offer_groups: tuple[OfferGroup, ...],
        ttl_seconds: int,
    ) -> None:
        if self.fail_set:
            raise CacheError("cache unavailable")
        super().set(key, offer_groups, ttl_seconds)


def offer(supplier: str, total: str) -> Offer:
    return Offer(
        supplier_id=supplier,
        itinerary_key="TG-100|BKK-SIN|2026-12-10T10:00Z",
        fare_terms_key="ECONOMY|BAG20|NONREF",
        total=Decimal(total),
        currency="USD",
    )


QUERY = SearchQuery(
    origin="bkk",
    destination="sin",
    departure_date="2026-12-10",
    adults=1,
    currency="usd",
)


class SearchServiceTest(unittest.TestCase):
    def test_groups_comparable_offers_and_ranks_cheapest_first(self) -> None:
        cache = FakeCache()
        service = SearchService(
            {
                "a": FakeSupplier((offer("a", "120.00"),)),
                "b": FakeSupplier((offer("b", "110.00"),)),
            },
            cache,
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)

        group = result.offer_groups[0]
        self.assertEqual("b", group.best_offer.supplier_id)
        self.assertEqual(
            ("b", "a"),
            tuple(item.supplier_id for item in group.alternatives),
        )
        self.assertFalse(result.from_cache)

    def test_equal_price_uses_deterministic_supplier_tie_breaker(self) -> None:
        service = SearchService(
            {
                "b": FakeSupplier((offer("b", "110.00"),)),
                "a": FakeSupplier((offer("a", "110.00"),)),
            },
            FakeCache(),
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)

        self.assertEqual(
            "a", result.offer_groups[0].best_offer.supplier_id
        )

    def test_cache_respects_ttl_boundary(self) -> None:
        cache = FakeCache()
        supplier = FakeSupplier((offer("a", "120.00"),))
        service = SearchService(
            {"a": supplier},
            cache,
            cache_ttl_seconds=60,
        )
        self.addCleanup(service.close)

        service.search("partner-1", QUERY)
        cache.advance(59)
        cached = service.search("partner-1", QUERY)
        self.assertTrue(cached.from_cache)
        self.assertEqual(1, supplier.calls)

        cache.advance(1)
        refreshed = service.search("partner-1", QUERY)
        self.assertFalse(refreshed.from_cache)
        self.assertEqual(2, supplier.calls)

    def test_cache_is_isolated_by_partner(self) -> None:
        cache = FakeCache()
        supplier = FakeSupplier((offer("a", "120.00"),))
        service = SearchService({"a": supplier}, cache)
        self.addCleanup(service.close)

        service.search("partner-1", QUERY)
        service.search("partner-2", QUERY)

        self.assertEqual(2, supplier.calls)

    def test_returns_partial_result_with_explicit_failure(self) -> None:
        cache = FakeCache()
        successful = FakeSupplier((offer("a", "120.00"),))
        service = SearchService(
            {
                "a": successful,
                "b": FakeSupplier(error=TransientSupplierError("timeout")),
            },
            cache,
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)
        service.search("partner-1", QUERY)

        self.assertEqual(("b",), result.failed_suppliers)
        self.assertEqual(1, len(result.offer_groups))
        self.assertEqual(2, successful.calls)

    def test_raises_when_all_suppliers_fail(self) -> None:
        service = SearchService(
            {
                "a": FakeSupplier(error=TransientSupplierError("timeout")),
                "b": FakeSupplier(error=TransientSupplierError("unavailable")),
            },
            FakeCache(),
        )
        self.addCleanup(service.close)

        with self.assertRaises(SearchUnavailableError):
            service.search("partner-1", QUERY)

    def test_valid_empty_response_is_not_treated_as_outage(self) -> None:
        service = SearchService(
            {
                "a": FakeSupplier(()),
                "b": FakeSupplier(error=TransientSupplierError("timeout")),
            },
            FakeCache(),
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)

        self.assertEqual((), result.offer_groups)
        self.assertEqual(("b",), result.failed_suppliers)

    def test_slow_supplier_does_not_starve_fast_supplier(self) -> None:
        service = SearchService(
            {
                "slow": FakeSupplier(
                    (offer("slow", "100.00"),),
                    delay_seconds=0.05,
                ),
                "fast": FakeSupplier((offer("fast", "110.00"),)),
            },
            FakeCache(),
            deadline_seconds=0.01,
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)

        self.assertEqual(
            "fast", result.offer_groups[0].best_offer.supplier_id
        )
        self.assertEqual(("slow",), result.failed_suppliers)

    def test_timed_out_supplier_does_not_poison_next_request(self) -> None:
        service = SearchService(
            {
                "slow": FakeSupplier(
                    (offer("slow", "100.00"),),
                    delay_seconds=0.05,
                ),
                "fast": FakeSupplier((offer("fast", "110.00"),)),
            },
            FakeCache(),
            deadline_seconds=0.01,
        )
        self.addCleanup(service.close)

        first = service.search("partner-1", QUERY)
        second = service.search("partner-1", QUERY)

        self.assertEqual(
            "fast", first.offer_groups[0].best_offer.supplier_id
        )
        self.assertEqual(
            "fast", second.offer_groups[0].best_offer.supplier_id
        )

    def test_cache_read_failure_falls_back_to_live_search(self) -> None:
        service = SearchService(
            {"a": FakeSupplier((offer("a", "120.00"),))},
            FailingCache(fail_get=True),
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)

        self.assertFalse(result.from_cache)
        self.assertEqual(
            "a", result.offer_groups[0].best_offer.supplier_id
        )

    def test_cache_write_failure_keeps_valid_live_result(self) -> None:
        service = SearchService(
            {"a": FakeSupplier((offer("a", "120.00"),))},
            FailingCache(fail_set=True),
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)

        self.assertFalse(result.from_cache)
        self.assertEqual(
            "a", result.offer_groups[0].best_offer.supplier_id
        )


if __name__ == "__main__":
    unittest.main()

