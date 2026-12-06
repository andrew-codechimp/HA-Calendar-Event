"""Tests for calendar polling cancellation and disabled entities."""

import asyncio
from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import pytest
from custom_components.calendar_event.binary_sensor import CalendarEventBinarySensor
from custom_components.calendar_event.const import DOMAIN
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er

from . import setup_integration
from .const import DEFAULT_NAME, ENTITY_ID, SOURCE_ENTITY_ID


@pytest.fixture
def disabled_sensor(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> Generator[CalendarEventBinarySensor]:
    """Construct a sensor with a real disabled entity registry entry."""
    entry = entity_registry.async_get_or_create(
        "binary_sensor",
        DOMAIN,
        "disabled-test",
        suggested_object_id="disabled_test",
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    sensor = CalendarEventBinarySensor(
        hass,
        mock_config_entry,
        DEFAULT_NAME,
        entry.unique_id,
        SOURCE_ENTITY_ID,
        "Meeting",
        "summary",
        "contains",
    )
    with patch.object(sensor, "registry_entry", entry):
        yield sensor


async def test_disabled_update(
    hass: HomeAssistant, disabled_sensor: CalendarEventBinarySensor
) -> None:
    """Test a disabled update cancels its pending timer without fetching events."""
    timer = hass.loop.call_later(60, lambda: None)
    disabled_sensor._call_later_handle = timer
    with patch("homeassistant.core.ServiceRegistry.async_call") as service:
        await disabled_sensor._update_state()
    service.assert_not_awaited()
    assert timer.cancelled()
    assert disabled_sensor._call_later_handle is None


async def test_disabled_state_change(
    hass: HomeAssistant, disabled_sensor: CalendarEventBinarySensor
) -> None:
    """Test a calendar state change cancels pending work for a disabled sensor."""
    timer = hass.loop.call_later(60, lambda: None)
    gate = asyncio.Event()
    task = hass.async_create_task(gate.wait())
    disabled_sensor._call_later_handle = timer
    disabled_sensor._update_task = task
    disabled_sensor._state_changed(
        Event(EVENT_STATE_CHANGED, {"entity_id": SOURCE_ENTITY_ID})
    )
    with pytest.raises(asyncio.CancelledError):
        await task
    assert timer.cancelled()
    assert disabled_sensor._call_later_handle is None
    assert disabled_sensor._update_task is None


@pytest.mark.usefixtures("source_calendar")
async def test_unload_cancels_polling(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_get_events: AsyncMock
) -> None:
    """Test unloading cancels the active polling timer."""
    hass.states.async_set(SOURCE_ENTITY_ID, "on")
    await setup_integration(hass, mock_config_entry)
    sensor = hass.data["binary_sensor"].get_entity(ENTITY_ID)
    timer = sensor._call_later_handle
    assert timer is not None
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert timer.cancelled()
    assert sensor._call_later_handle is None
    assert sensor._update_task is None


@pytest.mark.usefixtures("source_calendar")
async def test_rename_and_disable(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    mock_get_events: AsyncMock,
) -> None:
    """Test repeated in-place renames preserve polling until the sensor is disabled."""
    hass.states.async_set(SOURCE_ENTITY_ID, "on")
    await setup_integration(hass, mock_config_entry)
    sensor = hass.data["binary_sensor"].get_entity(ENTITY_ID)
    timer = sensor._call_later_handle
    assert timer is not None

    first_id = "binary_sensor.renamed_calendar_event"
    final_id = "binary_sensor.final_calendar_event"
    entity_registry.async_update_entity(ENTITY_ID, new_entity_id=first_id)
    await hass.async_block_till_done()
    entity_registry.async_update_entity(first_id, new_entity_id=final_id)
    await hass.async_block_till_done()

    assert hass.states.get(ENTITY_ID) is None
    assert hass.states.get(first_id) is None
    assert hass.states.get(final_id).state == "off"
    assert hass.data["binary_sensor"].get_entity(final_id) is sensor
    assert sensor._call_later_handle is timer
    mock_get_events.assert_awaited_once()

    mock_get_events.return_value = {
        SOURCE_ENTITY_ID: {
            "events": [{"start": "2026-07-01T11:00:00+00:00", "summary": "Meeting"}]
        }
    }
    hass.states.async_set(SOURCE_ENTITY_ID, "on", force_update=True)
    await hass.async_block_till_done()
    assert hass.states.get(final_id).state == "on"
    updated_timer = sensor._call_later_handle
    assert updated_timer is not None

    entity_registry.async_update_entity(
        final_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    await hass.async_block_till_done()
    assert hass.states.get(final_id) is None
    assert updated_timer.cancelled()
    assert sensor._call_later_handle is None
    assert sensor._update_task is None


@pytest.mark.usefixtures("source_calendar")
async def test_failed_addition_cancels_update(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_get_events: AsyncMock
) -> None:
    """Test a startup task is cancelled when adding the sensor fails."""
    startup_tasks: list[asyncio.Task] = []
    add_to_hass = CalendarEventBinarySensor.async_added_to_hass
    release_request = asyncio.Event()

    async def pending_events(call: ServiceCall) -> dict[str, dict[str, list[object]]]:
        await release_request.wait()
        return {SOURCE_ENTITY_ID: {"events": []}}

    async def fail_after_scheduling(sensor: CalendarEventBinarySensor) -> None:
        await add_to_hass(sensor)
        task = sensor._update_task
        assert task is not None
        startup_tasks.append(task)
        hass.loop.call_soon(release_request.set)
        raise RuntimeError("Failed to add calendar sensor")

    mock_get_events.side_effect = pending_events
    hass.states.async_set(SOURCE_ENTITY_ID, "on")
    with patch.object(
        CalendarEventBinarySensor, "async_added_to_hass", fail_after_scheduling
    ):
        await setup_integration(hass, mock_config_entry)

    (task,) = startup_tasks
    assert task.cancelled()
    assert hass.states.get(ENTITY_ID) is None


@pytest.mark.usefixtures("source_calendar")
async def test_calendar_changes_during_request(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_get_events: AsyncMock
) -> None:
    """Test polling is not rescheduled from a calendar state that changed during a request."""

    async def stop_calendar(call: ServiceCall) -> dict[str, dict[str, list[object]]]:
        hass.states.async_set(SOURCE_ENTITY_ID, "off")
        return {SOURCE_ENTITY_ID: {"events": []}}

    mock_get_events.side_effect = stop_calendar
    hass.states.async_set(SOURCE_ENTITY_ID, "on")
    await setup_integration(hass, mock_config_entry)
    sensor = hass.data["binary_sensor"].get_entity(ENTITY_ID)
    assert sensor._call_later_handle is None
    assert hass.states.get(ENTITY_ID).state == "off"
