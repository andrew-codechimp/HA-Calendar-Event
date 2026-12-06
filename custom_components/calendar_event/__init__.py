"""Custom integration to provide calendar_event helpers for Home Assistant.

For more details about this integration, please refer to
https://github.com/andrew-codechimp/HA-Calendar-Event
"""

import probatio
from awesomeversion.awesomeversion import AwesomeVersion

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION  # noqa: N812
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.helper_integration import async_handle_source_entity_changes
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_CALENDAR_ENTITY_ID,
    CONF_MATCH,
    CONF_MATCH_ATTRIBUTE,
    DOMAIN,
    LOGGER,
    MIN_HA_VERSION,
    PLATFORMS,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
LEGACY_CONF_SUMMARY = "summary"

type CalendarEventConfigEntry = ConfigEntry[str]


async def async_setup(
    hass: HomeAssistant,
    config: ConfigType,
) -> bool:
    """Integration setup."""

    if AwesomeVersion(HA_VERSION) < AwesomeVersion(MIN_HA_VERSION):  # pragma: no cover
        msg = (
            "This integration requires at least Home Assistant version "
            f"{MIN_HA_VERSION}, you are running version {HA_VERSION}. "
            "Please upgrade Home Assistant to continue using this integration."
        )
        LOGGER.critical(msg)
        return False

    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: CalendarEventConfigEntry
) -> None:
    """Set up calendar_event from a config entry."""

    source_reference = entry.options[CONF_CALENDAR_ENTITY_ID]
    entity_registry = er.async_get(hass)

    try:
        source_entity_id = er.async_validate_entity_id(
            entity_registry, source_reference
        )
    except probatio.Invalid as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="source_entity_not_found",
            translation_placeholders={"entity_id": source_reference},
        ) from err

    entry.runtime_data = source_entity_id

    @callback
    def set_source_entity_id_or_uuid(new_entity_id: str) -> None:
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, CONF_CALENDAR_ENTITY_ID: new_entity_id},
        )
        hass.config_entries.async_schedule_reload(entry.entry_id)

    async def source_entity_removed() -> None:
        await hass.config_entries.async_remove(entry.entry_id)

    entry.async_on_unload(
        async_handle_source_entity_changes(
            hass,
            helper_config_entry_id=entry.entry_id,
            set_source_entity_id_or_uuid=set_source_entity_id_or_uuid,
            source_device_id=None,
            source_entity_id_or_uuid=source_reference,
            source_entity_removed=source_entity_removed,
        )
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_migrate_entry(
    hass: HomeAssistant, config_entry: CalendarEventConfigEntry
) -> None:
    """Migrate old config entries to newer versions."""
    if config_entry.version < 2:
        options = dict(config_entry.options)

        if LEGACY_CONF_SUMMARY in options and CONF_MATCH not in options:
            options[CONF_MATCH] = options.pop(LEGACY_CONF_SUMMARY)

        options[CONF_MATCH_ATTRIBUTE] = "summary"

        hass.config_entries.async_update_entry(
            config_entry,
            options=options,
            version=2,
        )


async def async_unload_entry(
    hass: HomeAssistant, entry: CalendarEventConfigEntry
) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
