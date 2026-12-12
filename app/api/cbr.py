import asyncio
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Optional

import httpx
from loguru import logger


@dataclass(frozen=True)
class CurrencyRate:
    """One currency entry parsed from the daily CBR document."""

    code: str
    name: str
    nominal: int
    value: float


def _child_text(element: ET.Element, tag: str) -> Optional[str]:
    child = element.find(tag)
    if child is None or child.text is None:
        return None
    text = child.text.strip()
    return text or None


def parse_valute(element: ET.Element) -> Optional[CurrencyRate]:
    """Parse one Valute element; return None (and skip it) when malformed.

    A single broken entry must not lose the whole daily document.
    """
    code = _child_text(element, "CharCode")
    name = _child_text(element, "Name")
    nominal_text = _child_text(element, "Nominal")
    value_text = _child_text(element, "Value")

    if code is None or name is None or nominal_text is None or value_text is None:
        logger.warning("Skipping malformed Valute element: missing code, name, nominal or value")
        return None

    try:
        nominal = int(nominal_text)
        value = float(value_text.replace(",", "."))
    except ValueError:
        logger.warning(f"Skipping Valute {code}: not a number (nominal={nominal_text!r}, value={value_text!r})")
        return None

    if nominal <= 0 or value <= 0:
        logger.warning(f"Skipping Valute {code}: non-positive nominal or value ({nominal}, {value})")
        return None

    return CurrencyRate(code=code.upper(), name=name, nominal=nominal, value=value)


def parse_document(xml_data: str) -> dict[str, CurrencyRate]:
    """Parse the whole daily document into {code: rate}; {} on bad XML."""
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as exc:
        logger.error(f"XML parsing error: {exc}")
        return {}

    rates: dict[str, CurrencyRate] = {}
    for element in root.findall("Valute"):
        rate = parse_valute(element)
        if rate is not None:
            rates[rate.code] = rate
    return rates


class CBRClient:
    """Fetches and caches the daily CBR document.

    The CBR publishes one document per day holding every currency, so the
    client downloads it at most once per ``cache_ttl_seconds`` window and
    answers every rate question from the parsed cache. One reused
    ``httpx.AsyncClient`` serves all requests.
    """

    def __init__(
        self,
        api_url: str,
        timeout: float = 10.0,
        cache_ttl_seconds: int = 3600,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.api_url = api_url
        self.timeout = timeout
        self.cache_ttl_seconds = cache_ttl_seconds
        self._transport = transport
        self._client: Optional[httpx.AsyncClient] = None
        self._cache: dict[str, CurrencyRate] = {}
        self._fetched_at: float = 0.0
        self._lock = asyncio.Lock()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _http_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout, transport=self._transport)
        return self._client

    def _cache_fresh(self) -> bool:
        return bool(self._cache) and (time.monotonic() - self._fetched_at) < self.cache_ttl_seconds

    async def _document(self) -> dict[str, CurrencyRate]:
        if self._cache_fresh():
            return self._cache

        async with self._lock:
            # Another caller may have refreshed the cache while we waited.
            if self._cache_fresh():
                return self._cache

            rates = await self._fetch_document()
            if rates:
                self._cache = rates
                self._fetched_at = time.monotonic()
                return self._cache

            # Fetch failed: serve the stale document rather than nothing,
            # but only if we ever managed to download one.
            if self._cache:
                logger.warning("Serving stale CBR document after a failed refresh")
                return self._cache
            return {}

    def _urls(self) -> list[str]:
        """HTTPS first; plain HTTP to the same host as a fallback.

        Some networks reset TLS connections to cbr.ru outright, which makes
        every rate question time out even though the same document is
        reachable over HTTP. The document (and therefore the data) is
        identical either way; only the transport changes, and only when
        HTTPS has already failed, so integrity is kept wherever TLS works.
        """
        urls = [self.api_url]
        if self.api_url.startswith("https://"):
            urls.append("http://" + self.api_url[len("https://") :])
        return urls

    async def _fetch_document(self) -> dict[str, CurrencyRate]:
        for index, url in enumerate(self._urls()):
            if index > 0:
                logger.warning(f"Retrying CBR document over HTTP: {url}")
            rates = await self._fetch_once(url)
            if rates:
                return rates
        return {}

    async def _fetch_once(self, url: str) -> dict[str, CurrencyRate]:
        try:
            logger.debug(f"Fetching CBR document from {url}")
            response = await self._http_client().get(url)

            if response.status_code != 200:
                logger.error(f"Request error to CBR ({url}): {response.status_code}")
                return {}

            rates = parse_document(response.text)
            if not rates:
                logger.error(f"CBR document from {url} contained no usable Valute entries")
            return rates

        # TimeoutException subclasses RequestError, so it must come first,
        # otherwise a timeout is misreported as a generic network error.
        except httpx.TimeoutException as exc:
            logger.error(f"Timeout while requesting CBR API ({url}): {exc}")
            return {}
        except httpx.RequestError as exc:
            logger.error(f"Network request error to CBR API ({url}): {type(exc).__name__}: {exc}")
            return {}
        except Exception:
            logger.exception(f"Unexpected error while retrieving the CBR document from {url}")
            return {}

    async def get_currency_rate(self, currency_code: str) -> Optional[CurrencyRate]:
        """Return the rate for a three-letter code, or None when unavailable."""
        code = currency_code.strip().upper()
        document = await self._document()
        rate = document.get(code)
        if rate is None:
            logger.warning(f"Currency {code} not found in CBR data")
        return rate

    def _parse_currency_data(self, xml_data: str, currency_code: str) -> Optional[CurrencyRate]:
        """Compatibility helper: parse a single rate out of a raw document."""
        return parse_document(xml_data).get(currency_code.strip().upper())
