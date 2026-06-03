import importlib.util
from pathlib import Path
import sys
import types
import unittest


APP_PATH = (
    Path(__file__).resolve().parents[1]
    / "appdaemon"
    / "apps"
    / "home_manager_agent.py"
)

appdaemon_module = types.ModuleType("appdaemon")
plugins_module = types.ModuleType("appdaemon.plugins")
hass_plugin_module = types.ModuleType("appdaemon.plugins.hass")
hassapi_module = types.ModuleType("appdaemon.plugins.hass.hassapi")


class FakeHass:
    pass


hassapi_module.Hass = FakeHass
pymysql_module = types.ModuleType("pymysql")
cursors_module = types.ModuleType("pymysql.cursors")
cursors_module.DictCursor = object
pymysql_module.cursors = cursors_module
sys.modules.setdefault("appdaemon", appdaemon_module)
sys.modules.setdefault("appdaemon.plugins", plugins_module)
sys.modules.setdefault("appdaemon.plugins.hass", hass_plugin_module)
sys.modules.setdefault("appdaemon.plugins.hass.hassapi", hassapi_module)
sys.modules.setdefault("pymysql", pymysql_module)
sys.modules.setdefault("pymysql.cursors", cursors_module)

SPEC = importlib.util.spec_from_file_location("home_manager_appdaemon", APP_PATH)
app = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = app
SPEC.loader.exec_module(app)

HomeManagerAgent = app.HomeManagerAgent


class AppDaemonPayloadTest(unittest.TestCase):
    def setUp(self):
        self.agent = HomeManagerAgent()

    def test_remove_sends_only_name(self):
        result = self.agent.service_data_for_action(
            "remove",
            {
                "name": "tomatoes",
                "location": "fridge",
                "quantity": 500,
                "unit": "grams",
            },
        )

        self.assertEqual(result, {"name": "tomatoes"})

    def test_move_sends_only_name_and_location(self):
        result = self.agent.service_data_for_action(
            "move",
            {
                "name": "milk",
                "location": "fridge",
                "quantity": 2,
                "unit": "liters",
                "category": "food",
                "amount": 1,
            },
        )

        self.assertEqual(result, {"name": "milk", "location": "fridge"})

    def test_update_ignores_consume_only_fields(self):
        result = self.agent.service_data_for_action(
            "update",
            {
                "name": "tomatoes",
                "location": "fridge",
                "quantity": 500,
                "unit": "grams",
                "amount": 100,
                "percentage": 50,
                "target_quantity": 250,
                "expires_within_days": 3,
            },
        )

        self.assertEqual(
            result,
            {
                "name": "tomatoes",
                "location": "fridge",
                "quantity": 500,
                "unit": "grams",
            },
        )

    def test_add_keeps_purchase_fields(self):
        result = self.agent.service_data_for_action(
            "add",
            {
                "name": "milk",
                "location": "fridge",
                "quantity": 2,
                "unit": "liters",
                "bought_on": "2026-05-22",
                "purchase_price": 3.5,
                "purchase_store": "Lidl",
                "purchase_currency": "EUR",
                "item_type": "leftover",
                "unsupported": "ignored",
            },
        )

        self.assertEqual(
            result,
            {
                "name": "milk",
                "location": "fridge",
                "quantity": 2,
                "unit": "liters",
                "bought_on": "2026-05-22",
                "purchase_price": 3.5,
                "purchase_store": "Lidl",
                "purchase_currency": "EUR",
                "item_type": "leftover",
            },
        )

    def test_consume_keeps_percentage_and_target_quantity(self):
        result = self.agent.service_data_for_action(
            "consume",
            {
                "name": "tomatoes",
                "percentage": 50,
                "target_quantity": 500,
                "unit": "grams",
                "quantity": 999,
            },
        )

        self.assertEqual(
            result,
            {
                "name": "tomatoes",
                "percentage": 50,
                "target_quantity": 500,
                "unit": "grams",
            },
        )

    def test_item_age_format_for_leftovers(self):
        self.agent.max_items_in_message = 12
        result = self.agent.format_item_list(
            [
                {
                    "name": "leftover rice",
                    "item_type": "leftover",
                    "category": "leftovers",
                    "location": "fridge",
                    "quantity": None,
                    "unit": None,
                    "bought_on": "2026-05-20",
                    "days_since_bought": 3,
                    "expiry_date": "2026-05-22",
                    "purchase_price": None,
                    "tags": ["leftover"],
                }
            ],
            {"category": "leftovers"},
        )

        self.assertIn("3 days old", result)

    def test_item_list_uses_one_numbered_line_per_item(self):
        self.agent.max_items_in_message = 12
        result = self.agent.format_item_list(
            [
                {
                    "name": "tomato",
                    "location": "fridge",
                    "quantity": 500,
                    "unit": "grams",
                    "bought_on": "2026-05-23",
                    "expiry_date": "2026-05-30",
                    "purchase_price": None,
                    "tags": [],
                },
                {
                    "name": "cluster beans",
                    "location": "fridge",
                    "quantity": 200,
                    "unit": "grams",
                    "bought_on": "2026-05-23",
                    "expiry_date": "2026-05-30",
                    "purchase_price": None,
                    "tags": [],
                },
            ],
            {},
        )

        self.assertEqual(result.count("\n"), 1)
        self.assertIn("1. tomato:", result)
        self.assertIn("2. cluster beans:", result)

    def test_debug_alexa_response_uses_short_speech_and_card_debug(self):
        self.agent.last_command_debug = '{"large": "debug"}'
        self.agent.extract_debug_flag = lambda text: True
        self.agent.run_text_command_for_response = lambda text, debug=False: '{"large": "debug"}'

        result = self.agent.run_text_command_for_alexa("debug list fridge")

        self.assertEqual(result["speech"], "Debug details are shown in the Alexa card.")
        self.assertEqual(result["card_text"], '{"large": "debug"}')

    def test_validate_remove_rejects_missing_item(self):
        self.agent.query_items = lambda **kwargs: []
        self.agent.invalidate_inventory_cache = lambda: None

        with self.assertRaisesRegex(ValueError, "couldn't find butter"):
            self.agent.validate_inventory_change("remove", {"name": "butter"})

    def test_validate_remove_accepts_exact_item_with_article(self):
        self.agent.query_items = lambda **kwargs: [{"name": "Butter"}]
        self.agent.invalidate_inventory_cache = lambda: None

        self.agent.validate_inventory_change("remove", {"name": "the butter"})

    def test_format_change_result_is_specific(self):
        result = self.agent.format_change_result("remove", {"name": "butter"})

        self.assertEqual(result, "Done. I removed butter.")

    def test_debug_preview_batch_does_not_write_inventory(self):
        self.agent.validate_inventory_change = lambda action, service_data: None
        result = self.agent.preview_inventory_batch(
            {
                "action": "batch",
                "items": [
                    {"action": "remove", "name": "old cluster beans"},
                    {"action": "remove", "name": "chili"},
                ],
            }
        )

        self.assertFalse(result["writes_inventory"])
        self.assertEqual(result["items"][0]["service_data"]["service_data"], {"name": "old cluster beans"})
        self.assertEqual(result["items"][1]["service_data"]["service_data"], {"name": "chili"})


if __name__ == "__main__":
    unittest.main()
