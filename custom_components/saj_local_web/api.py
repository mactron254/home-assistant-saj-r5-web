"""Client for the local web of the inverter. It only reads."""

import asyncio
import re

from aiohttp import (
    ClientConnectionError,
    ClientError,
    ClientSession,
    ClientTimeout,
    encode_basic_auth,
)
from yarl import URL

from .exceptions import (
    SajAuthError,
    SajConnectionError,
    SajNotFoundError,
    SajResponseError,
)
from .models import (
    SajFault,
    SajInfo,
    SajStatus,
    SajWifi,
    parse_faults,
    parse_info,
    parse_status,
    parse_wifi,
)

REQUEST_TIMEOUT = ClientTimeout(total=10)

_HOST = re.compile(r"[\w.:-]+")


def normalize_host(host: str) -> str:
    """Return "host" or "host:port" from what the user typed.

    Raises ValueError if there is no valid host in it.
    """
    host = host.strip()
    url = URL(host if "://" in host else f"http://{host}")
    if not url.host or not _HOST.fullmatch(url.host):
        raise ValueError("Invalid host")
    return str(url.host_port_subcomponent)


class SajClient:
    """Read the inverter, one request at a time."""

    def __init__(
        self,
        session: ClientSession,
        host: str,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        """Initialize the client.

        Raises ValueError if the host is not valid or the username has a colon.
        """
        self._session = session
        self._url = URL(f"http://{normalize_host(host)}")
        self._headers: dict[str, str] = {}
        if username:
            self._headers["Authorization"] = encode_basic_auth(username, password or "")
        # The web server of the inverter is tiny: never send it two requests at once.
        self._lock = asyncio.Lock()

    async def get_status(self) -> SajStatus:
        """Read the live values."""
        return parse_status(await self._get("/status/status.php"))

    async def get_info(self) -> SajInfo:
        """Read the identity of the inverter."""
        return parse_info(await self._get("/info.php"))

    async def get_wifi(self) -> SajWifi:
        """Read the WiFi link."""
        return parse_wifi(await self._get("/wifi.php"))

    async def get_faults(self) -> list[SajFault]:
        """Read the last faults, the newest first."""
        return parse_faults(await self._get("/log.php?p=1"))

    async def _get(self, path: str) -> str:
        """Return the text of a page."""
        async with self._lock:
            try:
                async with self._session.get(
                    self._url.join(URL(path)),
                    headers=self._headers,
                    timeout=REQUEST_TIMEOUT,
                ) as response:
                    status = response.status
                    text = ""
                    if status == 200:
                        text = await response.text(errors="replace")
            except (TimeoutError, ClientConnectionError) as err:
                raise SajConnectionError("The inverter does not answer") from err
            except ClientError as err:
                raise SajResponseError("The answer is not valid") from err

        if status in (401, 403):
            raise SajAuthError("The inverter rejects the credentials")
        if status == 404:
            raise SajNotFoundError(f"{path} does not exist")
        if status != 200:
            raise SajResponseError(f"{path} answers HTTP {status}")
        return text
