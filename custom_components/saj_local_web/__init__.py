"""The SAJ Local Web integration."""

import re
from typing import TYPE_CHECKING

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback, split_entity_id
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import slugify

from .api import SajClient, normalize_host
from .const import DEFAULT_TITLE, DOMAIN
from .coordinator import SajConfigEntry, SajCoordinator, get_store
from .exceptions import SajAuthError, SajConnectionError, SajError
from .models import SERIAL_NUMBER

PLATFORMS = [Platform.EVENT, Platform.SENSOR]

# What the first version created disabled, because few inverters have it.
_OPTIONAL_CHANNEL = re.compile(r"pv3_(voltage|current)|pv[123]_strcurr[1-4]")


async def async_setup_entry(hass: HomeAssistant, entry: SajConfigEntry) -> None:
    """Set up the inverter from a config entry."""
    _async_migrate_registries(hass, entry)

    coordinator = SajCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: SajConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SajConfigEntry) -> None:
    """Delete what was saved. Home Assistant deletes the notices of the entry."""
    await get_store(hass, entry.entry_id).async_remove()


async def async_migrate_entry(hass: HomeAssistant, entry: SajConfigEntry) -> None:
    """Migrate an entry of the first version, which was identified by its address.

    Its entities and devices are migrated by the setup that comes next.
    """
    if entry.version != 1:
        return

    host = normalize_host(entry.data[CONF_HOST])
    serial_number = _async_find_serial_number(hass, entry)
    if serial_number is None:
        serial_number = await _async_read_serial_number(hass, entry, host)

    # The first version let the same inverter be added twice, with two addresses.
    if other := hass.config_entries.async_entry_for_domain_unique_id(
        DOMAIN, serial_number
    ):
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="already_configured",
            translation_placeholders={"name": other.title},
        )

    data = {**entry.data, CONF_HOST: host}
    data.pop("path", None)
    # The title was the address, unless the user has changed it.
    renamed = entry.title.lower() != entry.unique_id
    hass.config_entries.async_update_entry(
        entry,
        data=data,
        title=entry.title if renamed else DEFAULT_TITLE,
        unique_id=serial_number,
        version=2,
    )


@callback
def _async_find_serial_number(hass: HomeAssistant, entry: SajConfigEntry) -> str | None:
    """Return the serial number that the first version left in the device registry.

    There may be none, if it was never started by day, or several, if the inverter was
    replaced by another one.
    """
    found = {
        identifier
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry.entry_id
        )
        for domain, identifier in device.identifiers
        if domain == DOMAIN
        and identifier != entry.entry_id
        # The first version did not check what the inverter answered.
        and SERIAL_NUMBER.fullmatch(identifier)
    }
    return found.pop() if len(found) == 1 else None


async def _async_read_serial_number(
    hass: HomeAssistant, entry: SajConfigEntry, host: str
) -> str:
    """Ask the inverter for its serial number, or raise to try again later."""
    client = SajClient(
        async_get_clientsession(hass),
        host,
        entry.data.get(CONF_USERNAME),
        entry.data.get(CONF_PASSWORD),
    )
    try:
        return (await client.get_info()).serial_number
    except SajError as err:
        match err:
            case SajConnectionError():
                reason = "migration_waiting"
            case SajAuthError():
                reason = "auth_failed"
            case _:
                reason = "invalid_response"
        # Not ConfigEntryAuthFailed: it stops the migration for good, and Home Assistant
        # does not ask for the credentials then. The user can reconfigure the entry.
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key=reason,
            translation_placeholders={"host": host},
        ) from err


@callback
def _async_migrate_registries(hass: HomeAssistant, entry: SajConfigEntry) -> None:
    """Identify by the serial number what the first version identified by the entry.

    This is done in every setup, and not only when the entry is migrated, because Home
    Assistant saves the entry after one second but its registries up to three minutes
    later. A power cut in between would leave the old entities, and their history,
    without an owner.
    """
    if TYPE_CHECKING:
        assert entry.unique_id is not None
    entities = er.async_get(hass)
    devices = dr.async_get(hass)

    # There is one inverter and so one device, but the first version used another one
    # each time that it was started at night, or that it read a different serial number.
    identifier = (DOMAIN, entry.unique_id)
    device = devices.async_get_device_by_identifier(identifier, entry.entry_id)
    old_devices = dr.async_entries_for_config_entry(devices, entry.entry_id)
    # The names that the first version gave to the entities start with one of these.
    device_names = {entry.data[CONF_HOST]} | {old.name for old in old_devices}
    if device is None:
        if not old_devices:
            return
        device = old_devices[-1]
        devices.async_update_device(device.id, new_identifiers={identifier})

    prefix = f"{entry.entry_id}_"
    for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
        if not entity.unique_id.startswith(prefix):
            continue
        key = entity.unique_id.removeprefix(prefix)
        entities.async_update_entity(
            entity.entity_id,
            device_id=device.id,
            new_unique_id=f"{entry.unique_id}_{key}",
        )
        if _OPTIONAL_CHANNEL.fullmatch(key) and _is_unused(entity, device_names):
            entities.async_remove(entity.entity_id)

    for old in old_devices:
        if old.id == device.id:
            continue
        device = (
            devices.async_update_device(
                device.id,
                area_id=device.area_id or old.area_id,
                labels=device.labels | old.labels,
                name_by_user=device.name_by_user or old.name_by_user,
            )
            or device
        )
        # What is left there are the helpers of the user.
        for entity in er.async_entries_for_device(
            entities, old.id, include_disabled_entities=True
        ):
            entities.async_update_entity(entity.entity_id, device_id=device.id)
        devices.async_remove_device(old.id)


@callback
def _is_unused(entity: er.RegistryEntry, device_names: set[str | None]) -> bool:
    """Return if an entity is disabled since it was created, and the user left it so."""
    if entity.disabled_by is not er.RegistryEntryDisabler.INTEGRATION or any(
        (
            [alias for alias in entity.aliases if alias is not er.COMPUTED_NAME],
            entity.area_id,
            entity.categories,
            entity.device_class,
            entity.hidden_by,
            entity.icon,
            entity.labels,
            entity.name,
            entity.options,
        )
    ):
        return False

    # Home Assistant named it after its device, with a number if the name was taken.
    object_id = split_entity_id(entity.entity_id)[1]
    return re.sub(r"_\d+$", "", object_id) in {
        slugify(f"{name} {entity.object_id_base}") for name in device_names
    }
