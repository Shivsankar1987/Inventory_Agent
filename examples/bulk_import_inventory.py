"""Bulk import Home Manager inventory rows from CSV or XLSX.

This script does not write to MariaDB directly. It calls Home Assistant services,
so the same validation and save logic is used as normal UI/Alexa commands.

Usage:
  python examples/bulk_import_inventory.py inventory.xlsx --ha-url http://homeassistant.local:8123 --token YOUR_LONG_LIVED_TOKEN
  python examples/bulk_import_inventory.py inventory.csv --ha-url http://homeassistant.local:8123 --token YOUR_LONG_LIVED_TOKEN
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request


FIELDS = [
    "operation",
    "item_id",
    "item_key",
    "name",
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
    "amount",
    "updated_at",
]

SERVICE_BY_OPERATION = {
    "add": "add_item",
    "update": "update_item",
    "delete": "remove_item",
    "remove": "remove_item",
    "move": "move_item",
    "consume": "consume_item",
}

FIELDS_BY_OPERATION = {
    "add": {
        "name",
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
    "delete": {"name"},
    "remove": {"name"},
    "move": {"name", "location"},
    "consume": {"name", "amount"},
}

NUMBER_FIELDS = {"quantity", "purchase_price", "low_stock_threshold", "amount"}


def load_rows(path: Path) -> list[dict[str, str]]:
    if path.suffix.casefold() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as file:
            return [normalize_row(row) for row in csv.DictReader(file)]
    if path.suffix.casefold() == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as err:
            raise SystemExit("Install openpyxl or export the Excel file as CSV.") from err
        workbook = load_workbook(path, data_only=True, read_only=True)
        sheet = workbook.active
        headers = [str(cell.value or "").strip() for cell in next(sheet.iter_rows(max_row=1))]
        rows = []
        for row in sheet.iter_rows(min_row=2):
            values = {
                headers[index]: "" if cell.value is None else str(cell.value).strip()
                for index, cell in enumerate(row)
                if index < len(headers)
            }
            rows.append(normalize_row(values))
        return rows
    raise SystemExit("Use a .csv or .xlsx file.")


def normalize_row(row: dict[str, str]) -> dict[str, str]:
    return {field: str(row.get(field, "") or "").strip() for field in FIELDS}


def service_payload(row: dict[str, str]) -> tuple[str, dict]:
    operation = (row.get("operation") or "add").strip().casefold()
    if operation not in SERVICE_BY_OPERATION:
        raise ValueError(f"Unsupported operation: {operation}")
    if not row.get("name"):
        raise ValueError("Missing required field: name")

    service = SERVICE_BY_OPERATION[operation]
    allowed = FIELDS_BY_OPERATION[operation]
    required = {
        "move": {"name", "location"},
        "consume": {"name", "amount"},
    }.get(operation, {"name"})
    missing = [field for field in sorted(required) if not row.get(field)]
    if missing:
        raise ValueError(f"Missing required field(s) for {operation}: {', '.join(missing)}")

    payload = {}
    for field in allowed:
        value = row.get(field)
        if value in (None, ""):
            continue
        if field in NUMBER_FIELDS:
            payload[field] = float(value)
        elif field == "tags":
            payload[field] = [tag.strip() for tag in value.split(",") if tag.strip()]
        else:
            payload[field] = value
    return service, payload


def call_service(ha_url: str, token: str, service: str, payload: dict, dry_run: bool) -> None:
    url = f"{ha_url.rstrip('/')}/api/services/home_manager_agent/{service}"
    if dry_run:
        print(f"DRY RUN {service}: {json.dumps(payload, sort_keys=True)}")
        return

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read()
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Home Assistant returned {err.code}: {detail}") from err


def call_service_response(ha_url: str, token: str, service: str, payload: dict) -> dict:
    url = f"{ha_url.rstrip('/')}/api/services/home_manager_agent/{service}?return_response"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Home Assistant returned {err.code}: {detail}") from err
    return extract_service_response(data)


def extract_service_response(data):
    if isinstance(data, dict):
        if "service_response" in data:
            return data["service_response"] or {}
        if "items" in data:
            return data
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and "response" in item:
                return item["response"] or {}
            if isinstance(item, dict) and "service_response" in item:
                return item["service_response"] or {}
    return {}


def existing_inventory_names(ha_url: str, token: str) -> set[str]:
    response = call_service_response(ha_url, token, "list_items", {})
    return {
        str(item.get("name", "")).strip().casefold()
        for item in response.get("items", [])
        if item.get("name")
    }


def active_import_names(rows: list[dict[str, str]]) -> set[str]:
    names = set()
    for row in rows:
        operation = (row.get("operation") or "add").strip().casefold()
        if operation in {"add", "update"} and row.get("name"):
            names.add(row["name"].strip().casefold())
    return names


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("file", help="CSV or XLSX inventory file")
    parser.add_argument("--ha-url", default="http://homeassistant.local:8123")
    parser.add_argument("--token", help="Home Assistant long-lived access token")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--replace-all",
        action="store_true",
        help="Make Home Manager match the Excel file: remove existing items that are not present as add/update rows.",
    )
    args = parser.parse_args()

    if not args.dry_run and not args.token:
        parser.error("--token is required unless --dry-run is used")

    rows = load_rows(Path(args.file))

    if args.replace_all:
        imported_names = active_import_names(rows)
        if args.dry_run and not args.token:
            print("DRY RUN replace-all: token not supplied, so existing HA rows cannot be checked.")
        else:
            for name in sorted(existing_inventory_names(args.ha_url, args.token or "") - imported_names):
                call_service(args.ha_url, args.token or "", "remove_item", {"name": name}, args.dry_run)
                print(f"Replace-all: remove_item {name} OK")

    for index, row in enumerate(rows, start=2):
        if not any(row.values()):
            continue
        try:
            service, payload = service_payload(row)
            call_service(args.ha_url, args.token or "", service, payload, args.dry_run)
            print(f"Row {index}: {service} OK")
        except Exception as err:
            print(f"Row {index}: ERROR {err}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
