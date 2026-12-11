from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collector.fetcher import HttpFetcher


class ProviderError(Exception):
    """Raised when a provider encounters an unrecoverable protocol or schema error."""


@dataclass(frozen=True)
class SourceMetadata:
    """Upstream repository metadata parsed from a source's index file."""

    source_name: str
    etag: str | None
    updated_at: str | None
    updated_unix: int | None
    raw_index: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MTProtoRecord:
    """Normalized MTProto proxy configuration record."""

    server: str
    port: int
    secret: str
    proxy_type: str
    category: str
    rank: int | None = None
    country: str | None = None
    rtt_ms: int | None = None
    uptime: float | None = None
    checks: int | None = None


@dataclass(frozen=True)
class V2RayRecord:
    """Normalized V2Ray configuration URI record."""

    uri_hash: str
    configuration_uri: str
    protocol: str
    category: str
    rank: int | None = None
    country: str | None = None


@dataclass(frozen=True)
class CategoryFetchResult:
    """Result for a single category downloaded and parsed by a provider."""

    category: str
    records: list[Any]
    downloaded_count: int
    skipped_invalid_count: int
    error: str | None = None


@dataclass(frozen=True)
class ProviderFetchResult:
    """Aggregated fetch result across all categories for a provider run."""

    metadata: SourceMetadata
    categories: dict[str, CategoryFetchResult]
    extra_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def total_downloaded(self) -> int:
        return sum(c.downloaded_count for c in self.categories.values())

    @property
    def total_valid(self) -> int:
        return sum(len(c.records) for c in self.categories.values())

    @property
    def total_skipped(self) -> int:
        return sum(c.skipped_invalid_count for c in self.categories.values())


class BaseProvider(ABC):
    """Abstract contract for independent proxy/configuration data providers."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Stable identifier for this provider (e.g. 'mtproto', 'v2ray')."""

    @property
    @abstractmethod
    def repository_url(self) -> str:
        """Canonical upstream GitHub repository URL."""

    @property
    @abstractmethod
    def index_url(self) -> str:
        """Primary raw URL for the upstream metadata index JSON."""

    @abstractmethod
    def check_metadata(
        self,
        fetcher: HttpFetcher,
        last_etag: str | None = None,
        last_updated_unix: int | None = None,
    ) -> SourceMetadata | None:
        """Fetch upstream index metadata; return None if unchanged since last run."""

    @abstractmethod
    def fetch_all(
        self, fetcher: HttpFetcher, metadata: SourceMetadata
    ) -> ProviderFetchResult:
        """Fetch, parse, and normalize all configured categories for this source."""
