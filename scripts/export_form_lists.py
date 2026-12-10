"""Write the CSV attachments used by the field forms from the DDI store.

Usage: DDI_DATABASE_URL=... python scripts/export_form_lists.py forms/
Only pilot outlets go into the pre-order and log forms; the survey form uses
pilot and control outlets (pass --all).
"""
import sys
from pathlib import Path

from ddi.store import Store

out = Path(sys.argv[1] if len(sys.argv) > 1 else "forms")
everyone = "--all" in sys.argv
s = Store()
o = s.read("outlets")
if not everyone:
    o = o[o["group"] == "pilot"]
o.assign(name=o["outlet_code"], label=o["outlet_code"] + " (" + o["outlet_type"] + ")")[
    ["name", "label", "district_code"]].to_csv(out / "outlets.csv", index=False)
p = s.read("products")
p.assign(name=p["product_code"], label=p["name"])[["name", "label"]].to_csv(out / "products.csv", index=False)
print("wrote outlets.csv and products.csv to", out)
