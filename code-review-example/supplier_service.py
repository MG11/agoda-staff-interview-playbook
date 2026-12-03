from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any, Callable, Mapping, Protocol, Sequence


class SupplierError(Exception):
    """Base class for expected supplier failures."""


class TransientSupplierError(SupplierError):
    """A retryable transport or supplier-availability failure."""


class InvalidSupplierResponseError(SupplierError):
    """The supplier response violated the connector contract."""


class SearchUnavailableError(Exception):
    """Raised when no supplier produced a valid response."""


class CacheError(Exception):
    """An expected cache transport or availability failure."""


class CacheTimeoutError(CacheError):
    """The cache did not answer within its share of the request budget."""


@dataclass(frozen=True)
class SearchQuery:
    origin: str
    destination: str
    departure_date: str
    adults: int
    currency: str
    filters: tuple[str, ...] = ()


@dataclass(frozen=True)
class Offer:
    supplier_id: str
    itinerary_key: str
    fare_terms_key: str
    total: Decimal
    currency: str

    @property
    def comparable_key(self) -> tuple[str, str, str]:
        return (self.itinerary_key, self.fare_terms_key, self.currency)


@dataclass(frozen=True)
class OfferGroup:
    comparable_key: tuple[str, str, str]
    alternatives: tuple[Offer, ...]

    @property
    def best_offer(self) -> Offer:
        return self.alternatives[0]


@dataclass(frozen=True)
class SearchResult:
    offer_groups: tuple[OfferGroup, ...]
    failed_suppliers: tuple[str, ...]
    from_cache: bool


class SupplierClient(Protocol):
    def search(
        self, query: SearchQuery, timeout_seconds: float
    ) -> Sequence[Offer]:
        ...


class SearchCache(Protocol):
    def get(self, key: str) -> tuple[OfferGroup, ...] | None:
        ...

    def set(
        self,
        key: str,
        offer_groups: tuple[OfferGroup, ...],
        ttl_seconds: int,
    ) -> None:
        ...


class SearchService:
    def __init__(
        self,
        clients: Mapping[str, SupplierClient],
        cache: SearchCache,
        *,
        cache_ttl_seconds: int = 3600,
        deadline_seconds: float = 2.0,
        supplier_concurrency: int = 16,
        cache_timeout_seconds: float = 0.05,
        cache_concurrency: int = 16,
        monotonic: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        if not clients:
            raise ValueError("at least one supplier client is required")
        if cache_ttl_seconds <= 0:
            raise ValueError("cache_ttl_seconds must be positive")
        if deadline_seconds <= 0:
            raise ValueError("deadline_seconds must be positive")
        if supplier_concurrency <= 0 or cache_concurrency <= 0:
            raise ValueError("concurrency limits must be positive")
        if cache_timeout_seconds <= 0:
            raise ValueError("cache_timeout_seconds must be positive")

        self._clients = dict(clients)
        self._cache = cache
        self._cache_ttl_seconds = cache_ttl_seconds
        self._deadline_seconds = deadline_seconds
        self._cache_timeout_seconds = cache_timeout_seconds
        self._monotonic = monotonic
        self._executors = {
            supplier_id: ThreadPoolExecutor(
                max_workers=supplier_concurrency,
                thread_name_prefix=f"supplier-{supplier_id}",
            )
            for supplier_id in self._clients
        }
        # One permit per worker: a full bulkhead rejects instead of queueing.
        self._permits = {
            supplier_id: threading.BoundedSemaphore(supplier_concurrency)
            for supplier_id in self._clients
        }
        self._cache_executor = ThreadPoolExecutor(
            max_workers=cache_concurrency,
            thread_name_prefix="search-cache",
        )
        self._cache_permits = threading.BoundedSemaphore(cache_concurrency)
        self._logger = logger or logging.getLogger(__name__)

    def close(self) -> None:
        for executor in (*self._executors.values(), self._cache_executor):
            executor.shutdown(wait=True, cancel_futures=True)

    def __enter__(self) -> SearchService:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def search(self, partner_id: str, query: SearchQuery) -> SearchResult:
        deadline_at = self._monotonic() + self._deadline_seconds
        key = self._cache_key(partner_id, query)
        try:
            cached = self._call_cache(deadline_at, self._cache.get, key)
        except CacheError as exc:
            cached = None
            self._logger.warning(
                "cache read failed; using live suppliers",
                extra={"error": type(exc).__name__},
            )
        if cached is not None:
            return SearchResult(cached, (), True)

        futures: dict[Future[Sequence[Offer]], str] = {}
        failed: list[str] = []
        for supplier_id, client in self._clients.items():
            future = self._submit_supplier(
                supplier_id, client, query, deadline_at
            )
            if future is None:
                failed.append(supplier_id)
                self._logger.warning(
                    "supplier bulkhead full; skipped",
                    extra={"supplier_id": supplier_id},
                )
            else:
                futures[future] = supplier_id

        done, pending = wait(
            futures,
            timeout=max(0.0, deadline_at - self._monotonic()),
        )
        for future in pending:
            future.cancel()

        offers: list[Offer] = []
        failed.extend(futures[future] for future in pending)
        successful_suppliers = 0

        for future in done:
            supplier_id = futures[future]
            try:
                supplier_offers = future.result()
            except SupplierError as exc:
                failed.append(supplier_id)
                self._logger.warning(
                    "supplier search failed",
                    extra={"supplier_id": supplier_id, "error": type(exc).__name__},
                )
                continue
            except Exception:
                failed.append(supplier_id)
                self._logger.exception(
                    "unexpected supplier connector failure",
                    extra={"supplier_id": supplier_id},
                )
                continue

            successful_suppliers += 1
            offers.extend(supplier_offers)

        if successful_suppliers == 0:
            raise SearchUnavailableError(
                f"no supplier completed successfully; failed={sorted(failed)}"
            )

        offer_groups = self._group_offers(offers)
        if not failed:
            try:
                self._call_cache(
                    deadline_at,
                    self._cache.set,
                    key,
                    offer_groups,
                    self._cache_ttl_seconds,
                )
            except CacheError as exc:
                self._logger.warning(
                    "cache write failed; returning live result",
                    extra={"error": type(exc).__name__},
                )
        return SearchResult(
            offer_groups, tuple(sorted(failed)), False
        )

    def _search_with_deadline(
        self,
        client: SupplierClient,
        query: SearchQuery,
        deadline_at: float,
    ) -> Sequence[Offer]:
        remaining = deadline_at - self._monotonic()
        if remaining <= 0:
            raise TransientSupplierError(
                "search deadline elapsed before supplier call started"
            )
        offers = client.search(query, remaining)
        expected_currency = query.currency.upper()
        mismatched = sum(
            1 for offer in offers if offer.currency.upper() != expected_currency
        )
        if mismatched:
            raise InvalidSupplierResponseError(
                f"{mismatched} offer(s) not priced in {expected_currency}"
            )
        return offers

    def _submit_supplier(
        self,
        supplier_id: str,
        client: SupplierClient,
        query: SearchQuery,
        deadline_at: float,
    ) -> Future[Sequence[Offer]] | None:
        permits = self._permits[supplier_id]
        if not permits.acquire(blocking=False):
            return None
        try:
            future = self._executors[supplier_id].submit(
                self._search_with_deadline, client, query, deadline_at
            )
        except BaseException:
            permits.release()
            raise
        # Done callbacks also run on cancellation, so permits cannot leak.
        future.add_done_callback(lambda _: permits.release())
        return future

    def _call_cache(
        self,
        deadline_at: float,
        operation: Callable[..., Any],
        *args: Any,
    ) -> Any:
        # Production: prefer the cache client's own socket timeout.
        budget = min(
            self._cache_timeout_seconds,
            max(0.0, deadline_at - self._monotonic()),
        )
        if not self._cache_permits.acquire(blocking=False):
            raise CacheTimeoutError("cache bulkhead full")
        try:
            future = self._cache_executor.submit(operation, *args)
        except BaseException:
            self._cache_permits.release()
            raise
        future.add_done_callback(lambda _: self._cache_permits.release())
        try:
            return future.result(timeout=budget)
        except FutureTimeoutError as exc:
            raise CacheTimeoutError("cache call exceeded its budget") from exc

    def _cache_key(self, partner_id: str, query: SearchQuery) -> str:
        canonical = {
            "schema_version": 1,
            "partner_id": partner_id,
            "suppliers": sorted(self._clients),
            "query": {
                **asdict(query),
                "origin": query.origin.upper(),
                "destination": query.destination.upper(),
                "currency": query.currency.upper(),
                "filters": sorted(query.filters),
            },
        }
        encoded = json.dumps(
            canonical, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return f"search:v1:{hashlib.sha256(encoded).hexdigest()}"

    @staticmethod
    def _group_offers(
        offers: Sequence[Offer],
    ) -> tuple[OfferGroup, ...]:
        grouped: dict[tuple[str, str, str], list[Offer]] = {}
        for offer in offers:
            grouped.setdefault(offer.comparable_key, []).append(offer)

        offer_groups = [
            OfferGroup(
                comparable_key=key,
                alternatives=tuple(
                    sorted(
                        alternatives,
                        key=lambda offer: (
                            offer.total,
                            offer.supplier_id,
                        ),
                    )
                ),
            )
            for key, alternatives in grouped.items()
        ]
        return tuple(
            sorted(
                offer_groups,
                key=lambda group: (
                    group.best_offer.total,
                    group.comparable_key,
                    group.best_offer.supplier_id,
                ),
            )
        )

