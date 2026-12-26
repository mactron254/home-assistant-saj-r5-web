"""Config flow for the SAJ Local Web integration."""

from collections.abc import Mapping
import logging
from typing import Any, override

import probatio

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_USER,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import SajClient, normalize_host
from .const import DEFAULT_TITLE, DOMAIN
from .exceptions import SajAuthError, SajConnectionError, SajError

_LOGGER = logging.getLogger(__name__)

HOST_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})
CREDENTIALS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_USERNAME): str,
        probatio.Required(probatio.Secret(CONF_PASSWORD)): str,
    }
)


class SajConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address of the inverter, and for the credentials if it wants them."""

    VERSION = 2

    def __init__(self) -> None:
        """Initialize the flow."""
        # What the config entry will have.
        self._data: dict[str, Any] = {}

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add an inverter."""
        return await self._async_step_host("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address of the inverter."""
        if user_input is None:
            self._data = dict(self._get_reconfigure_entry().data)
        return await self._async_step_host("reconfigure", user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Change the credentials, because the inverter rejects the saved ones."""
        self._data = dict(entry_data)
        return await self.async_step_credentials()

    @override
    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Save the new address of an inverter that is already configured."""
        connection = (dr.CONNECTION_NETWORK_MAC, discovery_info.macaddress)
        devices = dr.async_get(self.hass)
        for entry in self._async_current_entries():
            if devices.async_get_device_by_connection(connection, entry.entry_id):
                await self.async_set_unique_id(entry.unique_id, raise_on_progress=False)
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: discovery_info.ip}
                )
        # Home Assistant only announces registered devices, so this is not expected.
        return self.async_abort(
            reason="no_devices_found", translation_domain=HOMEASSISTANT_DOMAIN
        )

    async def _async_step_host(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Ask for the address of the inverter."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._data[CONF_HOST] = normalize_host(user_input[CONF_HOST])
            except ValueError:
                errors = {CONF_HOST: "invalid_host"}
            else:
                errors = await self._async_read_inverter()
                if not errors:
                    return self._async_finish()
                if errors == {"base": "invalid_auth"}:
                    return await self.async_step_credentials()

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                HOST_SCHEMA, user_input or self._data
            ),
            errors=errors,
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the username and the password of the inverter."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data |= user_input
            errors = await self._async_read_inverter()
            if not errors:
                return self._async_finish()

        return self.async_show_form(
            step_id="credentials",
            data_schema=self.add_suggested_values_to_schema(
                CREDENTIALS_SCHEMA, {CONF_USERNAME: self._data.get(CONF_USERNAME)}
            ),
            errors=errors,
            description_placeholders={"host": self._data[CONF_HOST]},
        )

    async def _async_read_inverter(self) -> dict[str, str]:
        """Check that the inverter can be read, and identify it.

        Return the errors to show, or nothing if all is well.
        """
        try:
            client = SajClient(
                async_get_clientsession(self.hass),
                self._data[CONF_HOST],
                self._data.get(CONF_USERNAME),
                self._data.get(CONF_PASSWORD),
            )
        except ValueError:
            # The address is already known to be good.
            return {CONF_USERNAME: "invalid_username"}

        try:
            info = await client.get_info()
            await client.get_status()
        except SajAuthError:
            return {"base": "invalid_auth"}
        except SajConnectionError:
            return {"base": "cannot_connect"}
        except SajError:
            return {"base": "invalid_response"}
        except Exception:
            _LOGGER.exception("Unexpected error while reading the inverter")
            return {"base": "unknown"}

        await self.async_set_unique_id(info.serial_number, raise_on_progress=False)
        return {}

    @callback
    def _async_finish(self) -> ConfigFlowResult:
        """Save the data, which has just been used to read the inverter."""
        if self.source == SOURCE_USER:
            self._abort_if_unique_id_configured(updates=self._data)
            return self.async_create_entry(title=DEFAULT_TITLE, data=self._data)

        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
        else:
            entry = self._get_reconfigure_entry()
        # An entry still to be migrated has no serial number to compare with. Changing
        # its address lets the migration go on.
        if entry.version == self.VERSION:
            self._abort_if_unique_id_mismatch()
        return self.async_update_reload_and_abort(entry, data=self._data)
