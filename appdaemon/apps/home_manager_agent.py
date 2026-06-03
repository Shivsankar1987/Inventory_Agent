"""AppDaemon agents for the Home Manager Agent integration.

This app is the behavior layer. The Home Assistant integration owns the
inventory data and services; this AppDaemon app schedules checks, creates
human-friendly messages, and accepts structured command events.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import urllib.error
import urllib.request
from typing import Any

import appdaemon.plugins.hass.hassapi as hass
import pymysql
from pymysql.cursors import DictCursor


APP_VERSION = "2026.05.23-action-boundary-v2"


class HomeManagerAgent(hass.Hass):
    """Daily home manager and command dispatcher."""

    def initialize(self) -> None:
        self.warning_days = int(self.args.get("expiry_warning_days", 7))
        self.notify_services = self.normalize_notify_services(self.args.get("notify_service"))
        self.daily_time = self.args.get("daily_check_time", "08:00:00")
        self.database = self.args["database"]
        self.llm = self.args.get("llm", {})
        self.alexa_endpoint_name = self.args.get("alexa_endpoint", "home_manager_alexa")
        self.alexa_shared_secret = self.args.get("alexa_shared_secret")
        self.cache_seconds = int(self.args.get("cache_seconds", 60))
        self.max_items_in_message = int(self.args.get("max_items_in_message", 12))
        self.call_integration_daily_check = self.as_bool(
            self.args.get("call_integration_daily_check", False)
        )
        self.enable_dashboard_sensors = self.as_bool(
            self.args.get("enable_dashboard_sensors", True)
        )
        self.refresh_dashboard_on_start = self.as_bool(
            self.args.get("refresh_dashboard_on_start", True)
        )
        self.watch_summary_sensors = self.as_bool(
            self.args.get("watch_summary_sensors", False)
        )
        self.debug_commands = self.as_bool(self.args.get("debug_commands", False))
        self.dashboard_min_refresh_seconds = int(
            self.args.get("dashboard_min_refresh_seconds", 30)
        )
        self._inventory_cache: list[dict[str, Any]] | None = None
        self._inventory_cache_until: datetime | None = None
        self._dashboard_last_refresh: datetime | None = None
        self._dashboard_state_cache: dict[str, dict[str, str]] = {}
        self.low_stock_sensor = self.args.get(
            "low_stock_sensor", "sensor.home_manager_agent_low_stock_items"
        )
        self.expiring_sensor = self.args.get(
            "expiring_sensor", "sensor.home_manager_agent_expiring_soon_items"
        )
        self.dashboard_sections = self.args.get(
            "dashboard_sections",
            {
                "food_inventory": {
                    "entity": "sensor.home_manager_food_inventory",
                    "name": "Food_Inventory",
                    "categories": ["food"],
                },
                "vegetables_fruits": {
                    "entity": "sensor.home_manager_vegetables_fruits",
                    "name": "Available Vegetables and Fruits",
                    "categories": ["vegetables", "fruits"],
                },
                "home_inventory": {
                    "entity": "sensor.home_manager_home_inventory",
                    "name": "Home_Inventory",
                    "categories": ["home", "household", "cleaning", "soap", "detergent"],
                },
            },
        )

        self.run_daily(self.daily_check, self.daily_time)
        self.listen_event(self.handle_command, "home_manager_agent_command")
        self.listen_event(self.handle_text_command, "home_manager_agent_text_command")
        self.register_endpoint(self.alexa_endpoint, self.alexa_endpoint_name)
        if self.watch_summary_sensors:
            self.listen_state(self.low_stock_changed, self.low_stock_sensor)
            self.listen_state(self.expiring_changed, self.expiring_sensor)

        if self.refresh_dashboard_on_start:
            self.refresh_dashboard_sections(force=True)
        self.log("Home Manager AppDaemon agent is ready")

    def alexa_endpoint(self, json_obj: dict[str, Any], **kwargs):
        """HTTP endpoint for an Alexa skill Lambda bridge."""
        if self.alexa_shared_secret and json_obj.get("secret") != self.alexa_shared_secret:
            return {"speech": "Home Manager authorization failed."}, 401

        text = str(json_obj.get("text") or "").strip()
        if not text:
            return {"speech": "I did not receive a Home Manager command."}, 400

        try:
            response = self.run_text_command_for_alexa(text)
            return response, 200
        except Exception as err:
            self.log(f"Alexa endpoint failed: {err}", level="ERROR")
            return {"speech": f"Home Manager could not complete that: {err}"}, 200

    def run_text_command_for_alexa(self, text: str) -> dict[str, str]:
        debug = self.extract_debug_flag(text)
        speech = self.run_text_command_for_response(text, debug=debug)
        card_text = self.last_command_debug if debug and self.last_command_debug else speech
        if debug:
            speech = "Debug details are shown in the Alexa card."
        return {
            "speech": speech,
            "card_title": "Home Manager",
            "card_text": card_text,
        }

    def extract_debug_flag(self, text: str) -> bool:
        lowered = text.casefold()
        return lowered.startswith("debug ") or " debug " in f" {lowered} "

    def handle_text_command(
        self,
        event_name: str,
        data: dict[str, Any],
        kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Translate a natural-language request into a safe structured command."""
        text = str(data.get("text") or data.get("message") or "").strip()
        reply_to = data.get("reply_to")

        if not text:
            self.notify("Home manager", "No text command was provided.", reply_to)
            return

        try:
            command = self.parse_text_with_llm(text)
            self.log(f"LLM parsed home manager command: {command}")
            self.handle_command(
                "home_manager_agent_command",
                self.command_to_event_data(command, reply_to),
            )
        except Exception as err:
            self.log(f"Natural-language command failed: {err}", level="ERROR")
            self.notify("Home manager could not understand", str(err), reply_to)

    def run_text_command_for_response(self, text: str, debug: bool = False) -> str:
        self.last_command_debug = ""
        original_text = text
        text = self.clean_debug_text(text)
        command = self.parse_text_with_llm(text)
        self.record_command_debug(original_text, command)
        action = str(command.get("action", "")).strip().lower()

        if action == "check":
            return self.format_daily_message(self.get_inventory_summary())
        if action == "list":
            items = self.query_items(
                name=command.get("name"),
                category=command.get("category"),
                location=command.get("location"),
                tag=None,
                expires_within_days=command.get("expires_within_days"),
                low_stock_only=bool(command.get("low_stock_only") or False),
            )
            if debug:
                self.record_command_debug(original_text, command)
                return self.last_command_debug
            return self.format_item_list(items, command)
        if action == "shopping_suggestions":
            if debug:
                self.record_command_debug(original_text, command)
                return self.last_command_debug
            return self.format_shopping_suggestions(self.get_shopping_suggestions())
        if action == "batch":
            if debug:
                preview = self.preview_inventory_batch(command)
                self.record_command_debug(original_text, command, preview)
                return f"Debug complete. I parsed {len(preview.get('items', []))} inventory requests."
            count = self.apply_inventory_batch(command)
            return f"Done. I completed {count} inventory requests."

        event_data = self.command_to_event_data(command)
        if debug:
            preview = self.preview_inventory_change(event_data)
            self.record_command_debug(original_text, command, preview)
            return f"Debug complete. I parsed a {action} request."
        try:
            service_data = self.apply_inventory_change(event_data)
        except ValueError as err:
            self.record_command_debug(original_text, command, {"error": str(err)})
            return str(err)
        self.record_command_debug(original_text, command, service_data)
        return self.format_change_result(action, service_data)

    def clean_debug_text(self, text: str) -> str:
        words = text.split()
        return " ".join(word for word in words if word.casefold() != "debug")

    def record_command_debug(
        self,
        text: str,
        command: dict[str, Any],
        service_data: dict[str, Any] | None = None,
    ) -> None:
        if self.debug_commands:
            self.log(
                "Home Manager command debug: "
                + json.dumps(
                    {
                        "text": text,
                        "llm_command": command,
                        "service_data": service_data,
                    },
                    default=str,
                )
            )
        self.last_command_debug = json.dumps(
            {
                "app_version": APP_VERSION,
                "text": text,
                "llm_command": command,
                "service_data": service_data,
            },
            indent=2,
            default=str,
        )

    def daily_check(self, kwargs: dict[str, Any] | None = None) -> None:
        """Run the morning inventory routine."""
        self.refresh_days_since_bought()
        summary = self.get_inventory_summary()
        message = self.format_daily_message(summary)

        if self.call_integration_daily_check:
            self.call_service("home_manager_agent/daily_check")
        self.refresh_dashboard_sections(force=True)
        self.notify("Home manager daily check", message)
        self.fire_event(
            "home_manager_agent_daily_report",
            summary=summary,
            message=message,
        )

    def handle_command(
        self,
        event_name: str,
        data: dict[str, Any],
        kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Handle structured commands from automations, Assist, or webhooks.

        Expected event shape:

        event_type: home_manager_agent_command
        event_data:
          action: list | check | shopping_suggestions | add | update | move | consume | remove
          reply_to: optional notify service or list of services
          ...service fields
        """
        action = str(data.get("action", "")).strip().lower()
        reply_to = data.get("reply_to")

        try:
            if action == "check":
                summary = self.get_inventory_summary()
                message = self.format_daily_message(summary)
                self.notify("Home manager check", message, reply_to)
                self.fire_event("home_manager_agent_response", action=action, result=summary)
                return

            if action == "list":
                items = self.query_items(
                    category=data.get("category"),
                    location=data.get("location"),
                    name=data.get("name"),
                    tag=data.get("tag"),
                    expires_within_days=data.get("expires_within_days"),
                    low_stock_only=bool(data.get("low_stock_only", False)),
                )
                message = self.format_item_list(items, data)
                self.notify("Home manager list", message, reply_to)
                self.fire_event("home_manager_agent_response", action=action, items=items)
                return

            if action == "shopping_suggestions":
                suggestions = self.get_shopping_suggestions()
                message = self.format_shopping_suggestions(suggestions)
                self.notify("Shopping suggestions", message, reply_to)
                self.fire_event(
                    "home_manager_agent_response",
                    action=action,
                    suggestions=suggestions,
                )
                return

            if action == "batch":
                count = self.apply_inventory_batch(data)
                self.record_command_debug(data.get("_debug_text", str(data)), data)
                self.notify(
                    "Home manager updated",
                    f"Done. I completed {count} inventory requests.",
                    reply_to,
                )
                self.fire_event(
                    "home_manager_agent_response",
                    action=action,
                    accepted=True,
                    count=count,
                )
                return

            if action in {"add", "update", "move", "consume", "remove"}:
                service_data = self.apply_inventory_change(data)
                self.record_command_debug(data.get("_debug_text", str(data)), data, service_data)
                self.notify("Home manager updated", f"Done: {action} {data.get('name', '')}".strip(), reply_to)
                self.fire_event(
                    "home_manager_agent_response",
                    action=action,
                    accepted=True,
                    service_data=service_data,
                )
                return

            self.notify(
                "Home manager command",
                f"Unknown action: {action or '(missing)'}",
                reply_to,
            )
        except Exception as err:
            self.log(f"Home manager command failed: {err}", level="ERROR")
            self.notify("Home manager error", str(err), reply_to)

    def command_to_event_data(
        self, command: dict[str, Any], reply_to: str | list[str] | None = None
    ) -> dict[str, Any]:
        data = {
            key: value
            for key, value in command.items()
            if value not in (None, "", [])
            and key not in {"confidence", "explanation", "confirmed", "_debug_text"}
        }
        if data.get("action") == "delete":
            data["action"] = "remove"
        if reply_to:
            data["reply_to"] = reply_to
        return data

    def apply_inventory_batch(self, data: dict[str, Any]) -> int:
        items = data.get("items") or []
        if not isinstance(items, list) or not items:
            raise ValueError("Batch command did not include any items.")
        count = 0
        applied_items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            command = self.command_to_event_data(item)
            service_data = self.apply_inventory_change(command)
            applied_items.append({"command": command, "service_data": service_data})
            count += 1
        if count:
            self.schedule_post_write_refresh()
            self.record_command_debug(data.get("_debug_text", str(data)), data, {"items": applied_items})
        return count

    def preview_inventory_batch(self, data: dict[str, Any]) -> dict[str, Any]:
        items = data.get("items") or []
        preview_items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            command = self.command_to_event_data(item)
            preview_items.append(
                {
                    "command": command,
                    "service_data": self.preview_inventory_change(command),
                }
            )
        return {"items": preview_items, "writes_inventory": False}

    def preview_inventory_change(self, data: dict[str, Any]) -> dict[str, Any]:
        action = str(data.get("action", "")).strip().lower()
        if action == "delete":
            action = "remove"
        if (
            action == "consume"
            and data.get("amount") is None
            and data.get("percentage") is None
            and data.get("target_quantity") is None
            and data.get("quantity") is not None
        ):
            data = {**data, "amount": data.get("quantity")}
        service_data = self.service_data_for_action(action, data)
        try:
            self.validate_inventory_change(action, service_data)
            validation = "ok"
        except ValueError as err:
            validation = str(err)
        return {
            "action": action,
            "service_data": service_data,
            "validation": validation,
            "writes_inventory": False,
        }

    def apply_inventory_change(self, data: dict[str, Any]) -> dict[str, Any]:
        action = str(data.get("action", "")).strip().lower()
        if action == "delete":
            action = "remove"
        if (
            action == "consume"
            and data.get("amount") is None
            and data.get("percentage") is None
            and data.get("target_quantity") is None
            and data.get("quantity") is not None
        ):
            data = {**data, "amount": data.get("quantity")}
        service = {
            "add": "home_manager_agent/add_item",
            "update": "home_manager_agent/update_item",
            "move": "home_manager_agent/move_item",
            "consume": "home_manager_agent/consume_item",
            "remove": "home_manager_agent/remove_item",
        }[action]
        service_data = self.service_data_for_action(action, data)
        self.validate_inventory_change(action, service_data)
        self.call_service(service, **service_data)
        self.schedule_post_write_refresh()
        return service_data

    def validate_inventory_change(self, action: str, service_data: dict[str, Any]) -> None:
        if action == "add":
            return
        name = service_data.get("name")
        if not name:
            raise ValueError(f"{action} needs an item name.")
        if not self.find_exact_items(name):
            raise ValueError(f"I couldn't find {name} in your inventory.")

    def find_exact_items(self, name: str) -> list[dict[str, Any]]:
        self.invalidate_inventory_cache()
        wanted = self.normalize_inventory_name(name)
        return [
            item
            for item in self.query_items(name=name)
            if self.normalize_inventory_name(item.get("name", "")) == wanted
        ]

    def normalize_inventory_name(self, name: str) -> str:
        value = " ".join(str(name or "").strip().casefold().split())
        for article in ("the ", "a ", "an "):
            if value.startswith(article):
                return value[len(article) :]
        return value

    def format_change_result(self, action: str, service_data: dict[str, Any]) -> str:
        name = service_data.get("name", "item")
        if action == "add":
            return f"Done. I added {name}."
        if action == "remove":
            return f"Done. I removed {name}."
        if action == "move":
            return f"Done. I moved {name} to {service_data.get('location')}."
        if action == "consume":
            if service_data.get("percentage") is not None:
                return f"Done. I reduced {name} by {self.format_number(service_data['percentage'])} percent."
            if service_data.get("target_quantity") is not None:
                unit = service_data.get("unit")
                unit_text = f" {unit}" if unit else ""
                return f"Done. I set {name} to {self.format_number(service_data['target_quantity'])}{unit_text}."
            if service_data.get("amount") is not None:
                unit = service_data.get("unit")
                unit_text = f" {unit}" if unit else ""
                return f"Done. I reduced {name} by {self.format_number(service_data['amount'])}{unit_text}."
        if action == "update":
            return f"Done. I updated {name}."
        return f"Done. I completed the {action} request."

    def format_number(self, value: Any) -> str:
        try:
            return f"{float(value):g}"
        except (TypeError, ValueError):
            return str(value)

    def service_data_for_action(self, action: str, data: dict[str, Any]) -> dict[str, Any]:
        allowed_fields = {
            "add": {
                "name",
                "item_type",
                "category",
                "location",
                "quantity",
                "unit",
                "bought_on",
                "purchase_price",
                "purchase_store",
                "purchase_currency",
                "expiry_date",
                "low_stock_threshold",
                "notes",
                "tags",
            },
            "update": {
                "name",
                "item_type",
                "category",
                "location",
                "quantity",
                "unit",
                "bought_on",
                "purchase_price",
                "purchase_store",
                "purchase_currency",
                "expiry_date",
                "low_stock_threshold",
                "notes",
                "tags",
            },
            "move": {"name", "location"},
            "consume": {"name", "amount", "percentage", "target_quantity", "unit"},
            "remove": {"name"},
        }[action]
        return {
            key: value
            for key, value in data.items()
            if key in allowed_fields and value is not None
        }

    def schedule_post_write_refresh(self) -> None:
        """Let HA finish the service write before AppDaemon rereads MariaDB."""
        self.invalidate_inventory_cache()
        self.run_in(self.post_write_refresh, 2)

    def post_write_refresh(self, kwargs: dict[str, Any] | None = None) -> None:
        self.invalidate_inventory_cache()
        self.refresh_dashboard_sections(force=True)

    def parse_text_with_llm(self, text: str) -> dict[str, Any]:
        if not self.llm.get("api_key"):
            raise ValueError("LLM is not configured. Add llm.api_key to AppDaemon apps.yaml.")
        provider = self.llm.get("provider", "openai")
        if provider != "openai":
            raise ValueError(f"Unsupported LLM provider: {provider}")
        return self.call_openai_parser(text)

    def call_openai_parser(self, text: str) -> dict[str, Any]:
        url = self.llm.get("base_url", "https://api.openai.com/v1").rstrip("/") + "/responses"
        model = self.llm.get("model")
        if not model:
            raise ValueError("LLM model is missing in AppDaemon apps.yaml.")

        body = {
            "model": model,
            "input": [
                {
                    "role": "system",
                    "content": self.llm_system_prompt(),
                },
                {
                    "role": "user",
                    "content": f"Today is {date.today().isoformat()}.\nCommand: {text}",
                },
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "home_manager_command",
                    "strict": True,
                    "schema": self.llm_command_schema(),
                }
            },
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.llm['api_key']}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=int(self.llm.get("timeout", 30))) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", errors="replace")
            raise ValueError(f"LLM request failed: {err.code} {detail}") from err

        parsed_text = self.extract_response_text(payload)
        command = json.loads(parsed_text)
        self.validate_llm_command(command)
        return command

    def extract_response_text(self, payload: dict[str, Any]) -> str:
        if payload.get("output_text"):
            return payload["output_text"]
        for output in payload.get("output", []):
            for content in output.get("content", []):
                if content.get("type") in {"output_text", "text"} and content.get("text"):
                    return content["text"]
        raise ValueError("LLM response did not contain output text.")

    def validate_llm_command(self, command: dict[str, Any]) -> None:
        action = command.get("action")
        allowed_actions = {
            "add",
            "update",
            "move",
            "consume",
            "remove",
            "delete",
            "list",
            "check",
            "shopping_suggestions",
            "batch",
        }
        if action not in allowed_actions:
            raise ValueError(f"Unsupported action from LLM: {action}")
        if action == "batch":
            items = command.get("items") or []
            if not items:
                raise ValueError("Batch action requires at least one item command.")
            for item in items:
                self.validate_llm_command(item)
            return
        if action in {"add", "update", "move", "consume", "remove", "delete"} and not command.get("name"):
            raise ValueError(f"Action {action} requires an item name.")
        if action == "move" and not command.get("location"):
            raise ValueError("Move action requires a location.")
        if (
            action == "consume"
            and command.get("amount") is None
            and command.get("percentage") is None
            and command.get("target_quantity") is None
        ):
            command["amount"] = 1

    def llm_system_prompt(self) -> str:
        return (
            "You translate natural-language household inventory requests into one JSON command. "
            "Do not answer conversationally. Use only the schema. "
            "Locations can include fridge, freezer, pantry, basement, bathroom, laundry, "
            "kitchen, and medicine. Categories can include food, vegetables, fruits, "
            "leftovers, cleaning, home, medicine, soap, detergent, household, or general. "
            "For dates, output ISO YYYY-MM-DD. If a date is relative, resolve it using today's date. "
            "For left over or leftover food, set item_type to leftover, category to leftovers, "
            "and include the tag leftover. For questions about leftover food, use action=list "
            "with category leftovers or tag leftover. "
            "For reduce by percent requests, use action=consume and set percentage. "
            "For reduce to or set remaining requests, use action=consume and set target_quantity "
            "with unit when the user gives grams or kilograms. For reduce by a weight amount, "
            "use action=consume with amount and unit. "
            "Use action=list for questions about what is available. Use action=shopping_suggestions "
            "for what to buy. Use action=check for general status. Use action=remove for delete requests. "
            "If the user asks to add, update, move, consume, or remove multiple items in one request, "
            "use action=batch and put one command per item in items. "
            "Never invent missing item details. If the user did not provide category, location, quantity, "
            "unit, bought_on, purchase_price, purchase_store, purchase_currency, expiry_date, "
            "low_stock_threshold, notes, tags, item_type, amount, percentage, target_quantity, "
            "expires_within_days, or low_stock_only, output null "
            "for that field."
        )

    def llm_command_schema(self) -> dict[str, Any]:
        nullable_string = {"anyOf": [{"type": "string"}, {"type": "null"}]}
        nullable_number = {"anyOf": [{"type": "number"}, {"type": "null"}]}
        nullable_integer = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
        nullable_boolean = {"anyOf": [{"type": "boolean"}, {"type": "null"}]}
        item_command = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["add", "update", "move", "consume", "remove", "delete"],
                },
                "name": nullable_string,
                "item_type": nullable_string,
                "category": nullable_string,
                "location": nullable_string,
                "quantity": nullable_number,
                "unit": nullable_string,
                "bought_on": nullable_string,
                "purchase_price": nullable_number,
                "purchase_store": nullable_string,
                "purchase_currency": nullable_string,
                "expiry_date": nullable_string,
                "low_stock_threshold": nullable_number,
                "notes": nullable_string,
                "tags": {
                    "anyOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "null"},
                    ]
                },
                "amount": nullable_number,
                "percentage": nullable_number,
                "target_quantity": nullable_number,
                "expires_within_days": nullable_integer,
                "low_stock_only": nullable_boolean,
                "confidence": nullable_number,
                "explanation": nullable_string,
                "items": {"type": "null"},
            },
            "required": [
                "action",
                "name",
                "category",
                "item_type",
                "location",
                "quantity",
                "unit",
                "bought_on",
                "purchase_price",
                "purchase_store",
                "purchase_currency",
                "expiry_date",
                "low_stock_threshold",
                "notes",
                "tags",
                "amount",
                "percentage",
                "target_quantity",
                "expires_within_days",
                "low_stock_only",
                "confidence",
                "explanation",
                "items",
            ],
        }
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "add",
                        "update",
                        "move",
                        "consume",
                        "remove",
                        "delete",
                        "list",
                        "check",
                        "shopping_suggestions",
                        "batch",
                    ],
                },
                "name": nullable_string,
                "item_type": nullable_string,
                "category": nullable_string,
                "location": nullable_string,
                "quantity": nullable_number,
                "unit": nullable_string,
                "bought_on": nullable_string,
                "purchase_price": nullable_number,
                "purchase_store": nullable_string,
                "purchase_currency": nullable_string,
                "expiry_date": nullable_string,
                "low_stock_threshold": nullable_number,
                "notes": nullable_string,
                "tags": {
                    "anyOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "null"},
                    ]
                },
                "amount": nullable_number,
                "percentage": nullable_number,
                "target_quantity": nullable_number,
                "expires_within_days": nullable_integer,
                "low_stock_only": nullable_boolean,
                "confidence": nullable_number,
                "explanation": nullable_string,
                "confirmed": nullable_boolean,
                "items": {
                    "anyOf": [
                        {"type": "array", "items": item_command},
                        {"type": "null"},
                    ]
                },
            },
            "required": [
                "action",
                "name",
                "category",
                "item_type",
                "location",
                "quantity",
                "unit",
                "bought_on",
                "purchase_price",
                "purchase_store",
                "purchase_currency",
                "expiry_date",
                "low_stock_threshold",
                "notes",
                "tags",
                "amount",
                "percentage",
                "target_quantity",
                "expires_within_days",
                "low_stock_only",
                "confidence",
                "explanation",
                "confirmed",
                "items",
            ],
        }

    def low_stock_changed(
        self,
        entity: str,
        attribute: str,
        old: str,
        new: str,
        kwargs: dict[str, Any] | None = None,
    ) -> None:
        if self._to_int(new) > self._to_int(old):
            suggestions = self.get_shopping_suggestions()
            self.notify("Home manager low stock", self.format_shopping_suggestions(suggestions))

    def expiring_changed(
        self,
        entity: str,
        attribute: str,
        old: str,
        new: str,
        kwargs: dict[str, Any] | None = None,
    ) -> None:
        if self._to_int(new) > self._to_int(old):
            items = self.query_items(expires_within_days=self.warning_days)
            self.notify("Home manager expiry alert", self.format_item_list(items, {}))

    def get_inventory_summary(self) -> dict[str, Any]:
        today = date.today()
        warning_until = today + timedelta(days=self.warning_days)
        items = self.query_items()
        expired = [item for item in items if item.get("expiry_date") and item["expiry_date"] < today.isoformat()]
        expiring = [
            item
            for item in items
            if item.get("expiry_date") and today.isoformat() <= item["expiry_date"] <= warning_until.isoformat()
        ]
        low_stock = [
            item
            for item in items
            if item.get("low_stock_threshold") is not None
            and item.get("quantity") is not None
            and float(item["quantity"]) <= float(item["low_stock_threshold"])
        ]
        aged_produce = [
            item for item in items
            if self.is_produce_item(item) and self.item_age_days(item) is not None and self.item_age_days(item) >= 7
        ]
        old_leftovers = [
            item for item in items
            if self.is_leftover_item(item) and self.item_age_days(item) is not None and self.item_age_days(item) >= 2
        ]
        return {
            "total_items": len(items),
            "expired_count": len(expired),
            "expiring_soon_count": len(expiring),
            "low_stock_count": len(low_stock),
            "expired": expired,
            "expiring_soon": expiring,
            "low_stock": low_stock,
            "aged_produce": aged_produce,
            "old_leftovers": old_leftovers,
            "shopping_suggestions": self.get_shopping_suggestions(items),
        }

    def get_shopping_suggestions(
        self, items: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        items = items or self.query_items()
        today = date.today()
        warning_until = today + timedelta(days=self.warning_days)
        suggestions: dict[str, dict[str, Any]] = {}

        for item in items:
            reasons = []
            expiry = item.get("expiry_date")
            if expiry and expiry < today.isoformat():
                reasons.append("expired")
            elif expiry and today.isoformat() <= expiry <= warning_until.isoformat():
                reasons.append("expiring soon")
            if item.get("low_stock_threshold") is not None and item.get("quantity") is not None and float(item["quantity"]) <= float(
                item["low_stock_threshold"]
            ):
                reasons.append("low stock")

            if reasons:
                suggestions[item["name"].casefold()] = {
                    "name": item["name"],
                    "category": item.get("category"),
                    "location": item.get("location"),
                    "unit": item.get("unit"),
                    "reasons": reasons,
                }

        return sorted(suggestions.values(), key=lambda item: (item["category"], item["name"]))

    def query_items(
        self,
        *,
        category: str | None = None,
        location: str | None = None,
        name: str | None = None,
        tag: str | None = None,
        expires_within_days: int | None = None,
        low_stock_only: bool = False,
    ) -> list[dict[str, Any]]:
        rows = self.db_fetch_all(
            """
            SELECT item_id, name, item_type, category, location, quantity, unit, bought_on,
                   days_since_bought,
                   purchase_price, purchase_store, purchase_currency,
                   expiry_date, low_stock_threshold, notes, tags, updated_at
            FROM inventory_items
            ORDER BY category, name
            """
        ) if self.inventory_cache_expired() else None
        if rows is not None:
            self._inventory_cache = [self.normalize_row(row) for row in rows]
            self._inventory_cache_until = datetime.now() + timedelta(seconds=self.cache_seconds)
        items = list(self._inventory_cache or [])
        if name:
            wanted = name.casefold()
            items = [
                item
                for item in items
                if item.get("name") and wanted in item["name"].casefold()
            ]
        if category:
            items = [
                item
                for item in items
                if item.get("category") and item["category"].casefold() == category.casefold()
            ]
        if location:
            items = [
                item
                for item in items
                if item.get("location") and item["location"].casefold() == location.casefold()
            ]
        if tag:
            items = [item for item in items if tag.casefold() in [value.casefold() for value in item["tags"]]]
        if expires_within_days is not None:
            today = date.today().isoformat()
            warning_until = (date.today() + timedelta(days=int(expires_within_days))).isoformat()
            items = [
                item
                for item in items
                if item.get("expiry_date") and today <= item["expiry_date"] <= warning_until
            ]
        if low_stock_only:
            items = [
                item
                for item in items
                if item.get("low_stock_threshold") is not None
                and item.get("quantity") is not None
                and float(item["quantity"]) <= float(item["low_stock_threshold"])
            ]
        return items

    def inventory_cache_expired(self) -> bool:
        return (
            self._inventory_cache is None
            or self._inventory_cache_until is None
            or datetime.now() >= self._inventory_cache_until
        )

    def invalidate_inventory_cache(self) -> None:
        self._inventory_cache = None
        self._inventory_cache_until = None

    def refresh_dashboard_sections(self, force: bool = False) -> None:
        """Publish friendly section sensors for Bubble Card popups."""
        if not self.enable_dashboard_sensors:
            return

        now = datetime.now()
        if (
            not force
            and self._dashboard_last_refresh is not None
            and (now - self._dashboard_last_refresh).total_seconds()
            < self.dashboard_min_refresh_seconds
        ):
            return
        self._dashboard_last_refresh = now

        items = self.query_items()
        for section in self.dashboard_sections.values():
            categories = [value.casefold() for value in section.get("categories", [])]
            section_items = [
                item
                for item in items
                if not categories
                or (item.get("category") and item["category"].casefold() in categories)
            ]
            entity = section["entity"]
            name = section.get("name", entity)
            message = self.format_item_list(section_items, {})
            items_json = json.dumps(section_items, sort_keys=True)
            state = str(len(section_items))
            signature = {
                "state": state,
                "friendly_name": name,
                "items_json": items_json,
                "message": message,
                "icon": section.get("icon", "mdi:clipboard-list-outline"),
            }
            if self._dashboard_state_cache.get(entity) == signature:
                continue
            self._dashboard_state_cache[entity] = signature
            self.set_state(
                entity,
                state=state,
                attributes={
                    "friendly_name": name,
                    "items_json": items_json,
                    "message": message,
                    "icon": signature["icon"],
                    "updated_at": now.isoformat(timespec="seconds"),
                },
            )

    def db_fetch_all(self, query: str, params: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
        with pymysql.connect(
            host=self.database.get("host", "core-mariadb"),
            port=int(self.database.get("port", 3306)),
            user=self.database["username"],
            password=self.database["password"],
            database=self.database.get("name", "inventory_db"),
            charset="utf8mb4",
            cursorclass=DictCursor,
        ) as connection:
            with connection.cursor() as cursor:
                cursor.execute(query, params or ())
                return list(cursor.fetchall())

    def db_execute(self, query: str, params: tuple[Any, ...] | None = None) -> None:
        with pymysql.connect(
            host=self.database.get("host", "core-mariadb"),
            port=int(self.database.get("port", 3306)),
            user=self.database["username"],
            password=self.database["password"],
            database=self.database.get("name", "inventory_db"),
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
        ) as connection:
            with connection.cursor() as cursor:
                cursor.execute(query, params or ())
            connection.commit()

    def normalize_row(self, row: dict[str, Any]) -> dict[str, Any]:
        tags = row.get("tags")
        if isinstance(tags, str):
            tags = json.loads(tags) if tags else []
        return {
            **row,
            "bought_on": self.iso_value(row.get("bought_on")),
            "days_since_bought": row.get("days_since_bought"),
            "purchase_price": row.get("purchase_price"),
            "purchase_store": row.get("purchase_store"),
            "purchase_currency": row.get("purchase_currency"),
            "expiry_date": self.iso_value(row.get("expiry_date")),
            "updated_at": self.iso_value(row.get("updated_at")),
            "tags": tags or [],
        }

    def format_daily_message(self, summary: dict[str, Any]) -> str:
        parts = [
            f"{summary['total_items']} items tracked.",
            f"{summary['expired_count']} expired.",
            f"{summary['expiring_soon_count']} expiring within {self.warning_days} days.",
            f"{summary['low_stock_count']} low stock.",
        ]
        suggestions = summary.get("shopping_suggestions", [])
        if suggestions:
            parts.append("Buy soon: " + ", ".join(item["name"] for item in suggestions[:8]) + ".")
        if summary.get("aged_produce"):
            parts.append(
                "Produce older than one week: "
                + ", ".join(self.age_label(item) for item in summary["aged_produce"][:8])
                + "."
            )
        if summary.get("old_leftovers"):
            parts.append(
                "Leftovers older than two days: "
                + ", ".join(self.age_label(item) for item in summary["old_leftovers"][:8])
                + "."
            )
        return " ".join(parts)

    def format_item_list(self, items: list[dict[str, Any]], filters: dict[str, Any]) -> str:
        if not items:
            return "No matching items found."
        lines = []
        for index, item in enumerate(items[: self.max_items_in_message], start=1):
            quantity = self.format_quantity(item).capitalize()
            location = item.get("location") or "location not recorded"
            expiry = f", expires {item['expiry_date']}" if item.get("expiry_date") else ""
            bought_on = self.format_bought_on(item, include_unknown=bool(filters.get("name")))
            age = self.format_age(item)
            price = self.format_purchase_price(item, include_unknown=bool(filters.get("name")))
            lines.append(
                f"{index}. {item['name']}: {quantity} in {location}{bought_on}{age}{expiry}{price}."
            )
        if len(items) > self.max_items_in_message:
            lines.append(f"...and {len(items) - self.max_items_in_message} more.")
        return "\n".join(lines)

    def format_quantity(self, item: dict[str, Any]) -> str:
        quantity = item.get("quantity")
        unit = item.get("unit")
        if quantity is None and not unit:
            return "quantity not recorded"
        if quantity is None:
            return f"quantity not recorded {unit}".strip()
        return f"{float(quantity):g} {unit or 'unit not recorded'}"

    def format_bought_on(self, item: dict[str, Any], include_unknown: bool = False) -> str:
        bought_on = item.get("bought_on")
        if bought_on:
            return f", bought on {bought_on}"
        return ", purchase date not recorded" if include_unknown else ""

    def format_purchase_price(self, item: dict[str, Any], include_unknown: bool = False) -> str:
        price = item.get("purchase_price")
        if price is None:
            return ", price not recorded" if include_unknown else ""
        currency = item.get("purchase_currency") or ""
        store = item.get("purchase_store")
        store_text = f" at {store}" if store else ""
        return f", bought for {float(price):g} {currency}{store_text}".rstrip()

    def refresh_days_since_bought(self) -> None:
        self.db_execute(
            """
            UPDATE inventory_items
            SET days_since_bought = CASE
                WHEN bought_on IS NULL THEN NULL
                ELSE GREATEST(DATEDIFF(CURDATE(), bought_on), 0)
            END
            """
        )
        self.invalidate_inventory_cache()

    def item_age_days(self, item: dict[str, Any]) -> int | None:
        age = item.get("days_since_bought")
        if age is not None:
            return int(age)
        bought_on = item.get("bought_on")
        if not bought_on:
            return None
        return max(0, (date.today() - date.fromisoformat(str(bought_on))).days)

    def is_produce_item(self, item: dict[str, Any]) -> bool:
        values = [
            str(item.get("category") or "").casefold(),
            *[str(tag).casefold() for tag in item.get("tags") or []],
        ]
        return any(value in {"vegetable", "vegetables", "fruit", "fruits"} for value in values)

    def is_leftover_item(self, item: dict[str, Any]) -> bool:
        values = [
            str(item.get("name") or "").casefold(),
            str(item.get("item_type") or "").casefold(),
            str(item.get("category") or "").casefold(),
            *[str(tag).casefold() for tag in item.get("tags") or []],
        ]
        return any(value in {"leftover", "leftovers"} or value.startswith(("leftover ", "left over ")) for value in values)

    def age_label(self, item: dict[str, Any]) -> str:
        age = self.item_age_days(item)
        if age is None:
            return item["name"]
        return f"{item['name']} ({age} days)"

    def format_age(self, item: dict[str, Any]) -> str:
        age = self.item_age_days(item)
        if age is None:
            return ""
        if self.is_leftover_item(item) or self.is_produce_item(item):
            return f", {age} days old"
        return ""

    def format_shopping_suggestions(self, suggestions: list[dict[str, Any]]) -> str:
        if not suggestions:
            return "No shopping suggestions right now."
        return "\n".join(
            f"{item['name']} ({', '.join(item['reasons'])})"
            for item in suggestions[: self.max_items_in_message]
        )

    def notify(self, title: str, message: str, notify_service: str | list[str] | None = None) -> None:
        services = self.normalize_notify_services(notify_service) or self.notify_services
        if services:
            for service in services:
                service_path = service.replace(".", "/")
                self.call_service(service_path, title=title, message=message)
            return
        self.call_service("persistent_notification/create", title=title, message=message)

    def normalize_notify_services(self, value: Any) -> list[str]:
        if not value:
            return []
        if isinstance(value, str):
            return [value]
        return [str(service) for service in value if service]

    def as_bool(self, value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().casefold() in {"1", "true", "yes", "on"}
        return bool(value)

    def iso_value(self, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        return str(value)

    def _to_int(self, value: Any) -> int:
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 0
