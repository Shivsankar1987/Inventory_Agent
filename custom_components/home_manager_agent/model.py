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
    key = " ".join(value.strip().casefold().split())
    for article in ("the ", "a ", "an "):
        if key.startswith(article):
            return key[len(article) :]
    return key


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def days_since(value: date | None, today: date | None = None) -> int | None:
    """Return whole days since a date, or None when the date is unknown."""
    if value is None:
        return None
    today = today or date.today()
    return max(0, (today - value).days)


def normalized_values(values: list[str]) -> set[str]:
    return {normalize_key(value) for value in values if value}


def convert_quantity(value: float, from_unit: str | None, to_unit: str | None) -> float:
    """Convert between common weight units when possible."""
    source = normalize_key(from_unit or "")
    target = normalize_key(to_unit or "")
    if not source or not target or source == target:
        return value
    gram_units = {"g", "gram", "grams"}
    kg_units = {"kg", "kilogram", "kilograms", "kilo", "kilos"}
    if source in gram_units and target in kg_units:
        return value / 1000
    if source in kg_units and target in gram_units:
        return value * 1000
    return value


@dataclass(slots=True)
class InventoryItem:
    """A single household inventory item."""

    name: str
    item_type: str | None = None
    category: str | None = None
    location: str | None = None
    quantity: float | None = None
    unit: str | None = None
    bought_on: date | None = None
    days_since_bought: int | None = None
    purchase_price: float | None = None
    purchase_store: str | None = None
    purchase_currency: str | None = None
    expiry_date: date | None = None
    low_stock_threshold: float | None = None
    notes: str = ""
    tags: list[str] = field(default_factory=list)
    item_id: str = field(default_factory=lambda: uuid4().hex)
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def key(self) -> str:
        return normalize_key(self.name)

    @property
    def allows_duplicates(self) -> bool:
        markers = normalized_values(
            [self.item_type or "", self.category or "", *self.tags, self.name]
        )
        return bool(markers & {"leftover", "leftovers", "left over", "left overs"}) or any(
            marker.startswith(("leftover ", "left over ")) for marker in markers
        )

    @property
    def is_produce(self) -> bool:
        markers = normalized_values([self.category or "", *self.tags])
        return bool(markers & {"vegetable", "vegetables", "fruit", "fruits"})

    @property
    def is_leftover(self) -> bool:
        markers = normalized_values(
            [self.item_type or "", self.category or "", *self.tags, self.name]
        )
        return bool(markers & {"leftover", "leftovers", "left over", "left overs"}) or any(
            marker.startswith(("leftover ", "left over ")) for marker in markers
        )

    def apply_defaults(self, today: date | None = None) -> None:
        """Apply category-specific default dates and derived age fields."""
        today = today or date.today()
        if self.is_leftover:
            self.item_type = self.item_type or "leftover"
            self.category = self.category or "leftovers"
            if "leftover" not in normalized_values(self.tags):
                self.tags.append("leftover")
            if self.bought_on is None:
                self.bought_on = today
            if self.expiry_date is None:
                self.expiry_date = self.bought_on + timedelta(days=2)
        elif self.is_produce:
            if self.bought_on is None:
                self.bought_on = today
            if self.expiry_date is None:
                self.expiry_date = self.bought_on + timedelta(days=7)
        self.refresh_days_since_bought(today)

    def refresh_days_since_bought(self, today: date | None = None) -> bool:
        current = days_since(self.bought_on, today)
        changed = self.days_since_bought != current
        self.days_since_bought = current
        return changed

    def is_expired(self, today: date | None = None) -> bool:
        today = today or date.today()
        return self.expiry_date is not None and self.expiry_date < today

    def expires_within(self, days: int, today: date | None = None) -> bool:
        today = today or date.today()
        if self.expiry_date is None:
            return False
        return today <= self.expiry_date <= today + timedelta(days=days)

    def is_low_stock(self) -> bool:
        return (
            self.low_stock_threshold is not None
            and self.quantity is not None
            and self.quantity <= self.low_stock_threshold
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "name": self.name,
            "item_type": self.item_type,
            "category": self.category,
            "location": self.location,
            "quantity": self.quantity,
            "unit": self.unit,
            "bought_on": self.bought_on.isoformat() if self.bought_on else None,
            "days_since_bought": self.days_since_bought,
            "purchase_price": self.purchase_price,
            "purchase_store": self.purchase_store,
            "purchase_currency": self.purchase_currency,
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
            item_type=data.get("item_type") or None,
            category=data.get("category") or None,
            location=data.get("location") or None,
            quantity=(
                None
                if data.get("quantity") in (None, "")
                else float(data["quantity"])
            ),
            unit=data.get("unit") or None,
            bought_on=parse_date(data.get("bought_on")),
            days_since_bought=(
                None
                if data.get("days_since_bought") in (None, "")
                else int(data["days_since_bought"])
            ),
            purchase_price=(
                None
                if data.get("purchase_price") in (None, "")
                else float(data["purchase_price"])
            ),
            purchase_store=data.get("purchase_store") or None,
            purchase_currency=data.get("purchase_currency") or None,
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
        self._items_by_id: dict[str, InventoryItem] = {}
        for item in items or []:
            item.apply_defaults()
            self._items_by_id[item.item_id] = item

    @property
    def items(self) -> list[InventoryItem]:
        return sorted(
            self._items_by_id.values(),
            key=lambda item: (item.category or "", item.name, item.updated_at.isoformat()),
        )

    def get(self, name: str) -> InventoryItem | None:
        wanted = normalize_key(name)
        matches = [item for item in self.items if item.key == wanted]
        return matches[-1] if matches else None

    def _non_duplicate_with_key(self, key: str) -> InventoryItem | None:
        for item in self.items:
            if item.key == key and not item.allows_duplicates:
                return item
        return None

    def _old_name_for(self, item: InventoryItem) -> str:
        base = item.name if normalize_key(item.name).startswith("old ") else f"old {item.name}"
        existing_names = {normalize_key(value.name) for value in self.items}
        if normalize_key(base) not in existing_names:
            return base
        suffix = item.bought_on.isoformat() if item.bought_on else item.updated_at.date().isoformat()
        candidate = f"{base} {suffix}"
        counter = 2
        while normalize_key(candidate) in existing_names:
            counter += 1
            candidate = f"{base} {suffix} {counter}"
        return candidate

    def add_or_update(self, item: InventoryItem, merge_quantity: bool = False) -> InventoryItem:
        item.apply_defaults()
        if item.item_id in self._items_by_id:
            item.updated_at = utc_now()
            self._items_by_id[item.item_id] = item
            return item
        existing = None if item.allows_duplicates else self._non_duplicate_with_key(item.key)
        if existing and item.is_produce:
            existing.name = self._old_name_for(existing)
            existing.updated_at = utc_now()
        elif existing and merge_quantity:
            if item.quantity is not None and existing.quantity is not None:
                item.quantity += existing.quantity
            item.item_id = existing.item_id
        elif existing:
            item.item_id = existing.item_id
        item.updated_at = utc_now()
        self._items_by_id[item.item_id] = item
        return item

    def update(self, name: str, changes: dict[str, Any]) -> InventoryItem:
        existing = self.get(name)
        if existing is None:
            raise KeyError(f"Item not found: {name}")

        data = existing.to_dict()
        data.update({key: value for key, value in changes.items() if value is not None})
        updated = InventoryItem.from_dict(data)
        updated.apply_defaults()
        updated.updated_at = utc_now()

        self._items_by_id[existing.item_id] = updated
        return updated

    def remove(self, name: str) -> InventoryItem:
        item = self.get(name)
        if item is None:
            raise KeyError(f"Item not found: {name}")
        self._items_by_id.pop(item.item_id, None)
        return item

    def consume(self, name: str, amount: float, unit: str | None = None) -> InventoryItem | None:
        if amount <= 0:
            raise ValueError("Amount must be greater than zero")
        item = self.get(name)
        if item is None:
            raise KeyError(f"Item not found: {name}")
        if item.quantity is None:
            raise ValueError(f"Quantity is unknown for item: {name}")
        item.quantity -= convert_quantity(amount, unit, item.unit)
        item.updated_at = utc_now()
        if item.quantity <= 0:
            self.remove(name)
            return None
        return item

    def reduce_by_percent(self, name: str, percentage: float) -> InventoryItem | None:
        if percentage <= 0 or percentage > 100:
            raise ValueError("Percentage must be greater than 0 and at most 100")
        item = self.get(name)
        if item is None:
            raise KeyError(f"Item not found: {name}")
        if item.quantity is None:
            raise ValueError(f"Quantity is unknown for item: {name}")
        item.quantity -= item.quantity * (percentage / 100)
        item.updated_at = utc_now()
        if item.quantity <= 0:
            self.remove(name)
            return None
        return item

    def set_quantity(
        self, name: str, target_quantity: float, unit: str | None = None
    ) -> InventoryItem | None:
        if target_quantity < 0:
            raise ValueError("Target quantity cannot be negative")
        item = self.get(name)
        if item is None:
            raise KeyError(f"Item not found: {name}")
        if item.unit:
            item.quantity = convert_quantity(target_quantity, unit, item.unit)
        else:
            item.quantity = target_quantity
            item.unit = unit
        item.updated_at = utc_now()
        if item.quantity <= 0:
            self.remove(name)
            return None
        return item

    def refresh_derived_fields(self, today: date | None = None) -> int:
        changed = 0
        for item in self.items:
            if item.refresh_days_since_bought(today):
                changed += 1
        return changed

    def filter_items(
        self,
        *,
        name: str | None = None,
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
        if name:
            wanted = normalize_key(name)
            results = [item for item in results if wanted in normalize_key(item.name)]
        if category:
            wanted = normalize_key(category)
            results = [
                item for item in results if item.category and normalize_key(item.category) == wanted
            ]
        if location:
            wanted = normalize_key(location)
            results = [
                item for item in results if item.location and normalize_key(item.location) == wanted
            ]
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
        return sorted(suggestions.values(), key=lambda item: (item.get("category") or "", item["name"]))

    def to_list(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self.items]

    @classmethod
    def from_list(cls, data: list[dict[str, Any]]) -> "Inventory":
        return cls([InventoryItem.from_dict(item) for item in data])
