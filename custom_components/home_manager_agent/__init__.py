"""Home Manager Agent integration."""

from __future__ import annotations

from datetime import date, datetime, time
import logging
from typing import Any
from uuid import uuid4

import voluptuous as vol

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.helpers import config_validation as cv, discovery
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_AMOUNT,
    ATTR_BOUGHT_ON,
    ATTR_CATEGORY,
    ATTR_ITEM_TYPE,
    ATTR_EXPIRES_WITHIN_DAYS,
    ATTR_EXPIRY_DATE,
    ATTR_INCLUDE_EXPIRED,
    ATTR_LOCATION,
    ATTR_LOW_STOCK_ONLY,
    ATTR_LOW_STOCK_THRESHOLD,
    ATTR_NAME,
    ATTR_NOTES,
    ATTR_PERCENTAGE,
    ATTR_PURCHASE_CURRENCY,
    ATTR_PURCHASE_PRICE,
    ATTR_PURCHASE_STORE,
    ATTR_QUANTITY,
    ATTR_TAGS,
    ATTR_TARGET_QUANTITY,
    ATTR_UNIT,
    CONF_DAILY_CHECK_TIME,
    CONF_DATABASE,
    CONF_DB_HOST,
    CONF_DB_NAME,
    CONF_DB_PASSWORD,
    CONF_DB_PORT,
    CONF_DB_USERNAME,
    CONF_EXPIRY_WARNING_DAYS,
    CONF_ENABLE_DAILY_CHECK,
    CONF_NOTIFY_SERVICE,
    DEFAULT_DB_HOST,
    DEFAULT_DB_NAME,
    DEFAULT_DB_PORT,
    DEFAULT_DAILY_CHECK_TIME,
    DEFAULT_ENABLE_DAILY_CHECK,
    DEFAULT_EXPIRY_WARNING_DAYS,
    DOMAIN,
    SERVICE_ADD_ITEM,
    SERVICE_CONSUME_ITEM,
    SERVICE_DAILY_CHECK,
    SERVICE_LIST_ITEMS,
    SERVICE_MOVE_ITEM,
    SERVICE_REMOVE_ITEM,
    SERVICE_REFRESH_DERIVED_FIELDS,
    SERVICE_SHOPPING_SUGGESTIONS,
    SERVICE_UPDATE_ITEM,
)
from .model import InventoryItem, parse_date
from .bulk import register_bulk_views
from .store import InventoryStore

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required(CONF_DATABASE): vol.Schema(
                    {
                        vol.Optional(CONF_DB_HOST, default=DEFAULT_DB_HOST): cv.string,
                        vol.Optional(CONF_DB_PORT, default=DEFAULT_DB_PORT): cv.port,
                        vol.Required(CONF_DB_USERNAME): cv.string,
                        vol.Required(CONF_DB_PASSWORD): cv.string,
                        vol.Optional(CONF_DB_NAME, default=DEFAULT_DB_NAME): cv.string,
                    }
                ),
                vol.Optional(CONF_EXPIRY_WARNING_DAYS, default=DEFAULT_EXPIRY_WARNING_DAYS): vol.All(
                    vol.Coerce(int), vol.Range(min=0)
                ),
                vol.Optional(CONF_NOTIFY_SERVICE): vol.Any(
                    cv.string, vol.All(cv.ensure_list, [cv.string])
                ),
                vol.Optional(CONF_DAILY_CHECK_TIME, default=DEFAULT_DAILY_CHECK_TIME): cv.time,
                vol.Optional(
                    CONF_ENABLE_DAILY_CHECK, default=DEFAULT_ENABLE_DAILY_CHECK
                ): cv.boolean,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)

ITEM_SCHEMA = {
    vol.Required(ATTR_NAME): cv.string,
    vol.Optional(ATTR_ITEM_TYPE): cv.string,
    vol.Optional(ATTR_CATEGORY): cv.string,
    vol.Optional(ATTR_LOCATION): cv.string,
    vol.Optional(ATTR_QUANTITY): vol.Coerce(float),
    vol.Optional(ATTR_UNIT): cv.string,
    vol.Optional(ATTR_BOUGHT_ON): lambda value: _date_service_value(value),
    vol.Optional(ATTR_PURCHASE_PRICE): vol.Coerce(float),
    vol.Optional(ATTR_PURCHASE_STORE): cv.string,
    vol.Optional(ATTR_PURCHASE_CURRENCY): cv.string,
    vol.Optional(ATTR_EXPIRY_DATE): lambda value: _date_service_value(value),
    vol.Optional(ATTR_LOW_STOCK_THRESHOLD): vol.Coerce(float),
    vol.Optional(ATTR_NOTES): cv.string,
    vol.Optional(ATTR_TAGS, default=[]): vol.All(cv.ensure_list, [cv.string]),
}


def _date_service_value(value):
    """Accept HA UI date values and YAML string dates."""
    if value in (None, ""):
        return None
    if isinstance(value, (date, datetime, str)):
        return value
    raise vol.Invalid("Expected a date or YYYY-MM-DD string")


class HomeManagerAgent:
    """Coordinates inventory operations with Home Assistant."""

    def __init__(
        self,
        hass: HomeAssistant,
        store: InventoryStore,
        *,
        expiry_warning_days: int,
        notify_service: str | list[str] | None,
    ) -> None:
        self.hass = hass
        self.store = store
        self.expiry_warning_days = expiry_warning_days
        self.notify_service = notify_service
        self.last_daily_summary: dict[str, Any] | None = None
        self._listeners: list[callback] = []

    @property
    def inventory(self):
        return self.store.inventory

    def async_add_listener(self, listener: callback) -> None:
        self._listeners.append(listener)

    @callback
    def async_notify_listeners(self) -> None:
        for listener in self._listeners:
            listener()

    async def async_save_and_refresh(self) -> None:
        await self.store.async_save()
        self.async_notify_listeners()

    async def async_add_item(self, data: dict[str, Any]) -> dict[str, Any]:
        item = InventoryItem(
            name=data[ATTR_NAME],
            item_type=data.get(ATTR_ITEM_TYPE),
            category=data.get(ATTR_CATEGORY),
            location=data.get(ATTR_LOCATION),
            quantity=(
                None
                if data.get(ATTR_QUANTITY) in (None, "")
                else float(data[ATTR_QUANTITY])
            ),
            unit=data.get(ATTR_UNIT),
            bought_on=parse_date(data.get(ATTR_BOUGHT_ON)),
            purchase_price=data.get(ATTR_PURCHASE_PRICE),
            purchase_store=data.get(ATTR_PURCHASE_STORE),
            purchase_currency=data.get(ATTR_PURCHASE_CURRENCY),
            expiry_date=parse_date(data.get(ATTR_EXPIRY_DATE)),
            low_stock_threshold=data.get(ATTR_LOW_STOCK_THRESHOLD),
            notes=data.get(ATTR_NOTES, ""),
            tags=list(data.get(ATTR_TAGS, [])),
            item_id=data.get("item_id") or uuid4().hex,
        )
        saved = self.inventory.add_or_update(item, merge_quantity=False)
        await self.async_save_and_refresh()
        return {"item": saved.to_dict()}

    async def async_update_item(self, name: str, changes: dict[str, Any]) -> dict[str, Any]:
        updated = self.inventory.update(name, changes)
        await self.async_save_and_refresh()
        return {"item": updated.to_dict()}

    async def async_remove_item(self, name: str) -> dict[str, Any]:
        removed = self.inventory.remove(name)
        await self.async_save_and_refresh()
        return {"removed": removed.to_dict()}

    async def async_consume_item(
        self,
        name: str,
        *,
        amount: float | None = None,
        percentage: float | None = None,
        target_quantity: float | None = None,
        unit: str | None = None,
    ) -> dict[str, Any]:
        if target_quantity is not None:
            item = self.inventory.set_quantity(name, target_quantity, unit)
        elif percentage is not None:
            item = self.inventory.reduce_by_percent(name, percentage)
        elif amount is not None:
            item = self.inventory.consume(name, amount, unit)
        else:
            raise ValueError("Provide amount, percentage, or target_quantity")
        await self.async_save_and_refresh()
        return {"item": item.to_dict() if item else None, "removed": item is None}

    def list_items(self, filters: dict[str, Any]) -> dict[str, Any]:
        items = self.inventory.filter_items(
            name=filters.get(ATTR_NAME),
            category=filters.get(ATTR_CATEGORY),
            location=filters.get(ATTR_LOCATION),
            tag=filters.get("tag"),
            expires_within_days=filters.get(ATTR_EXPIRES_WITHIN_DAYS),
            include_expired=filters.get(ATTR_INCLUDE_EXPIRED, True),
            low_stock_only=filters.get(ATTR_LOW_STOCK_ONLY, False),
        )
        return {"count": len(items), "items": [item.to_dict() for item in items]}

    def shopping_suggestions(self) -> dict[str, Any]:
        suggestions = self.inventory.shopping_suggestions(self.expiry_warning_days)
        return {"count": len(suggestions), "suggestions": suggestions}

    async def async_daily_check(self) -> dict[str, Any]:
        await self.async_refresh_derived_fields()
        summary = self.inventory.summary(self.expiry_warning_days)
        suggestions = self.inventory.shopping_suggestions(self.expiry_warning_days)
        self.last_daily_summary = {**summary, "shopping_suggestions": suggestions}
        self.async_notify_listeners()
        await self._async_send_daily_notification(summary, suggestions)
        return self.last_daily_summary

    async def async_refresh_derived_fields(self) -> dict[str, Any]:
        changed = self.inventory.refresh_derived_fields()
        if changed:
            await self.async_save_and_refresh()
        return {"updated_items": changed}

    async def _async_send_daily_notification(
        self, summary: dict[str, Any], suggestions: list[dict[str, Any]]
    ) -> None:
        title = "Home manager daily check"
        message = self._build_daily_message(summary, suggestions)

        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {"title": title, "message": message, "notification_id": DOMAIN},
            blocking=False,
        )

        notify_services = self._notify_services()
        if not notify_services:
            return

        for notify_service in notify_services:
            domain, service = notify_service.split(".", 1)
            await self.hass.services.async_call(
                domain,
                service,
                {"title": title, "message": message},
                blocking=False,
            )

    def _notify_services(self) -> list[str]:
        if not self.notify_service:
            return []
        if isinstance(self.notify_service, str):
            return [self.notify_service]
        return list(self.notify_service)

    def _build_daily_message(
        self, summary: dict[str, Any], suggestions: list[dict[str, Any]]
    ) -> str:
        parts = [
            f"{summary['total_items']} items tracked.",
            f"{summary['expired_count']} expired.",
            f"{summary['expiring_soon_count']} expiring within {self.expiry_warning_days} days.",
            f"{summary['low_stock_count']} low stock.",
        ]
        if suggestions:
            names = ", ".join(item["name"] for item in suggestions[:8])
            parts.append(f"Suggested shopping: {names}.")
        return " ".join(parts)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Home Manager Agent integration."""

    domain_config = config.get(DOMAIN, {})
    db_config = domain_config[CONF_DATABASE]
    store = InventoryStore(
        hass,
        host=db_config[CONF_DB_HOST],
        port=db_config[CONF_DB_PORT],
        username=db_config[CONF_DB_USERNAME],
        password=db_config[CONF_DB_PASSWORD],
        database=db_config[CONF_DB_NAME],
    )
    await store.async_load()

    manager = HomeManagerAgent(
        hass,
        store,
        expiry_warning_days=domain_config[CONF_EXPIRY_WARNING_DAYS],
        notify_service=domain_config.get(CONF_NOTIFY_SERVICE),
    )
    hass.data[DOMAIN] = manager

    _register_services(hass, manager)
    register_bulk_views(hass)
    if domain_config[CONF_ENABLE_DAILY_CHECK]:
        _schedule_daily_check(hass, manager, domain_config[CONF_DAILY_CHECK_TIME])

    await discovery.async_load_platform(hass, Platform.SENSOR, DOMAIN, {}, config)
    return True


def _register_services(hass: HomeAssistant, manager: HomeManagerAgent) -> None:
    async def add_item(call: ServiceCall) -> dict[str, Any]:
        return await manager.async_add_item(dict(call.data))

    async def update_item(call: ServiceCall) -> dict[str, Any]:
        data = dict(call.data)
        name = data.pop(ATTR_NAME)
        return await manager.async_update_item(name, data)

    async def remove_item(call: ServiceCall) -> dict[str, Any]:
        return await manager.async_remove_item(call.data[ATTR_NAME])

    async def move_item(call: ServiceCall) -> dict[str, Any]:
        return await manager.async_update_item(
            call.data[ATTR_NAME], {ATTR_LOCATION: call.data[ATTR_LOCATION]}
        )

    async def consume_item(call: ServiceCall) -> dict[str, Any]:
        return await manager.async_consume_item(
            call.data[ATTR_NAME],
            amount=call.data.get(ATTR_AMOUNT),
            percentage=call.data.get(ATTR_PERCENTAGE),
            target_quantity=call.data.get(ATTR_TARGET_QUANTITY),
            unit=call.data.get(ATTR_UNIT),
        )

    async def list_items(call: ServiceCall) -> dict[str, Any]:
        return manager.list_items(dict(call.data))

    async def daily_check(call: ServiceCall) -> dict[str, Any]:
        return await manager.async_daily_check()

    async def shopping_suggestions(call: ServiceCall) -> dict[str, Any]:
        return manager.shopping_suggestions()

    async def refresh_derived_fields(call: ServiceCall) -> dict[str, Any]:
        return await manager.async_refresh_derived_fields()

    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_ITEM,
        add_item,
        schema=vol.Schema(ITEM_SCHEMA, extra=vol.ALLOW_EXTRA),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_ITEM,
        update_item,
        schema=vol.Schema(
            {
                vol.Required(ATTR_NAME): cv.string,
                vol.Optional(ATTR_ITEM_TYPE): cv.string,
                vol.Optional(ATTR_CATEGORY): cv.string,
                vol.Optional(ATTR_LOCATION): cv.string,
                vol.Optional(ATTR_QUANTITY): vol.Coerce(float),
                vol.Optional(ATTR_UNIT): cv.string,
                vol.Optional(ATTR_BOUGHT_ON): lambda value: _date_service_value(value),
                vol.Optional(ATTR_PURCHASE_PRICE): vol.Coerce(float),
                vol.Optional(ATTR_PURCHASE_STORE): cv.string,
                vol.Optional(ATTR_PURCHASE_CURRENCY): cv.string,
                vol.Optional(ATTR_EXPIRY_DATE): lambda value: _date_service_value(value),
                vol.Optional(ATTR_LOW_STOCK_THRESHOLD): vol.Coerce(float),
                vol.Optional(ATTR_NOTES): cv.string,
                vol.Optional(ATTR_TAGS): vol.All(cv.ensure_list, [cv.string]),
            },
            extra=vol.ALLOW_EXTRA,
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REMOVE_ITEM,
        remove_item,
        schema=vol.Schema(
            {
                vol.Required(ATTR_NAME): cv.string,
                vol.Optional(ATTR_ITEM_TYPE): cv.string,
                vol.Optional(ATTR_CATEGORY): cv.string,
                vol.Optional(ATTR_LOCATION): cv.string,
                vol.Optional(ATTR_QUANTITY): vol.Coerce(float),
                vol.Optional(ATTR_UNIT): cv.string,
                vol.Optional(ATTR_TAGS): vol.All(cv.ensure_list, [cv.string]),
            },
            extra=vol.ALLOW_EXTRA,
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_MOVE_ITEM,
        move_item,
        schema=vol.Schema(
            {vol.Required(ATTR_NAME): cv.string, vol.Required(ATTR_LOCATION): cv.string},
            extra=vol.ALLOW_EXTRA,
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CONSUME_ITEM,
        consume_item,
        schema=vol.Schema(
            {
                vol.Required(ATTR_NAME): cv.string,
                vol.Optional(ATTR_AMOUNT): vol.Coerce(float),
                vol.Optional(ATTR_PERCENTAGE): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
                vol.Optional(ATTR_TARGET_QUANTITY): vol.Coerce(float),
                vol.Optional(ATTR_UNIT): cv.string,
            },
            extra=vol.ALLOW_EXTRA,
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_LIST_ITEMS,
        list_items,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_NAME): cv.string,
                vol.Optional(ATTR_CATEGORY): cv.string,
                vol.Optional(ATTR_LOCATION): cv.string,
                vol.Optional("tag"): cv.string,
                vol.Optional(ATTR_EXPIRES_WITHIN_DAYS): vol.All(vol.Coerce(int), vol.Range(min=0)),
                vol.Optional(ATTR_INCLUDE_EXPIRED, default=True): cv.boolean,
                vol.Optional(ATTR_LOW_STOCK_ONLY, default=False): cv.boolean,
            },
            extra=vol.ALLOW_EXTRA,
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DAILY_CHECK,
        daily_check,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SHOPPING_SUGGESTIONS,
        shopping_suggestions,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH_DERIVED_FIELDS,
        refresh_derived_fields,
        supports_response=SupportsResponse.OPTIONAL,
    )


def _schedule_daily_check(
    hass: HomeAssistant, manager: HomeManagerAgent, daily_check_time: time
) -> None:
    async def run_daily_check(now) -> None:
        _LOGGER.debug("Running scheduled home manager daily check at %s", now)
        await manager.async_daily_check()

    async_track_time_change(
        hass,
        run_daily_check,
        hour=daily_check_time.hour,
        minute=daily_check_time.minute,
        second=daily_check_time.second,
    )
