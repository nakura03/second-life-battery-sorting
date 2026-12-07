"""Structural check of the four reconstructed features (used for the diagnosis)."""
import sys
import numpy as np

sys.path.insert(0, ".")
from repro.src import pulsebat, pulse

print("conditioning of the four features (standardised, per system)")
for key in ("LMO10", "NMC21", "LFP35", "NMC2.1"):
    d = pulsebat.load_system(key)
    z = d["z"]
    zs = (z - z.mean(0)) / z.std(0)
    sv = np.linalg.svd(zs, compute_uv=False)
    cond = sv[0] / sv[-1]
    var = sv ** 2 / (sv ** 2).sum()
    print(f"\n{key}: singular values {np.round(sv, 1)}")
    print(f"   condition number = {cond:,.1f}   variance share = {np.round(var*100, 2)} %")
    print("   correlation matrix:")
    c = np.corrcoef(z.T)
    for row in c:
        print("      " + "  ".join(f"{v:+.3f}" for v in row))

# analytic weights of R0 / R1 / R2 inside each feature, at the tau priors used
tau1, tau2 = 0.02, 150.0
for f in (100.0, 1.0):
    w = 2 * np.pi * f
    a = 1 / (1 + 1j * w * tau1)
    b = 1 / (1 + 1j * w * tau2)
    print(f"\nZ({f:g} Hz) = R0 + ({a.real:+.4f}{a.imag:+.4f}j)*R1 + "
          f"({b.real:+.6f}{b.imag:+.6f}j)*R2")
