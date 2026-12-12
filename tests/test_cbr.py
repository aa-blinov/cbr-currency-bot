import httpx
import pytest

from app.api.cbr import CBRClient, parse_document

XML_OK = """<ValCurs Date="20.04.2025">
<Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Name>Доллар США</Name><Value>92,5678</Value></Valute>
<Valute><CharCode>JPY</CharCode><Nominal>100</Nominal><Name>Японских иен</Name><Value>61,1234</Value></Valute>
</ValCurs>"""

XML_WITH_BROKEN_ENTRY = """<ValCurs Date="20.04.2025">
<Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Name>Доллар США</Name><Value>92,5678</Value></Valute>
<Valute><CharCode>BAD</CharCode><Nominal>не число</Nominal><Name>Сломанная запись</Name><Value>1,0</Value></Valute>
<Valute><Nominal>1</Nominal><Name>Без кода</Name><Value>1,0</Value></Valute>
<Valute><CharCode>EUR</CharCode><Nominal>1</Nominal><Name>Евро</Name><Value>99,8765</Value></Valute>
</ValCurs>"""


def test_parse_document_reads_all_currencies():
    rates = parse_document(XML_OK)
    assert rates["USD"].value == 92.5678
    assert rates["JPY"].nominal == 100


def test_parse_document_skips_malformed_valute_instead_of_losing_all():
    rates = parse_document(XML_WITH_BROKEN_ENTRY)
    assert set(rates) == {"USD", "EUR"}


def test_parse_document_returns_empty_on_bad_xml():
    assert parse_document("not xml at all") == {}


def make_client(handler, **kwargs):
    return CBRClient(
        "https://example.test/XML_daily.asp",
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_document_is_downloaded_once_and_cached():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, text=XML_OK)

    client = make_client(handler, cache_ttl_seconds=3600)
    try:
        assert (await client.get_currency_rate("usd")).value == 92.5678
        assert (await client.get_currency_rate("JPY")).nominal == 100
        assert calls == 1
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_zero_ttl_refetches_every_time():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, text=XML_OK)

    client = make_client(handler, cache_ttl_seconds=0)
    try:
        await client.get_currency_rate("USD")
        await client.get_currency_rate("USD")
        assert calls == 2
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_timeout_returns_none():
    def handler(request):
        raise httpx.ReadTimeout("too slow", request=request)

    client = make_client(handler)
    try:
        assert await client.get_currency_rate("USD") is None
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_http_error_returns_none_and_is_not_cached():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        # Fail the whole first round (HTTPS attempt plus HTTP fallback).
        if calls <= 2:
            return httpx.Response(500, text="oops")
        return httpx.Response(200, text=XML_OK)

    client = make_client(handler)
    try:
        assert await client.get_currency_rate("USD") is None
        # A failed fetch must not poison the cache: the next call retries.
        assert (await client.get_currency_rate("USD")).value == 92.5678
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_https_failure_falls_back_to_http_same_document():
    """Some networks reset TLS to cbr.ru; the same document over HTTP must be used."""
    schemes = []

    def handler(request):
        schemes.append(request.url.scheme)
        if request.url.scheme == "https":
            raise httpx.ConnectError("connection reset", request=request)
        return httpx.Response(200, text=XML_OK)

    client = make_client(handler)
    try:
        assert (await client.get_currency_rate("USD")).value == 92.5678
        assert schemes == ["https", "http"]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_unknown_currency_returns_none():
    def handler(request):
        return httpx.Response(200, text=XML_OK)

    client = make_client(handler)
    try:
        assert await client.get_currency_rate("XXX") is None
    finally:
        await client.close()
