"""Export Home Manager inventory from Home Assistant to XLSX or CSV.

The export calls the Home Assistant `home_manager_agent.list_items` service.
It does not connect to MariaDB directly.

Usage:
  python examples/bulk_export_inventory.py inventory_export.xlsx --ha-url http://homeassistant.local:8123 --token YOUR_LONG_LIVED_TOKEN
  python examples/bulk_export_inventory.py inventory_export.csv --ha-url http://homeassistant.local:8123 --token YOUR_LONG_LIVED_TOKEN
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import urllib.error
import urllib.request


HEADERS = [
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

LOCATIONS = "fridge,freezer,pantry,basement,bathroom,laundry,kitchen,medicine"
OPERATIONS = "add,update,delete,remove,move,consume"


def call_list_items(ha_url: str, token: str) -> list[dict]:
    url = f"{ha_url.rstrip('/')}/api/services/home_manager_agent/list_items?return_response"
    request = urllib.request.Request(
        url,
        data=b"{}",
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

    service_response = extract_service_response(data)
    return list(service_response.get("items", []))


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


def item_to_row(item: dict) -> dict[str, str]:
    tags = item.get("tags") or []
    if isinstance(tags, list):
        tags = ",".join(str(tag) for tag in tags)
    return {
        "operation": "add",
        "item_id": item.get("item_id") or "",
        "item_key": item.get("item_key") or "",
        "name": item.get("name") or "",
        "category": item.get("category") or "",
        "location": item.get("location") or "",
        "quantity": "" if item.get("quantity") is None else item.get("quantity"),
        "unit": item.get("unit") or "",
        "bought_on": item.get("bought_on") or "",
        "purchase_price": "" if item.get("purchase_price") is None else item.get("purchase_price"),
        "purchase_store": item.get("purchase_store") or "",
        "purchase_currency": item.get("purchase_currency") or "",
        "expiry_date": item.get("expiry_date") or "",
        "low_stock_threshold": "" if item.get("low_stock_threshold") is None else item.get("low_stock_threshold"),
        "notes": item.get("notes") or "",
        "tags": tags or "",
        "amount": "",
        "updated_at": item.get("updated_at") or "",
    }


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(path: Path, rows: list[dict[str, str]]) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.worksheet.datavalidation import DataValidation
    except ImportError as err:
        raise SystemExit("Install openpyxl or export to CSV instead.") from err

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    sheet.append(HEADERS)
    for row in rows:
        sheet.append([row.get(header, "") for header in HEADERS])

    header_fill = PatternFill("solid", fgColor="D9EAF7")
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill

    for column_cells in sheet.columns:
        letter = column_cells[0].column_letter
        max_len = max(len(str(cell.value or "")) for cell in column_cells)
        sheet.column_dimensions[letter].width = min(max(max_len + 2, 12), 32)

    operation_validation = DataValidation(type="list", formula1=f'"{OPERATIONS}"')
    location_validation = DataValidation(type="list", formula1=f'"{LOCATIONS}"')
    sheet.add_data_validation(operation_validation)
    sheet.add_data_validation(location_validation)
    operation_validation.add("A2:A1000")
    location_validation.add("F2:F1000")
    sheet.freeze_panes = "A2"
    workbook.save(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", help="Output .xlsx or .csv file")
    parser.add_argument("--ha-url", default="http://homeassistant.local:8123")
    parser.add_argument("--token", required=True, help="Home Assistant long-lived access token")
    args = parser.parse_args()

    path = Path(args.output)
    rows = [item_to_row(item) for item in call_list_items(args.ha_url, args.token)]
    if path.suffix.casefold() == ".csv":
        write_csv(path, rows)
    elif path.suffix.casefold() == ".xlsx":
        write_xlsx(path, rows)
    else:
        raise SystemExit("Output must be .xlsx or .csv")
    print(f"Exported {len(rows)} rows to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
