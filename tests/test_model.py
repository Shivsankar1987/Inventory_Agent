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

    def test_missing_fields_stay_unknown(self):
        item = InventoryItem.from_dict({"name": "Tomatoes"})

        self.assertIsNone(item.category)
        self.assertIsNone(item.location)
        self.assertIsNone(item.quantity)
        self.assertIsNone(item.unit)
        self.assertIsNone(item.purchase_price)

    def test_filter_by_name(self):
        inventory = Inventory(
            [
                InventoryItem(name="Organic Milk"),
                InventoryItem(name="Tomatoes"),
            ]
        )

        results = inventory.filter_items(name="milk")

        self.assertEqual([item.name for item in results], ["Organic Milk"])

    def test_remove_ignores_leading_article(self):
        inventory = Inventory([InventoryItem(name="Tomatoes")])

        removed = inventory.remove("the tomatoes")

        self.assertEqual(removed.name, "Tomatoes")
        self.assertIsNone(inventory.get("tomatoes"))

    def test_produce_defaults_to_one_week_expiry_and_age(self):
        item = InventoryItem(
            name="Tomatoes",
            category="vegetables",
            bought_on=date(2026, 5, 1),
        )

        item.apply_defaults(today=date(2026, 5, 5))

        self.assertEqual(item.expiry_date, date(2026, 5, 8))
        self.assertEqual(item.days_since_bought, 4)

    def test_leftovers_allow_duplicate_entries(self):
        inventory = Inventory()

        first = inventory.add_or_update(
            InventoryItem(name="leftover rice", location="fridge", bought_on=date(2026, 5, 1))
        )
        second = inventory.add_or_update(
            InventoryItem(name="leftover rice", location="fridge", bought_on=date(2026, 5, 2))
        )

        self.assertNotEqual(first.item_id, second.item_id)
        self.assertEqual(len(inventory.filter_items(tag="leftover")), 2)
        self.assertEqual(first.expiry_date, date(2026, 5, 3))
        self.assertEqual(second.expiry_date, date(2026, 5, 4))

    def test_consume_converts_grams_from_kg_item(self):
        inventory = Inventory([InventoryItem(name="Tomatoes", quantity=1, unit="kg")])

        item = inventory.consume("tomatoes", 250, unit="grams")

        self.assertAlmostEqual(item.quantity, 0.75)
        self.assertEqual(item.unit, "kg")

    def test_reduce_by_percent(self):
        inventory = Inventory([InventoryItem(name="Apples", quantity=2, unit="kg")])

        item = inventory.reduce_by_percent("apples", 50)

        self.assertEqual(item.quantity, 1)
        self.assertEqual(item.unit, "kg")

    def test_set_quantity_converts_to_existing_unit(self):
        inventory = Inventory([InventoryItem(name="Carrots", quantity=2, unit="kg")])

        item = inventory.set_quantity("carrots", 500, unit="grams")

        self.assertAlmostEqual(item.quantity, 0.5)
        self.assertEqual(item.unit, "kg")

    def test_adding_fresh_produce_renames_old_record(self):
        inventory = Inventory(
            [
                InventoryItem(
                    name="Tomatoes",
                    category="vegetables",
                    quantity=250,
                    unit="grams",
                    bought_on=date(2026, 5, 1),
                )
            ]
        )

        fresh = inventory.add_or_update(
            InventoryItem(
                name="Tomatoes",
                category="vegetables",
                quantity=1,
                unit="kg",
                bought_on=date(2026, 5, 10),
            )
        )

        names = [item.name for item in inventory.filter_items(category="vegetables")]
        self.assertIn("old Tomatoes", names)
        self.assertIn("Tomatoes", names)
        self.assertEqual(fresh.quantity, 1)
        self.assertEqual(inventory.get("tomatoes").item_id, fresh.item_id)


if __name__ == "__main__":
    unittest.main()
