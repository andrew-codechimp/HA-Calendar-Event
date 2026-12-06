"""Tests for calendar_event lifecycle and source registry changes."""

from unittest.mock import AsyncMock

import pytest
from custom_components.calendar_event.const import (
    CONF_CALENDAR_ENTITY_ID,
    CONF_MATCH,
    CONF_MATCH_ATTRIBUTE,
)
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import setup_integration
from .const import ENTITY_ID, SOURCE_ENTITY_ID


@pytest.mark.usefixtures("source_calendar")
async def test_setup_and_remove(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test one entity is created, reload preserves its identity, and removal cleans it up."""
    await setup_integration(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    entities = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    assert len(entities) == 1
    assert entities[0].entity_id == ENTITY_ID
    assert entities[0].unique_id == mock_config_entry.entry_id
    assert await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert entity_registry.async_get(ENTITY_ID).id == entities[0].id
    assert await hass.config_entries.async_remove(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID) is None
    assert entity_registry.async_get(ENTITY_ID) is None
    assert entity_registry.async_get(SOURCE_ENTITY_ID) is not None


@pytest.mark.usefixtures("source_calendar")
async def test_unload(hass: HomeAssistant, mock_config_entry: MockConfigEntry) -> None:
    """Test unloading unsubscribes source state listeners."""
    await setup_integration(hass, mock_config_entry)
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    previous = hass.states.get(ENTITY_ID)
    assert previous.state == "unavailable"
    hass.states.async_set(SOURCE_ENTITY_ID, "off")
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID) == previous


@pytest.mark.usefixtures("source_calendar")
async def test_source_removed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test removing a required source removes the helper entry and entity."""
    await setup_integration(hass, mock_config_entry)
    entity_registry.async_remove(SOURCE_ENTITY_ID)
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(mock_config_entry.entry_id) is None
    assert entity_registry.async_get(ENTITY_ID) is None
    assert hass.states.get(ENTITY_ID) is None


@pytest.mark.parametrize(
    "source_reference", ["entity_id", "id"], ids=["entity-id", "uuid"]
)
async def test_source_renamed(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    source_calendar: er.RegistryEntry,
    entity_registry: er.EntityRegistry,
    mock_get_events: AsyncMock,
    source_reference: str,
) -> None:
    """Test renaming a source updates the stored reference and reloads the helper."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            **mock_config_entry.options,
            CONF_CALENDAR_ENTITY_ID: getattr(source_calendar, source_reference),
        },
    )
    hass.states.async_set(SOURCE_ENTITY_ID, "on")
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    mock_get_events.assert_awaited_once()
    assert mock_get_events.call_args.args[0].data["entity_id"] == SOURCE_ENTITY_ID

    renamed = f"{SOURCE_ENTITY_ID}_renamed"
    updated_source = entity_registry.async_update_entity(
        SOURCE_ENTITY_ID, new_entity_id=renamed
    )
    await hass.async_block_till_done()
    assert mock_config_entry.options[CONF_CALENDAR_ENTITY_ID] == getattr(
        updated_source, source_reference
    )
    assert mock_config_entry.state is ConfigEntryState.LOADED
    mock_get_events.reset_mock()
    hass.states.async_set(renamed, "on", force_update=True)
    await hass.async_block_till_done()
    mock_get_events.assert_awaited_once()
    assert mock_get_events.call_args.args[0].data["entity_id"] == renamed


async def test_unknown_source_registry_id(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test an unresolved registry ID produces a setup error."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            **mock_config_entry.options,
            CONF_CALENDAR_ENTITY_ID: "missing-registry-id",
        },
    )
    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR


@pytest.mark.usefixtures("source_calendar")
async def test_options_reload(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_get_events: AsyncMock
) -> None:
    """Test saving options reloads the helper with the new settings."""
    mock_get_events.return_value = {
        SOURCE_ENTITY_ID: {
            "events": [{"start": "2026-07-01T11:00:00+00:00", "summary": "Meeting"}]
        }
    }
    hass.states.async_set(SOURCE_ENTITY_ID, "on")
    await setup_integration(hass, mock_config_entry)
    assert hass.states.get(ENTITY_ID).state == "on"
    mock_get_events.reset_mock()
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    options = {
        key: value
        for key, value in mock_config_entry.options.items()
        if key != CONF_NAME
    }
    options.update({CONF_MATCH: "Changed match"})
    await hass.config_entries.options.async_configure(result["flow_id"], options)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert dict(mock_config_entry.options) == {
        CONF_NAME: mock_config_entry.title,
        **options,
    }
    assert hass.states.get(ENTITY_ID).state == "off"
    mock_get_events.assert_awaited_once()


@pytest.mark.parametrize(
    ("version", "legacy", "match", "expected"),
    [
        pytest.param(1, "Legacy Meeting", None, "Legacy Meeting", id="legacy-summary"),
        pytest.param(
            1, "Old match", "Current match", "Current match", id="existing-match"
        ),
        pytest.param(2, None, "Current match", "Current match", id="current"),
    ],
)
async def test_migrate(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    version: int,
    legacy: str | None,
    match: str | None,
    expected: str,
) -> None:
    """Test migration converts legacy summary and preserves an existing match."""
    mock_config_entry.add_to_hass(hass)
    options = dict(mock_config_entry.options)
    options.pop(CONF_MATCH)
    options.update(
        {
            key: value
            for key, value in {"summary": legacy, CONF_MATCH: match}.items()
            if value is not None
        }
    )
    hass.config_entries.async_update_entry(
        mock_config_entry, version=version, options=options
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.version == 2
    assert mock_config_entry.options[CONF_MATCH] == expected
    assert mock_config_entry.options[CONF_MATCH_ATTRIBUTE] == "summary"
    assert mock_config_entry.data == {}
