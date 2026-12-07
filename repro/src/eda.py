"""EDA for the PulseBat processed turning-point features."""
import sys
import numpy as np
import pandas as pd

FILES = {
    "LMO10": ("data/pulsebat/LMO_10Ah_W_5000.xlsx", 10.0, "LMO"),
    "NMC21": ("data/pulsebat/NMC_21Ah_W_5000.xlsx", 21.0, "NMC"),
    "LFP35": ("data/pulsebat/LFP_35Ah_W_5000.xlsx", 35.0, "LFP"),
    "NMC2.1": ("data/pulsebat/NMC_2.1Ah_W_5000.xlsx", 2.1, "NMC"),
}

US = [f"U{i}" for i in range(1, 42)]

for key, (path, qn, mat) in FILES.items():
    df = pd.read_excel(path, sheet_name="SOC ALL")
    print("=" * 100)
    print(f"{key}: rows={len(df)}  cols={len(df.columns)}")
    print("  columns:", list(df.columns))
    have_u = [c for c in US if c in df.columns]
    print(f"  U columns present: U1..U{have_u.__len__()}")
    print("  cells:", df["ID"].nunique(), " Qn unique:", sorted(df["Qn"].dropna().unique()))
    print("  Pt values:", sorted(df["Pt"].dropna().unique()))
    print("  SOC values:", sorted(df["SOC"].dropna().unique()))
    soh = df.groupby("ID")["SOH"].first()
    print(f"  SOH: n={len(soh)} min={soh.min():.4f} p25={soh.quantile(.25):.4f} "
          f"median={soh.median():.4f} p75={soh.quantile(.75):.4f} max={soh.max():.4f}")
    print("  SOH<0.7:", int((soh < 0.7).sum()), " SOH<0.8:", int((soh < 0.8).sum()),
          " SOH>1.0:", int((soh > 1.0).sum()))
    print("  samples per cell:", df.groupby("ID").size().describe()[["min", "50%", "max"]].to_dict())
    print("  NaN in U1..U21:", df[have_u[:21]].isna().sum().sum())
