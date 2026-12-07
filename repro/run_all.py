"""Run the reproduction from the repository root.

    python repro/run_all.py            # everything that the local data allows
    python repro/run_all.py L1         # only steps whose title contains "L1"
    python repro/run_all.py --list     # show the step list and exit

Steps that need inputs which are not in the repository (the thesis PDF, the
100 Hz raw workbooks) are skipped with a message instead of failing.  Core
steps only need `data/pulsebat/*.xlsx`, which are included.

Runtime: about 10-15 minutes on one core, dominated by the leave-one-battery-out
loops in L2 / L2b / L4 and the three diagonal panels in make_figures.py.
"""

from __future__ import annotations

import glob
import os
import subprocess
import sys
import time

PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PDF = os.path.join(ROOT, "paper.pdf")
RAW25 = [os.path.join(ROOT, "data", "raw", f"LMO25_{t}.xlsx")
         for t in ("B157_SOC5-70", "B61_SOC5-80", "B90_SOC5-85")]

# (title, script, [required paths], optional?)
STEPS = [
    ("paper text extraction (optional, needs the thesis PDF)",
     "repro/tools/pdftext.py", [PDF], True),
    ("paper text normalisation (optional)",
     "repro/tools/clean.py", [PDF], True),
    ("data EDA",
     "repro/src/eda.py", [], False),
    ("L1 PEIS reconstruction validation (synthetic ground truth)",
     "repro/exp_l1_peis.py", [], False),
    ("L2 Table 5.1 / SOC ablation / IDW on real PulseBat (28-col historical)",
     "repro/exp_l2_real.py", [], False),
    ("L2b thesis-strict 21-col Table 5.1 + OCV increment",
     "repro/exp_l2b_protocol_audit.py", [], False),
    ("L3 cross-capacity and four-bin SOC ablation (model-based)",
     "repro/exp_l3_synth.py", [], False),
    ("L4 real cross-capacity (10/25/26 Ah) + LOCO",
     "repro/exp_l4_real_cross_capacity.py", [], False),
    ("diagnostics: feature conditioning / conditioning number",
     "repro/diag5.py", [], False),
    ("figures fig1-fig6",
     "repro/make_figures.py", [], False),
    ("L5 SOC > 50 % real polarisation curves (needs 3 x 25 Ah raw workbooks)",
     "repro/exp_l5_soc_high.py", RAW25, True),
    ("fig7 real SOC curve (needs L5 output)",
     "repro/make_fig7.py", ["repro/out/l5_soc_high_real.json"], True),
    ("L7 digitise thesis Fig. 5.1(a) (needs the thesis PDF)",
     "repro/exp_l7_fig51_digitize.py", [PDF], True),
    ("L8 endpoint vs waveform-fit impedance, 25 Ah (needs raw workbooks)",
     "repro/exp_l8_two_paths.py", RAW25, True),
    ("L9 10 Ah paired SOH test (needs 10 Ah raw workbooks in data/raw/)",
     "repro/exp_l9_lmo10_paired.py", [], True),
]


def main() -> int:
    args = [a for a in sys.argv[1:] if a]
    if "--list" in args:
        for i, (title, script, req, opt) in enumerate(STEPS, 1):
            flag = "optional" if opt else "core"
            print(f"{i:2d}. [{flag:8s}] {title}\n            -> {script}")
        return 0

    only = args[0] if args and not args[0].startswith("-") else None
    started = time.time()
    ran = skipped = failed = 0
    os.makedirs(os.path.join(HERE, "out", "figures"), exist_ok=True)

    for title, script, required, optional in STEPS:
        if only and only.lower() not in title.lower():
            continue
        missing = [p for p in required if not os.path.exists(p)]
        if script.endswith("exp_l9_lmo10_paired.py") and not glob.glob(
                os.path.join(ROOT, "data", "raw", "*.xlsx")):
            missing.append(os.path.join(ROOT, "data", "raw", "<10 Ah raw workbook>.xlsx"))
        if missing:
            skipped += 1
            print(f"\n-- skip: {title}")
            print(f"   missing: {', '.join(os.path.relpath(m, ROOT) for m in missing)}")
            continue
        print("\n" + "=" * 78)
        print(">>>", title)
        print("=" * 78)
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        cmd = [PY, "-u", "-X", "utf8", script]
        if script.endswith("pdftext.py"):
            cmd += [PDF, os.path.join(HERE, "paper.txt")]
        elif script.endswith("clean.py"):
            cmd += [os.path.join(HERE, "paper.txt"), os.path.join(HERE, "paper_clean.txt")]
        r = subprocess.run(cmd, cwd=ROOT, env=env)
        if r.returncode != 0:
            failed += 1
            if optional:
                print(f"!! optional step failed: {title} (continuing)")
            else:
                print(f"!! core step failed: {title}")
                return 1
        else:
            ran += 1

    print(f"\nfinished in {time.time() - started:.0f}s — "
          f"{ran} run, {skipped} skipped, {failed} optional failure(s)")
    if skipped:
        print("see data/README.md for how to obtain the skipped inputs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
