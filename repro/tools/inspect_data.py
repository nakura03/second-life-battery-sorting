import sys
import pandas as pd
from openpyxl import load_workbook

for path in sys.argv[1:]:
    print("=" * 90)
    print(path)
    wb = load_workbook(path, read_only=True)
    print("sheets:", wb.sheetnames)
    for sh in wb.sheetnames[:3]:
        ws = wb[sh]
        print(f"\n-- sheet {sh!r}: dims={ws.calculate_dimension()}")
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            rows.append(row)
            if i >= 4:
                break
        for r in rows:
            print("   ", [str(c)[:22] if c is not None else "" for c in r][:26])
    wb.close()
