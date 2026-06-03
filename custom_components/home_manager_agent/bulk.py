"""Authenticated Excel import/export views for Home Manager Agent."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView

from .const import DOMAIN
from .model import InventoryItem, normalize_key, parse_date

EXPORT_COLUMNS = [
    "operation",
    "name",
    "item_type",
    "category",
    "location",
    "quantity",
    "unit",
    "bought_on",
    "days_since_bought",
    "purchase_price",
    "purchase_store",
    "purchase_currency",
    "expiry_date",
    "low_stock_threshold",
    "notes",
    "tags",
    "item_id",
    "updated_at",
]


def register_bulk_views(hass) -> None:
    hass.http.register_view(BulkPageView)
    hass.http.register_view(BulkExportView)
    hass.http.register_view(BulkImportView)


class BulkPageView(HomeAssistantView):
    url = "/api/home_manager_agent/bulk"
    name = "api:home_manager_agent:bulk"
    requires_auth = True

    async def get(self, request):
        return web.Response(text=_bulk_page_html(), content_type="text/html")


class BulkExportView(HomeAssistantView):
    url = "/api/home_manager_agent/export.xlsx"
    name = "api:home_manager_agent:export"
    requires_auth = True

    async def get(self, request):
        manager = request.app["hass"].data[DOMAIN]
        content = await request.app["hass"].async_add_executor_job(
            workbook_bytes_from_items,
            manager.inventory.to_list(),
        )
        return web.Response(
            body=content,
            headers={
                "Content-Disposition": 'attachment; filename="home_manager_inventory.xlsx"'
            },
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


class BulkImportView(HomeAssistantView):
    url = "/api/home_manager_agent/import"
    name = "api:home_manager_agent:import"
    requires_auth = True

    async def post(self, request):
        manager = request.app["hass"].data[DOMAIN]
        reader = await request.multipart()
        file_bytes = None
        replace_all = False

        async for part in reader:
            if part.name == "replace_all":
                replace_all = (await part.text()).strip().lower() in {"1", "on", "true", "yes"}
            elif part.name == "file":
                file_bytes = await part.read(decode=False)

        if not file_bytes:
            return web.Response(text="No Excel file was uploaded.", status=400)

        rows = await request.app["hass"].async_add_executor_job(parse_workbook_rows, file_bytes)
        result = await apply_bulk_rows(manager, rows, replace_all=replace_all)
        return web.Response(text=_import_result_html(result), content_type="text/html")


async def apply_bulk_rows(manager, rows: list[dict[str, Any]], *, replace_all: bool) -> dict[str, int]:
    counts = {"added_or_updated": 0, "removed": 0, "skipped": 0}
    active_keys = set()

    for row in rows:
        operation = normalize_key(str(row.get("operation") or "add"))
        name = str(row.get("name") or "").strip()
        if not name:
            counts["skipped"] += 1
            continue
        if operation not in {"delete", "remove"}:
            active_keys.add(normalize_key(name))

    if replace_all:
        for item in list(manager.inventory.items):
            if item.key not in active_keys:
                try:
                    await manager.async_remove_item(item.name)
                    counts["removed"] += 1
                except KeyError:
                    counts["skipped"] += 1

    for row in rows:
        operation = normalize_key(str(row.get("operation") or "add"))
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        if operation in {"delete", "remove"}:
            try:
                await manager.async_remove_item(name)
                counts["removed"] += 1
            except KeyError:
                counts["skipped"] += 1
            continue
        item = InventoryItem.from_dict(row_to_item_data(row))
        await manager.async_add_item(item.to_dict())
        counts["added_or_updated"] += 1

    return counts


def workbook_bytes_from_items(items: list[dict[str, Any]]) -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    sheet.append(EXPORT_COLUMNS)
    for item in items:
        sheet.append([_export_cell(item, column) for column in EXPORT_COLUMNS])
    for column_cells in sheet.columns:
        max_length = max(len(str(cell.value or "")) for cell in column_cells)
        sheet.column_dimensions[column_cells[0].column_letter].width = min(max_length + 2, 32)
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def parse_workbook_rows(content: bytes) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(content), data_only=True)
    sheet = workbook.active
    headers = [normalize_key(str(cell.value or "")) for cell in next(sheet.iter_rows(max_row=1))]
    rows = []
    for cells in sheet.iter_rows(min_row=2):
        row = {}
        for header, cell in zip(headers, cells):
            if not header:
                continue
            row[header] = _import_cell(cell.value)
        if any(value not in (None, "") for value in row.values()):
            rows.append(row)
    return rows


def row_to_item_data(row: dict[str, Any]) -> dict[str, Any]:
    tags = row.get("tags")
    if isinstance(tags, str):
        tags = [value.strip() for value in tags.split(",") if value.strip()]
    return {
        "item_id": row.get("item_id") or None,
        "name": row["name"],
        "item_type": row.get("item_type") or None,
        "category": row.get("category") or None,
        "location": row.get("location") or None,
        "quantity": row.get("quantity"),
        "unit": row.get("unit") or None,
        "bought_on": _date_text(row.get("bought_on")),
        "days_since_bought": row.get("days_since_bought"),
        "purchase_price": row.get("purchase_price"),
        "purchase_store": row.get("purchase_store") or None,
        "purchase_currency": row.get("purchase_currency") or None,
        "expiry_date": _date_text(row.get("expiry_date")),
        "low_stock_threshold": row.get("low_stock_threshold"),
        "notes": row.get("notes") or "",
        "tags": tags or [],
        "updated_at": row.get("updated_at") or None,
    }


def _export_cell(item: dict[str, Any], column: str) -> Any:
    if column == "operation":
        return "add"
    if column == "tags":
        return ", ".join(item.get("tags") or [])
    return item.get(column)


def _import_cell(value: Any) -> Any:
    if value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    return value


def _date_text(value: Any) -> str | None:
    parsed = parse_date(value)
    return parsed.isoformat() if parsed else None


def _bulk_page_html() -> str:
    return """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Home Manager Bulk Inventory</title>
  <style>
    body { font-family: system-ui, sans-serif; margin: 2rem; line-height: 1.4; max-width: 760px; }
    .panel { border: 1px solid #d6d6d6; border-radius: 8px; padding: 1rem; margin: 1rem 0; }
    button, .button { background: #0b7fab; border: 0; border-radius: 6px; color: white; cursor: pointer;
      display: inline-block; font-size: 1rem; padding: .65rem .9rem; text-decoration: none; }
    input[type=file] { display: block; margin: .7rem 0; }
    label { display: block; margin: .7rem 0; }
    code { background: #eee; border-radius: 4px; padding: .1rem .25rem; }
  </style>
</head>
<body>
  <h1>Home Manager Bulk Inventory</h1>
  <div class="panel">
    <h2>Download database</h2>
    <p>Download the current MariaDB inventory as an Excel file.</p>
    <a class="button" href="/api/home_manager_agent/export.xlsx">Download Excel</a>
  </div>
  <div class="panel">
    <h2>Upload edited Excel</h2>
    <form action="/api/home_manager_agent/import" method="post" enctype="multipart/form-data">
      <input type="file" name="file" accept=".xlsx" required>
      <label><input type="checkbox" name="replace_all"> Replace database with this sheet</label>
      <p>Use <code>operation</code> values: <code>add</code>, <code>update</code>, <code>remove</code>, or <code>delete</code>.</p>
      <button type="submit">Upload Excel</button>
    </form>
  </div>
</body>
</html>"""


def _import_result_html(result: dict[str, int]) -> str:
    return f"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>Home Manager Import</title></head>
<body style="font-family: system-ui, sans-serif; margin: 2rem;">
  <h1>Import complete</h1>
  <p>Added or updated: {result['added_or_updated']}</p>
  <p>Removed: {result['removed']}</p>
  <p>Skipped: {result['skipped']}</p>
  <p><a href="/api/home_manager_agent/bulk">Back to bulk inventory</a></p>
</body>
</html>"""
