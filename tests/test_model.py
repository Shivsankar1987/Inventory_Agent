from datetime import date
import importlib.util
from pathlib import Path
import sys
import unittest

MODEL_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "home_manager_agent"
    / "model.py"
)
SPEC = importlib.util.spec_from_file_location("home_manager_agent_model", MODEL_PATH)
model = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = model
SPEC.loader.exec_module(model)

Inventory = model.Inventory
InventoryItem = model.InventoryItem


class InventoryModelTest(unittest.TestCase):
    def test_inventory_summary_counts_expiry_and_low_stock(self):
        inventory = Inventory(
            [
                InventoryItem(
                    name="Milk",
                    category="food",
                    quantity=1,
                    expiry_date=date(2026, 5, 22),
                    low_stock_threshold=1,
                ),
                InventoryItem(
                    name="Tomatoes",
                    category="vegetables",
                    quantity=6,
                    expiry_date=date(2026, 5, 18),
                ),
                InventoryItem(name="Soap", category="cleaning", quantity=4, low_stock_threshold=1),
            ]
        )

        summary = inventory.summary(7, today=date(2026, 5, 21))

        self.assertEqual(summary["total_items"], 3)
        self.assertEqual(summary["expired_count"], 1)
        self.assertEqual(summary["expiring_soon_count"], 1)
        self.assertEqual(summary["low_stock_count"], 1)

    def test_consume_removes_item_when_quantity_reaches_zero(self):
        inventory = Inventory([InventoryItem(name="Soap", quantity=1)])

        item = inventory.consume("soap", 1)

        self.assertIsNone(item)
        self.assertIsNone(inventory.get("Soap"))

    def test_filter_by_category_and_tag(self):
        inventory = Inventory(
            [
                InventoryItem(name="Rice", category="food", tags=["staple"]),
                InventoryItem(name="Detergent", category="cleaning", tags=["laundry"]),
            ]
        )

        results = inventory.filter_items(category="FOOD", tag="staple")

        self.assertEqual([item.name for item in results], ["Rice"])

    def test_update_renames_item_without_leaving_old_key(self):
        inventory = Inventory([InventoryItem(name="Hand soap", quantity=2)])

        updated = inventory.update("hand soap", {"name": "Bathroom soap", "quantity": 3})

        self.assertEqual(updated.name, "Bathroom soap")
        self.assertIsNone(inventory.get("Hand soap"))
        self.assertEqual(inventory.get("Bathroom soap").quantity, 3)

    def test_consume_requires_positive_amount(self):
        inventory = Inventory([InventoryItem(name="Milk", quantity=1)])

        with self.assertRaises(ValueError):
            inventory.consume("Milk", 0)


if __name__ == "__main__":
    unittest.main()
