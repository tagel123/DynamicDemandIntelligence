"""Flatten a KoboToolbox/ODK XLSX export with a repeat group into one CSV for `ddi load`.

Usage: python scripts/flatten_kobo.py export.xlsx products out.csv
The main sheet carries outlet, date or week; the repeat sheet ("products")
carries one row per product. Rows are joined on _index = _parent_index and
group prefixes such as "products/" are removed from column names.
"""
import sys

import pandas as pd

path, repeat, out = sys.argv[1:4]
sheets = pd.read_excel(path, sheet_name=None, dtype=str)
main = next(iter(sheets.values()))
rep = sheets[repeat]
rep.columns = [c.split("/")[-1] for c in rep.columns]
main.columns = [c.split("/")[-1] for c in main.columns]
flat = rep.merge(main, left_on="_parent_index", right_on="_index", suffixes=("", "_main"))
flat.to_csv(out, index=False)
print(f"{len(flat)} rows written to {out}")
