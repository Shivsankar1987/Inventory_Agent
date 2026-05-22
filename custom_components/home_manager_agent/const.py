"""Constants for the Home Manager Agent integration."""

from __future__ import annotations

DOMAIN = "home_manager_agent"

CONF_DATABASE = "database"
CONF_DB_HOST = "host"
CONF_DB_PORT = "port"
CONF_DB_USERNAME = "username"
CONF_DB_PASSWORD = "password"
CONF_DB_NAME = "name"
CONF_EXPIRY_WARNING_DAYS = "expiry_warning_days"
CONF_NOTIFY_SERVICE = "notify_service"
CONF_DAILY_CHECK_TIME = "daily_check_time"
CONF_ENABLE_DAILY_CHECK = "enable_daily_check"

DEFAULT_DB_HOST = "core-mariadb"
DEFAULT_DB_PORT = 3306
DEFAULT_DB_NAME = "inventory_db"
DEFAULT_EXPIRY_WARNING_DAYS = 7
DEFAULT_DAILY_CHECK_TIME = "08:00:00"
DEFAULT_ENABLE_DAILY_CHECK = False

SERVICE_ADD_ITEM = "add_item"
SERVICE_UPDATE_ITEM = "update_item"
SERVICE_MOVE_ITEM = "move_item"
SERVICE_REMOVE_ITEM = "remove_item"
SERVICE_CONSUME_ITEM = "consume_item"
SERVICE_LIST_ITEMS = "list_items"
SERVICE_DAILY_CHECK = "daily_check"
SERVICE_SHOPPING_SUGGESTIONS = "shopping_suggestions"

ATTR_NAME = "name"
ATTR_CATEGORY = "category"
ATTR_LOCATION = "location"
ATTR_QUANTITY = "quantity"
ATTR_UNIT = "unit"
ATTR_BOUGHT_ON = "bought_on"
ATTR_EXPIRY_DATE = "expiry_date"
ATTR_LOW_STOCK_THRESHOLD = "low_stock_threshold"
ATTR_NOTES = "notes"
ATTR_TAGS = "tags"
ATTR_AMOUNT = "amount"
ATTR_EXPIRES_WITHIN_DAYS = "expires_within_days"
ATTR_INCLUDE_EXPIRED = "include_expired"
ATTR_LOW_STOCK_ONLY = "low_stock_only"
