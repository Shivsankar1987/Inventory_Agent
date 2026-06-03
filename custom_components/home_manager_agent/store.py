"""MariaDB persistence for Home Manager Agent."""

from __future__ import annotations

import json
from typing import Any

from homeassistant.core import HomeAssistant
import pymysql
from pymysql.cursors import DictCursor

from .model import Inventory, InventoryItem


class InventoryStore:
    """Store inventory data in MariaDB."""

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        database: str,
    ) -> None:
        self.hass = hass
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.database = database
        self.inventory = Inventory()

    async def async_load(self) -> Inventory:
        await self.hass.async_add_executor_job(self._ensure_schema)
        rows = await self.hass.async_add_executor_job(self._load_rows)
        self.inventory = Inventory([self._row_to_item(row) for row in rows])
        return self.inventory

    async def async_save(self) -> None:
        items = self.inventory.items
        await self.hass.async_add_executor_job(self._save_items, items)

    def _connect(self):
        return pymysql.connect(
            host=self.host,
            port=self.port,
            user=self.username,
            password=self.password,
            database=self.database,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
        )

    def _ensure_schema(self) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS inventory_items (
                        item_id VARCHAR(64) PRIMARY KEY,
                        item_key VARCHAR(255) NOT NULL,
                        name VARCHAR(255) NOT NULL,
                        item_type VARCHAR(64) NULL,
                        category VARCHAR(255) NULL,
                        location VARCHAR(255) NULL,
                        quantity DOUBLE NULL,
                        unit VARCHAR(64) NULL,
                        bought_on DATE NULL,
                        days_since_bought INT NULL,
                        purchase_price DOUBLE NULL,
                        purchase_store VARCHAR(255) NULL,
                        purchase_currency VARCHAR(16) NULL,
                        expiry_date DATE NULL,
                        low_stock_threshold DOUBLE NULL,
                        notes TEXT NOT NULL,
                        tags TEXT NULL,
                        updated_at DATETIME(6) NOT NULL,
                        INDEX idx_category (category),
                        INDEX idx_location (location),
                        INDEX idx_expiry_date (expiry_date),
                        INDEX idx_item_key (item_key),
                        INDEX idx_item_type (item_type)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                self._migrate_schema(cursor)
            connection.commit()

    def _migrate_schema(self, cursor) -> None:
        columns = self._table_columns(cursor)
        if "name" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN name VARCHAR(255) NOT NULL DEFAULT 'Item'")
        if "item_id" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN item_id VARCHAR(64) NULL")
            cursor.execute(
                "UPDATE inventory_items SET item_id = REPLACE(UUID(), '-', '') "
                "WHERE item_id IS NULL OR item_id = ''"
            )
            cursor.execute("ALTER TABLE inventory_items MODIFY item_id VARCHAR(64) NOT NULL")
        if "item_key" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN item_key VARCHAR(255) NULL")
            cursor.execute(
                "UPDATE inventory_items SET item_key = LOWER(TRIM(name)) "
                "WHERE item_key IS NULL OR item_key = ''"
            )
            cursor.execute("ALTER TABLE inventory_items MODIFY item_key VARCHAR(255) NOT NULL")
        self._drop_unique_item_key_indexes(cursor)
        if "item_type" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN item_type VARCHAR(64) NULL")
        if "category" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN category VARCHAR(255) NULL")
        else:
            cursor.execute("ALTER TABLE inventory_items MODIFY category VARCHAR(255) NULL")
        if "location" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN location VARCHAR(255) NULL")
        else:
            cursor.execute("ALTER TABLE inventory_items MODIFY location VARCHAR(255) NULL")
        if "quantity" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN quantity DOUBLE NULL")
        else:
            cursor.execute("ALTER TABLE inventory_items MODIFY quantity DOUBLE NULL")
        if "unit" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN unit VARCHAR(64) NULL")
        else:
            cursor.execute("ALTER TABLE inventory_items MODIFY unit VARCHAR(64) NULL")
        if "bought_on" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN bought_on DATE NULL")
        if "days_since_bought" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN days_since_bought INT NULL")
        if "purchase_price" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN purchase_price DOUBLE NULL")
        if "purchase_store" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN purchase_store VARCHAR(255) NULL")
        if "purchase_currency" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN purchase_currency VARCHAR(16) NULL")
        if "expiry_date" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN expiry_date DATE NULL")
        if "low_stock_threshold" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN low_stock_threshold DOUBLE NULL")
        if "notes" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN notes TEXT NULL")
            cursor.execute("UPDATE inventory_items SET notes = '' WHERE notes IS NULL")
            cursor.execute("ALTER TABLE inventory_items MODIFY notes TEXT NOT NULL")
        if "tags" not in columns:
            cursor.execute("ALTER TABLE inventory_items ADD COLUMN tags TEXT NULL")
        if "updated_at" not in columns:
            cursor.execute(
                "ALTER TABLE inventory_items ADD COLUMN updated_at DATETIME(6) "
                "NOT NULL DEFAULT CURRENT_TIMESTAMP(6)"
            )

        indexes = self._table_indexes(cursor)
        self._create_index_if_missing(cursor, indexes, "idx_item_id", "item_id", unique=True)
        self._create_index_if_missing(cursor, indexes, "idx_item_key", "item_key")
        self._create_index_if_missing(cursor, indexes, "idx_item_type", "item_type")
        self._create_index_if_missing(cursor, indexes, "idx_category", "category")
        self._create_index_if_missing(cursor, indexes, "idx_location", "location")
        self._create_index_if_missing(cursor, indexes, "idx_expiry_date", "expiry_date")

    def _table_columns(self, cursor) -> set[str]:
        cursor.execute(
            """
            SELECT COLUMN_NAME
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'inventory_items'
            """,
            (self.database,),
        )
        return {row["COLUMN_NAME"] for row in cursor.fetchall()}

    def _table_indexes(self, cursor) -> set[str]:
        cursor.execute(
            """
            SELECT INDEX_NAME
            FROM INFORMATION_SCHEMA.STATISTICS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'inventory_items'
            """,
            (self.database,),
        )
        return {row["INDEX_NAME"] for row in cursor.fetchall()}

    def _drop_unique_item_key_indexes(self, cursor) -> None:
        cursor.execute(
            """
            SELECT INDEX_NAME
            FROM INFORMATION_SCHEMA.STATISTICS
            WHERE TABLE_SCHEMA = %s
              AND TABLE_NAME = 'inventory_items'
              AND COLUMN_NAME = 'item_key'
              AND NON_UNIQUE = 0
              AND INDEX_NAME <> 'PRIMARY'
            """,
            (self.database,),
        )
        for row in cursor.fetchall():
            cursor.execute(f"DROP INDEX {row['INDEX_NAME']} ON inventory_items")

    def _create_index_if_missing(
        self, cursor, indexes: set[str], name: str, column: str, unique: bool = False
    ) -> None:
        if name in indexes:
            return
        unique_sql = "UNIQUE " if unique else ""
        cursor.execute(f"CREATE {unique_sql}INDEX {name} ON inventory_items ({column})")

    def _load_rows(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT item_id, name, item_type, category, location, quantity, unit, bought_on,
                           days_since_bought,
                           purchase_price, purchase_store, purchase_currency,
                           expiry_date, low_stock_threshold, notes, tags, updated_at
                    FROM inventory_items
                    ORDER BY category, name
                    """
                )
                return list(cursor.fetchall())

    def _save_items(self, items: list[InventoryItem]) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT item_id FROM inventory_items")
                existing_ids = {row["item_id"] for row in cursor.fetchall()}
                current_ids = {item.item_id for item in items}

                stale_ids = existing_ids - current_ids
                if stale_ids:
                    cursor.executemany(
                        "DELETE FROM inventory_items WHERE item_id = %s",
                        [(item_id,) for item_id in stale_ids],
                    )

                for item in items:
                    item.refresh_days_since_bought()
                    cursor.execute(
                        """
                        INSERT INTO inventory_items (
                            item_id, item_key, name, item_type, category, location, quantity, unit,
                            bought_on, days_since_bought, purchase_price, purchase_store, purchase_currency,
                            expiry_date, low_stock_threshold, notes, tags, updated_at
                        )
                        VALUES (
                            %(item_id)s, %(item_key)s, %(name)s, %(item_type)s, %(category)s, %(location)s,
                            %(quantity)s, %(unit)s, %(bought_on)s, %(days_since_bought)s, %(purchase_price)s,
                            %(purchase_store)s, %(purchase_currency)s, %(expiry_date)s,
                            %(low_stock_threshold)s, %(notes)s, %(tags)s, %(updated_at)s
                        )
                        ON DUPLICATE KEY UPDATE
                            item_key = VALUES(item_key),
                            name = VALUES(name),
                            item_type = VALUES(item_type),
                            category = VALUES(category),
                            location = VALUES(location),
                            quantity = VALUES(quantity),
                            unit = VALUES(unit),
                            bought_on = VALUES(bought_on),
                            days_since_bought = VALUES(days_since_bought),
                            purchase_price = VALUES(purchase_price),
                            purchase_store = VALUES(purchase_store),
                            purchase_currency = VALUES(purchase_currency),
                            expiry_date = VALUES(expiry_date),
                            low_stock_threshold = VALUES(low_stock_threshold),
                            notes = VALUES(notes),
                            tags = VALUES(tags),
                            updated_at = VALUES(updated_at)
                        """,
                        self._item_to_row(item),
                    )
            connection.commit()

    def _item_to_row(self, item: InventoryItem) -> dict[str, Any]:
        return {
            "item_id": item.item_id,
            "item_key": item.key,
            "name": item.name,
            "item_type": item.item_type,
            "category": item.category,
            "location": item.location,
            "quantity": item.quantity,
            "unit": item.unit,
            "bought_on": item.bought_on,
            "days_since_bought": item.days_since_bought,
            "purchase_price": item.purchase_price,
            "purchase_store": item.purchase_store,
            "purchase_currency": item.purchase_currency,
            "expiry_date": item.expiry_date,
            "low_stock_threshold": item.low_stock_threshold,
            "notes": item.notes,
            "tags": json.dumps(item.tags),
            "updated_at": item.updated_at.replace(tzinfo=None),
        }

    def _row_to_item(self, row: dict[str, Any]) -> InventoryItem:
        tags = row.get("tags")
        if isinstance(tags, str):
            tags = json.loads(tags) if tags else []
        return InventoryItem.from_dict(
            {
                "item_id": row["item_id"],
                "name": row["name"],
                "item_type": row.get("item_type"),
                "category": row["category"],
                "location": row["location"],
                "quantity": row["quantity"],
                "unit": row["unit"],
                "bought_on": row["bought_on"],
                "days_since_bought": row.get("days_since_bought"),
                "purchase_price": row.get("purchase_price"),
                "purchase_store": row.get("purchase_store"),
                "purchase_currency": row.get("purchase_currency"),
                "expiry_date": row["expiry_date"],
                "low_stock_threshold": row["low_stock_threshold"],
                "notes": row["notes"],
                "tags": tags or [],
                "updated_at": row["updated_at"].isoformat(),
            }
        )
