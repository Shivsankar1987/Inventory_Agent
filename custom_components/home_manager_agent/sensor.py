"""Sensors for Home Manager Agent."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN


async def async_setup_platform(
    hass: HomeAssistant,
    config: dict[str, Any],
    async_add_entities: AddEntitiesCallback,
    discovery_info: dict[str, Any] | None = None,
) -> None:
    """Set up Home Manager Agent sensors."""

    manager = hass.data[DOMAIN]
    async_add_entities(
        [
            HomeManagerCountSensor(manager, "Total Items", "total_items"),
            HomeManagerCountSensor(manager, "Expired Items", "expired_count"),
            HomeManagerCountSensor(manager, "Expiring Soon Items", "expiring_soon_count"),
            HomeManagerCountSensor(manager, "Low Stock Items", "low_stock_count"),
            HomeManagerDailySummarySensor(manager),
        ],
        True,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors from a config entry if one is added later."""

    await async_setup_platform(hass, {}, async_add_entities)


class HomeManagerBaseSensor(SensorEntity):
    """Base sensor wired to manager updates."""

    _attr_has_entity_name = True

    def __init__(self, manager, name: str) -> None:
        self.manager = manager
        self._attr_name = name
        self._attr_unique_id = f"{DOMAIN}_{name.lower().replace(' ', '_')}"

    async def async_added_to_hass(self) -> None:
        self.manager.async_add_listener(self._handle_manager_update)

    @callback
    def _handle_manager_update(self) -> None:
        self.async_write_ha_state()


class HomeManagerCountSensor(HomeManagerBaseSensor):
    """Count sensor backed by inventory summary."""

    def __init__(self, manager, name: str, summary_key: str) -> None:
        super().__init__(manager, name)
        self.summary_key = summary_key
        self._attr_icon = "mdi:counter"

    @property
    def native_value(self) -> int:
        return self.manager.inventory.summary(self.manager.expiry_warning_days)[self.summary_key]


class HomeManagerDailySummarySensor(HomeManagerBaseSensor):
    """Text summary of the last daily check."""

    _attr_icon = "mdi:clipboard-list-outline"

    def __init__(self, manager) -> None:
        super().__init__(manager, "Last Daily Check")

    @property
    def native_value(self) -> str:
        summary = self.manager.last_daily_summary
        if not summary:
            return "Not run yet"
        return (
            f"{summary['expired_count']} expired, "
            f"{summary['expiring_soon_count']} expiring soon, "
            f"{summary['low_stock_count']} low stock"
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.manager.last_daily_summary or {}
