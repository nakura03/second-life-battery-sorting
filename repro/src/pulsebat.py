"""Loader for the real PulseBat turning-point feature workbooks.

Real data used here (MIT licence, github.com/terencetaothucb/
Pulse-Voltage-Response-Generation):

    LMO_10Ah_W_5000.xlsx   95 retired LMO pouch cells, SOH 0.52-0.95
    NMC_21Ah_W_5000.xlsx   52 retired NMC pouch cells, SOH 0.75-1.01
    LFP_35Ah_W_5000.xlsx   56 retired LFP prismatic cells, SOH 0.74-0.96
    NMC_2.1Ah_W_5000.xlsx  67 lab-aged NMC cylindrical cells

Each row is one (cell, SOC) sample at a 5 s pulse and 5-50 % SOC; columns
U1..U21 are the turning-point voltages of the 0.5C / 1C / 1.5C pulse pairs.

U-index convention (from the dataset's step_2 code):
    U1  OCV after 10 min rest
    U2  first sample of the 0.5C positive (charge) pulse
    U3  last  sample of the 0.5C positive pulse        (t = 5 s)
    U4  first sample of the following rest             (current removed)
    U5  last  sample of that rest                      (t = 5 + 75 s)
    U6..U9   same four points for the 0.5C negative pulse
    U10..U17 1C, U18..U25 1.5C, U26..U33 2C, U34..U41 2.5C
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import pulse

SYSTEMS = {
    "LMO10": dict(path="data/pulsebat/LMO_10Ah_W_5000.xlsx", mat="LMO", cn=10.0),
    "LMO25": dict(path="data/pulsebat/LMO_25Ah_W_5000.xlsx", mat="LMO", cn=25.0),
    "LMO26": dict(path="data/pulsebat/LMO_26Ah_W_5000.xlsx", mat="LMO", cn=26.0),
    "NMC21": dict(path="data/pulsebat/NMC_21Ah_W_5000.xlsx", mat="NMC", cn=21.0),
    "LFP35": dict(path="data/pulsebat/LFP_35Ah_W_5000.xlsx", mat="LFP", cn=35.0),
    "NMC2.1": dict(path="data/pulsebat/NMC_2.1Ah_W_5000.xlsx", mat="NMC", cn=2.1),
}


def load_system(key, sheet="SOC ALL"):
    """Load one workbook and derive the four reconstruction features."""
    meta = SYSTEMS[key]
    df = pd.read_excel(meta["path"], sheet_name=sheet)
    df = df.dropna(subset=["U1", "U2", "U3", "U4", "U5"]).reset_index(drop=True)

    cn = float(meta["cn"])
    n = len(df)
    theta = np.full((n, 5), np.nan)
    feats = np.full((n, 4), np.nan)
    direct = np.full((n, 4), np.nan)  # R0, R5s, and their two "reactive" terms

    for k in range(n):
        u1, u2, u3, u4, u5 = (float(df[f"U{i}"].iloc[k]) for i in (1, 2, 3, 4, 5))
        i_chg = 0.5 * cn
        th = pulse.invert_turnpoints(u1, u2, u3, u4, u5, i_chg,
                                     tau1=meta.get("tau1", 0.02),
                                     tau2=meta.get("tau2", 150.0))
        if th is None:
            continue
        theta[k] = th
        feats[k] = pulse.four_features(th)
        r0 = th[0]
        r5 = (u3 - u1) / i_chg
        rp = max(r5 - r0, 1e-9)
        direct[k] = [r0, r5, rp, rp / max(r0, 1e-9)]

    out = dict(
        key=key,
        mat=meta["mat"],
        cn=np.full(n, cn),
        cell=df["ID"].astype(str).to_numpy(),
        soc=df["SOC"].astype(float).to_numpy(),
        socr=(df["SOCR"] if "SOCR" in df.columns else
              df["SOE"] if "SOE" in df.columns else df["SOC"]).astype(float).to_numpy() * 100.0,
        soh=df["SOH"].astype(float).to_numpy(),
        z=feats,
        theta=theta,
        direct=direct,
        df=df,
    )
    return out


def summarise(d):
    soh = pd.Series(d["soh"]).groupby(d["cell"]).first()
    return dict(key=d["key"], cells=len(soh), samples=len(d["soh"]),
                soh_min=soh.min(), soh_med=soh.median(), soh_max=soh.max(),
                n_below_070=int((soh < 0.70).sum()), n_below_080=int((soh < 0.80).sum()))
