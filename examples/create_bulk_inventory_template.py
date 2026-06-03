"""Create an XLSX template for Home Manager bulk imports."""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation


OUTPUT = Path(__file__).with_name("bulk_inventory_template.xlsx")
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


def main() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    sheet.append(HEADERS)
    examples = [
        ["add", "", "", "Milk", "food", "fridge", 2, "liters", "2026-05-22", 2.49, "Lidl", "EUR", "2026-05-28", 1, "Fresh milk", "dairy,weekly", "", ""],
        ["add", "", "", "Butter", "food", "fridge", 500, "grams", "2026-05-22", 3.99, "Lidl", "EUR", "2026-07-01", "", "", "", "", ""],
        ["delete", "", "", "Tomatoes", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
    ]
    for row in examples:
        sheet.append(row)

    header_fill = PatternFill("solid", fgColor="D9EAF7")
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill

    widths = {
        "A": 13,
        "B": 18,
        "C": 18,
        "D": 24,
        "E": 16,
        "F": 18,
        "G": 12,
        "H": 12,
        "I": 14,
        "J": 15,
        "K": 18,
        "L": 14,
        "M": 14,
        "N": 18,
        "O": 28,
        "P": 22,
        "Q": 10,
        "R": 20,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width

    operation_validation = DataValidation(type="list", formula1=f'"{OPERATIONS}"')
    location_validation = DataValidation(type="list", formula1=f'"{LOCATIONS}"')
    sheet.add_data_validation(operation_validation)
    sheet.add_data_validation(location_validation)
    operation_validation.add("A2:A500")
    location_validation.add("F2:F500")
    sheet.freeze_panes = "A2"

    workbook.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()
