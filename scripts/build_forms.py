"""Build the field forms as XLSForms for KoboToolbox / ODK Central.

Usage: python scripts/build_forms.py forms/

Districts, outlets and products are read from CSV attachments
(districts.csv, outlets.csv, products.csv) so lists can change without editing
the form. Export them with: python scripts/export_form_lists.py
Field names match the data contracts in ddi/contracts.py, so form exports load
with `ddi load` after renaming nothing.

Labels are English. Amharic or regional-language labels (requirement NFR8) are
added as `label::Amharic (am)` columns by EABC staff during UAT.
"""
import sys
from pathlib import Path

from openpyxl import Workbook

SETTINGS = ["form_title", "form_id", "version", "default_language"]


def write(path: Path, title: str, form_id: str, survey: list[list], choices: list[list]):
    wb = Workbook()
    ws = wb.active
    ws.title = "survey"
    ws.append(["type", "name", "label", "required", "constraint", "constraint_message", "relevant", "calculation", "hint", "appearance"])
    for row in survey:
        ws.append(row + [""] * (10 - len(row)))
    ch = wb.create_sheet("choices")
    ch.append(["list_name", "name", "label"])
    for row in choices:
        ch.append(row)
    st = wb.create_sheet("settings")
    st.append(SETTINGS)
    st.append([title, form_id, "2027010101", "English (en)"])
    wb.save(path)


COMMON_HEAD = [
    ["start", "start"], ["end", "end"], ["deviceid", "deviceid"],
    ["select_one_from_file outlets.csv", "outlet_code", "Outlet", "yes", "", "", "", "", "Your branch, union or cooperative store", "minimal"],
    ["calculate", "district_code", "", "", "", "", "", "pulldata('outlets', 'district_code', 'name', ${outlet_code})"],
]

CHANNEL = [["channel", "form", "Entered on this form"], ["channel", "phone", "Taken by phone"], ["channel", "paper", "Copied from a paper form"]]


def preorder():
    survey = COMMON_HEAD + [
        ["calculate", "record_id", "", "", "", "", "", "concat('PO-', ${deviceid}, '-', once(format-date-time(now(), '%Y%m%d%H%M%S')))"],
        ["date", "date", "Date of the pre-order", "yes", ". <= today()", "Date cannot be in the future"],
        ["select_one buyer_type", "buyer_type", "Who is ordering?", "yes"],
        ["text", "buyer_name", "Name of cooperative or buyer", "yes"],
        ["select_one_from_file products.csv", "product_code", "Fertiliser product", "yes"],
        ["decimal", "qty", "Quantity in quintals (1 quintal = 100 kg)", "yes", ". > 0 and . <= 2000",
         "Must be more than 0 and at most 2000 quintals. Larger orders: split them or call the DDI team."],
        ["integer", "intended_week", "In which week after planting starts will they collect? (0 = before planting)", "no", ". >= 0 and . <= 8"],
        ["select_one channel", "channel", "How was this order received?", "yes"],
        ["text", "captured_by", "Your name", "yes"],
        ["select_one yes_no", "consent", "Did the buyer agree that EABC may store a phone number to confirm this order?", "yes"],
        ["text", "contact_phone", "Buyer phone number", "no", "regex(., '^(\\+251|0)[79][0-9]{8}$')",
         "Ethiopian mobile number, e.g. 0911234567", "${consent} = 'true'"],
    ]
    choices = [["buyer_type", "primary_cooperative", "Primary cooperative"], ["buyer_type", "union", "Cooperative union"],
               ["buyer_type", "commercial_farm", "Commercial farm"], ["buyer_type", "other", "Other"],
               *CHANNEL, ["yes_no", "true", "Yes"], ["yes_no", "false", "No"]]
    return survey, choices


def stock_log():
    survey = COMMON_HEAD + [
        ["date", "date", "Date", "yes", ". <= today()", "Date cannot be in the future"],
        ["begin_repeat", "products", "Product"],
        ["select_one_from_file products.csv", "product_code", "Product", "yes"],
        ["decimal", "sales_qty", "Quintals sold today", "yes", ". >= 0"],
        ["decimal", "on_hand_qty", "Quintals in stock at closing", "yes", ". >= 0"],
        ["select_one yes_no", "stockout", "Did any buyer leave without fertiliser because you had none?", "yes"],
        ["end_repeat", "products"],
        ["calculate", "source", "", "", "", "", "", "'log'"],
    ]
    return survey, [["yes_no", "true", "Yes"], ["yes_no", "false", "No"]]


def control_survey():
    survey = COMMON_HEAD + [
        ["integer", "week", "Planting week number", "yes", ". >= 1 and . <= 12"],
        ["begin_repeat", "products", "Product"],
        ["select_one_from_file products.csv", "product_code", "Product", "yes"],
        ["select_one band", "stock_band", "How much stock do you have today?", "yes"],
        ["integer", "days_out", "In the last 7 days, on how many days did you have none?", "yes", ". >= 0 and . <= 7"],
        ["end_repeat", "products"],
        ["text", "reported_by", "Surveyor name", "yes"],
    ]
    choices = [["band", "none", "None"], ["band", "some", "Some, but not enough for the week"], ["band", "enough", "Enough for the week"]]
    return survey, choices


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "forms")
    out.mkdir(parents=True, exist_ok=True)
    write(out / "ddi_preorder.xlsx", "DDI pre-order", "ddi_preorder", *preorder())
    write(out / "ddi_stock_log.xlsx", "DDI daily stock log", "ddi_stock_log", *stock_log())
    write(out / "ddi_stock_survey.xlsx", "DDI weekly stock survey (pilot and control)", "ddi_stock_survey", *control_survey())
    print("forms written to", out)
