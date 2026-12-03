from __future__ import annotations

import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from supplier_service import Offer, SearchService, SearchUnavailableError
from test_supplier_service import QUERY, FakeCache, FakeSupplier, offer


class SlowCache(FakeCache):
    def __init__(self, delay_seconds: float) -> None:
        super().__init__()
        self.delay_seconds = delay_seconds

    def get(self, key):
        time.sleep(self.delay_seconds)
        return super().get(key)

    def set(self, key, offer_groups, ttl_seconds):
        time.sleep(self.delay_seconds)
        super().set(key, offer_groups, ttl_seconds)


class ReviewRegressionTest(unittest.TestCase):
    def test_e1_concurrent_searches_do_not_queue_behind_one_worker(self) -> None:
        service = SearchService(
            {"a": FakeSupplier((offer("a", "120.00"),), delay_seconds=0.1)},
            FakeCache(),
            deadline_seconds=0.35,
        )
        self.addCleanup(service.close)

        def run_search(_: int) -> str:
            try:
                return service.search("partner-1", QUERY).offer_groups[0].best_offer.supplier_id
            except SearchUnavailableError:
                return "unavailable"

        with ThreadPoolExecutor(max_workers=8) as callers:
            outcomes = list(callers.map(run_search, range(8)))

        self.assertEqual(["a"] * 8, outcomes)

    def test_e2_other_currency_is_not_ranked_against_query_currency(self) -> None:
        jpy_offer = Offer(
            supplier_id="jpy",
            itinerary_key="TG-100|BKK-SIN|2026-12-10T10:00Z",
            fare_terms_key="ECONOMY|BAG20|NONREF",
            total=Decimal("95"),
            currency="JPY",
        )
        service = SearchService(
            {
                "usd": FakeSupplier((offer("usd", "120.00"),)),
                "jpy": FakeSupplier((jpy_offer,)),
            },
            FakeCache(),
        )
        self.addCleanup(service.close)

        result = service.search("partner-1", QUERY)

        currencies = {
            item.currency
            for group in result.offer_groups
            for item in group.alternatives
        }
        self.assertEqual({"USD"}, currencies)
        self.assertEqual(("jpy",), result.failed_suppliers)

    def test_e4_slow_cache_is_bounded_by_request_deadline(self) -> None:
        service = SearchService(
            {"a": FakeSupplier((offer("a", "120.00"),))},
            SlowCache(delay_seconds=0.5),
            deadline_seconds=0.2,
        )
        self.addCleanup(service.close)

        started = time.monotonic()
        result = service.search("partner-1", QUERY)
        elapsed = time.monotonic() - started

        self.assertFalse(result.from_cache)
        self.assertEqual("a", result.offer_groups[0].best_offer.supplier_id)
        self.assertLess(elapsed, 0.4)


class PatchedOnlyBulkheadTest(unittest.TestCase):
    def test_full_supplier_bulkhead_fails_fast_instead_of_queueing(self) -> None:
        started = threading.Event()
        release = threading.Event()

        class BlockingSupplier:
            def search(self, query, timeout_seconds):
                started.set()
                release.wait(timeout_seconds)
                return (offer("slow", "100.00"),)

        service = SearchService(
            {
                "slow": BlockingSupplier(),
                "fast": FakeSupplier((offer("fast", "110.00"),)),
            },
            FakeCache(),
            deadline_seconds=1.0,
            supplier_concurrency=1,
        )
        self.addCleanup(service.close)
        self.addCleanup(release.set)

        with ThreadPoolExecutor(max_workers=1) as caller:
            first = caller.submit(service.search, "partner-1", QUERY)
            self.assertTrue(started.wait(1.0))
            began = time.monotonic()
            second = service.search("partner-1", QUERY)
            elapsed = time.monotonic() - began
            release.set()
            first.result()

        self.assertEqual(("slow",), second.failed_suppliers)
        self.assertEqual("fast", second.offer_groups[0].best_offer.supplier_id)
        self.assertLess(elapsed, 0.5)


if __name__ == "__main__":
    unittest.main()
