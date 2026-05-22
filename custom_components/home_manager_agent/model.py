"""Pure inventory model for Home Manager Agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4


def parse_date(value: Any) -> date | None:
    """Parse a Home Assistant date-like value into a date."""
    if value in (None, ""):
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        return datetime.strptime(value, "%Y-%m-%d").date()
    raise ValueError(f"Unsupported date value: {value!r}")


def normalize_key(value: str) -> str:
    """Return a stable key for names, categories, locations, and tags."""
    return " ".join(value.strip().casefold().split())


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


@dataclass(slots=True)
class InventoryItem:
    """A single household inventory item."""

    name: str
    category: str = "general"
    location: str = "home"
    quantity: float = 1
    unit: str = "pcs"
    bought_on: date | None = None
    expiry_date: date | None = None
    low_stock_threshold: float | None = None
    notes: str = ""
    tags: list[str] = field(default_factory=list)
    item_id: str = field(default_factory=lambda: uuid4().hex)
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def key(self) -> str:
        return normalize_key(self.name)

    def is_expired(self, today: date | None = None) -> bool:
        today = today or date.today()
        return self.expiry_date is not None and self.expiry_date < today

    def expires_within(self, days: int, today: date | None = None) -> bool:
        today = today or date.today()
        if self.expiry_date is None:
            return False
        return today <= self.expiry_date <= today + timedelta(days=days)

    def is_low_stock(self) -> bool:
        return self.low_stock_threshold is not None and self.quantity <= self.low_stock_threshold

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "name": self.name,
            "category": self.category,
            "location": self.location,
            "quantity": self.quantity,
            "unit": self.unit,
            "bought_on": self.bought_on.isoformat() if self.bought_on else None,
            "expiry_date": self.expiry_date.isoformat() if self.expiry_date else None,
            "low_stock_threshold": self.low_stock_threshold,
            "notes": self.notes,
            "tags": list(self.tags),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "InventoryItem":
        return cls(
            item_id=data.get("item_id") or uuid4().hex,
            name=data["name"],
            category=data.get("category") or "general",
            location=data.get("location") or "home",
            quantity=float(data.get("quantity", 1)),
            unit=data.get("unit") or "pcs",
            bought_on=parse_date(data.get("bought_on")),
            expiry_date=parse_date(data.get("expiry_date")),
            low_stock_threshold=(
                None
                if data.get("low_stock_threshold") in (None, "")
                else float(data["low_stock_threshold"])
            ),
            notes=data.get("notes") or "",
            tags=list(data.get("tags") or []),
            updated_at=(
                datetime.fromisoformat(data["updated_at"])
                if data.get("updated_at")
                else utc_now()
            ),
        )


class Inventory:
    """In-memory inventory operations."""

    def __init__(self, items: list[InventoryItem] | None = None) -> None:
        self._items_by_key: dict[str, InventoryItem] = {}
        for item in items or []:
            self._items_by_key[item.key] = item

    @property
    def items(self) -> list[InventoryItem]:
        return sorted(self._items_by_key.values(), key=lambda item: (item.category, item.name))

    def get(self, name: str) -> InventoryItem | None:
        return self._items_by_key.get(normalize_key(name))

    def add_or_update(self, item: InventoryItem, merge_quantity: bool = False) -> InventoryItem:
        existing = self.get(item.name)
        if existing and merge_quantity:
            item.quantity += existing.quantity
            item.item_id = existing.item_id
        item.updated_at = utc_now()
        self._items_by_key[item.key] = item
        return item

    def update(self, name: str, changes: dict[str, Any]) -> InventoryItem:
        existing = self.get(name)
        if existing is None:
            raise KeyError(f"Item not found: {name}")

        data = existing.to_dict()
        data.update({key: value for key, value in changes.items() if value is not None})
        updated = InventoryItem.from_dict(data)
        updated.updated_at = utc_now()

        if updated.key != existing.key:
            self._items_by_key.pop(existing.key, None)
        self._items_by_key[updated.key] = updated
        return updated

    def remove(self, name: str) -> InventoryItem:
        item = self._items_by_key.pop(normalize_key(name), None)
        if item is None:
            raise KeyError(f"Item not found: {name}")
        return item

    def consume(self, name: str, amount: float) -> InventoryItem | None:
        if amount <= 0:
            raise ValueError("Amount must be greater than zero")
        item = self.get(name)
        if item is None:
            raise KeyError(f"Item not found: {name}")
        item.quantity -= amount
        item.updated_at = utc_now()
        if item.quantity <= 0:
            self.remove(name)
            return None
        return item

    def filter_items(
        self,
        *,
        category: str | None = None,
        location: str | None = None,
        tag: str | None = None,
        expires_within_days: int | None = None,
        include_expired: bool = True,
        low_stock_only: bool = False,
        today: date | None = None,
    ) -> list[InventoryItem]:
        today = today or date.today()
        results = self.items
        if category:
            wanted = normalize_key(category)
            results = [item for item in results if normalize_key(item.category) == wanted]
        if location:
            wanted = normalize_key(location)
            results = [item for item in results if normalize_key(item.location) == wanted]
        if tag:
            wanted = normalize_key(tag)
            results = [
                item for item in results if wanted in {normalize_key(value) for value in item.tags}
            ]
        if expires_within_days is not None:
            results = [
                item for item in results if item.expires_within(expires_within_days, today)
            ]
        if not include_expired:
            results = [item for item in results if not item.is_expired(today)]
        if low_stock_only:
            results = [item for item in results if item.is_low_stock()]
        return results

    def summary(self, warning_days: int, today: date | None = None) -> dict[str, Any]:
        today = today or date.today()
        expired = [item for item in self.items if item.is_expired(today)]
        expiring = [item for item in self.items if item.expires_within(warning_days, today)]
        low_stock = [item for item in self.items if item.is_low_stock()]
        return {
            "total_items": len(self.items),
            "expired_count": len(expired),
            "expiring_soon_count": len(expiring),
            "low_stock_count": len(low_stock),
            "expired": [item.to_dict() for item in expired],
            "expiring_soon": [item.to_dict() for item in expiring],
            "low_stock": [item.to_dict() for item in low_stock],
        }

    def shopping_suggestions(self, warning_days: int, today: date | None = None) -> list[dict[str, Any]]:
        summary = self.summary(warning_days, today)
        suggestions: dict[str, dict[str, Any]] = {}
        for reason, items in (
            ("expired", summary["expired"]),
            ("expiring soon", summary["expiring_soon"]),
            ("low stock", summary["low_stock"]),
        ):
            for item in items:
                key = normalize_key(item["name"])
                suggestions.setdefault(
                    key,
                    {
                        "name": item["name"],
                        "category": item["category"],
                        "location": item["location"],
                        "unit": item["unit"],
                        "reasons": [],
                    },
                )
                suggestions[key]["reasons"].append(reason)
        return sorted(suggestions.values(), key=lambda item: (item["category"], item["name"]))

    def to_list(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self.items]

    @classmethod
    def from_list(cls, data: list[dict[str, Any]]) -> "Inventory":
        return cls([InventoryItem.from_dict(item) for item in data])
