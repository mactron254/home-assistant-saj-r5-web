"""Tests for the client, against a real web server on this computer."""

import asyncio
from collections.abc import AsyncIterator

from aiohttp import ClientSession, ClientTimeout, web
from aiohttp.test_utils import TestServer
import pytest

from custom_components.saj_local_web import api
from custom_components.saj_local_web.api import SajClient, normalize_host
from custom_components.saj_local_web.exceptions import (
    SajAuthError,
    SajConnectionError,
    SajNotFoundError,
    SajResponseError,
)
from custom_components.saj_local_web.models import RunningState


class FakeInverter:
    """Web server that answers like the inverter."""

    def __init__(self) -> None:
        """Initialize the server without pages."""
        self.pages: dict[str, web.Response] = {}
        self.requests: list[web.Request] = []
        self.delay = 0.0
        self.cut = False
        self.active = 0
        self.max_active = 0
        app = web.Application()
        app.router.add_get("/{path:.*}", self._handle)
        self.server = TestServer(app)

    @property
    def host(self) -> str:
        """Return the address of the server."""
        return f"{self.server.host}:{self.server.port}"

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        """Answer a request."""
        self.requests.append(request)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delay)
        finally:
            self.active -= 1
        if self.cut:
            response = web.StreamResponse(headers={"Content-Length": "100"})
            await response.prepare(request)
            await response.write(b"3,1987709")
            assert request.transport
            request.transport.close()
            return response
        return self.pages.get(request.path_qs) or web.Response(status=404)


@pytest.fixture
async def inverter(
    socket_enabled: None,
    status_csv: str,
    info_csv: str,
    wifi_csv: str,
    log_csv: str,
) -> AsyncIterator[FakeInverter]:
    """Return an inverter that is awake."""
    fake = FakeInverter()
    fake.pages = {
        "/status/status.php": web.Response(text=status_csv),
        "/info.php": web.Response(text=info_csv),
        "/wifi.php": web.Response(text=wifi_csv),
        "/log.php?p=1": web.Response(text=log_csv),
    }
    async with fake.server:
        yield fake


@pytest.fixture
async def session() -> AsyncIterator[ClientSession]:
    """Return an HTTP session."""
    async with ClientSession() as client_session:
        yield client_session


async def test_reads_every_page(inverter: FakeInverter, session: ClientSession) -> None:
    """Each method asks for its page and returns it parsed."""
    client = SajClient(session, inverter.host)

    assert (await client.get_status()).running_state is RunningState.NORMAL
    assert (await client.get_info()).serial_number == "R5X0000J0000X00001"
    assert (await client.get_wifi()).signal == -62
    assert len(await client.get_faults()) == 7
    assert [(request.method, request.path_qs) for request in inverter.requests] == [
        ("GET", "/status/status.php"),
        ("GET", "/info.php"),
        ("GET", "/wifi.php"),
        ("GET", "/log.php?p=1"),
    ]


async def test_never_asks_two_things_at_once(
    inverter: FakeInverter, session: ClientSession
) -> None:
    """Requests launched together wait for each other."""
    inverter.delay = 0.02
    client = SajClient(session, inverter.host)

    await asyncio.gather(client.get_status(), client.get_info(), client.get_wifi())

    assert len(inverter.requests) == 3
    assert inverter.max_active == 1


@pytest.mark.parametrize(
    ("username", "password", "header"),
    [
        (None, None, None),
        ("", "secret", None),
        ("user", None, "Basic dXNlcjo="),
        ("user", "secret", "Basic dXNlcjpzZWNyZXQ="),
    ],
)
async def test_credentials(
    inverter: FakeInverter,
    session: ClientSession,
    username: str | None,
    password: str | None,
    header: str | None,
) -> None:
    """Credentials are sent only if there is a username."""
    await SajClient(session, inverter.host, username, password).get_status()

    assert inverter.requests[0].headers.get("Authorization") == header


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, SajAuthError),
        (403, SajAuthError),
        (404, SajNotFoundError),
        (500, SajResponseError),
        (204, SajResponseError),
    ],
)
async def test_http_errors(
    inverter: FakeInverter,
    session: ClientSession,
    status: int,
    error: type[Exception],
) -> None:
    """Each HTTP error is told apart."""
    inverter.pages["/status/status.php"] = web.Response(status=status)

    with pytest.raises(error) as raised:
        await SajClient(session, inverter.host).get_status()

    assert raised.type is error


@pytest.mark.parametrize(
    "body", [b"<html><body>Login</body></html>", b"3,1987709,172668", b"\xff\xfe", b""]
)
async def test_answers_that_are_not_data(
    inverter: FakeInverter, session: ClientSession, body: bytes
) -> None:
    """A page, half an answer or noise are not data."""
    inverter.pages["/status/status.php"] = web.Response(body=body)

    with pytest.raises(SajResponseError):
        await SajClient(session, inverter.host).get_status()


async def test_connection_cut_in_the_middle(
    inverter: FakeInverter, session: ClientSession
) -> None:
    """An answer shorter than announced is not valid."""
    inverter.cut = True

    with pytest.raises(SajResponseError):
        await SajClient(session, inverter.host).get_status()


async def test_no_answer_in_time(
    inverter: FakeInverter, session: ClientSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow inverter is a connection error, and the next request still works."""
    assert api.REQUEST_TIMEOUT.total == 10
    monkeypatch.setattr(api, "REQUEST_TIMEOUT", ClientTimeout(total=0.05))
    client = SajClient(session, inverter.host)

    inverter.delay = 1
    with pytest.raises(SajConnectionError):
        await client.get_status()

    inverter.delay = 0
    assert (await client.get_status()).running_state is RunningState.NORMAL


async def test_inverter_off(inverter: FakeInverter, session: ClientSession) -> None:
    """An inverter that is off is a connection error."""
    host = inverter.host
    await inverter.server.close()

    with pytest.raises(SajConnectionError):
        await SajClient(session, host).get_status()


@pytest.mark.parametrize(
    ("typed", "host"),
    [
        ("192.0.2.10", "192.0.2.10"),
        (" 192.0.2.10 ", "192.0.2.10"),
        ("http://192.0.2.10/", "192.0.2.10"),
        ("https://192.0.2.10/index.html?x=1", "192.0.2.10"),
        ("192.0.2.10:80", "192.0.2.10"),
        ("192.0.2.10:8080", "192.0.2.10:8080"),
        ("http://192.0.2.10:8080/", "192.0.2.10:8080"),
        ("user:password@192.0.2.10", "192.0.2.10"),
        ("SAJ.local", "saj.local"),
        ("[2001:db8::1]:8080", "[2001:db8::1]:8080"),
    ],
)
def test_normalize_host(typed: str, host: str) -> None:
    """Whatever the user pastes ends as host or host:port."""
    assert normalize_host(typed) == host
    assert normalize_host(host) == host


@pytest.mark.parametrize(
    "typed", ["", " ", "http://", "/", "my inverter", "<b>", "host:port", "host:99999"]
)
def test_normalize_host_not_valid(typed: str) -> None:
    """What is not a host is rejected."""
    with pytest.raises(ValueError, match=r"."):
        normalize_host(typed)


def test_username_with_colon(session: ClientSession) -> None:
    """HTTP does not allow a colon in the username."""
    with pytest.raises(ValueError, match=":"):
        SajClient(session, "192.0.2.10", "us:er", "secret")
