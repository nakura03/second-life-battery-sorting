"""Physics-based generator of PulseBat-like pulse data.

The public PulseBat release that is reachable from this machine publishes only
turning points (U1..U41); the 100 Hz transient and the 25 Ah / 26 Ah LMO
workbooks sit on a host that this network blocks.  Two things are therefore
needed:

  * a way to exercise the *full* PEIS chain of Section 3.3 (100 Hz transient ->
    nonlinear least squares -> Z(100 Hz), Z(1 Hz)), and to measure how much is
    lost when only turning points are available;
  * a dataset in which nominal capacity and SOC are covariates that can be
    manipulated, which the cross-capacity experiment (Section 5.2) and the
    SOC-ablation experiment (Section 5.3) require.

Cells are generated from the *same* second-order RC model the thesis fits, with
the two physical priors the thesis asserts:

  1. impedance grows with degradation (loss of lithium inventory / active
     material loss);
  2. polarization impedance is U-shaped in SOC (graphite staging / lattice
     stress), so the *apparent* impedance at extreme SOC is inflated by a
     reversible factor that is not aging.

Absolute resistance is inversely proportional to nominal capacity, which is the
first-principles argument behind the capacity-normalisation equation (3.4).
"""

from __future__ import annotations

import numpy as np

C_REF = 21.0  # reference capacity for the resistance model

MATERIALS = {
    # r0/r1/r2 = (value at SOH 1.0, growth coefficient)
    "LMO": dict(r0=(2.6e-3, 5.0e-3), r1=(2.4e-3, 3.4e-3), r2=(1.4e-2, 2.2e-2),
                r2_pow=2.0, tau1=0.35, tau2=110.0, soh_range=(0.50, 0.95)),
    "NMC": dict(r0=(2.2e-3, 4.2e-3), r1=(2.0e-3, 3.0e-3), r2=(1.1e-2, 1.6e-2),
                r2_pow=1.0, tau1=0.30, tau2=130.0, soh_range=(0.74, 1.01)),
    "LFP": dict(r0=(3.4e-3, 7.5e-3), r1=(3.0e-3, 4.6e-3), r2=(2.1e-2, 4.6e-2),
                r2_pow=3.0, tau1=0.45, tau2=90.0, soh_range=(0.74, 0.96)),
}


def u_shape(soc, depth=0.55):
    """Reversible polarization inflation at extreme SOC (the U-shaped drift)."""
    return 1.0 + depth * ((np.asarray(soc, dtype=float) - 50.0) / 45.0) ** 2


def cell_params(mat, soh, cn, soc, cell_bias=None):
    """RC parameters of one cell at one SOC: [R0, R1, C1, R2, C2]."""
    m = MATERIALS[mat]
    d = 1.0 - soh
    scale = C_REF / cn  # parallel-branch argument of Section 3.4

    r0 = (m["r0"][0] + m["r0"][1] * d) * scale
    r1 = (m["r1"][0] + m["r1"][1] * d) * scale
    r2 = (m["r2"][0] + m["r2"][1] * d ** m["r2_pow"]) * scale

    if cell_bias is not None:
        r0 *= cell_bias[0]
        r1 *= cell_bias[1]
        r2 *= cell_bias[2]

    g = u_shape(soc)
    r1 = r1 * g
    r2 = r2 * g
    return np.array([r0, r1, m["tau1"] / r1, r2, m["tau2"] / r2])


def soh_draw(n, mat, rng, long_tail=True, tail_frac=0.28, tail_shrink=0.20):
    """Draw SOH labels, optionally with a long tail toward deeply aged cells."""
    lo, hi = MATERIALS[mat]["soh_range"]
    n_tail = int(round(n * tail_frac)) if long_tail else 0
    n_body = n - n_tail
    body = rng.uniform(lo + (hi - lo) * 0.55, hi, size=n_body)
    if n_tail:
        centre = lo + (hi - lo) * 0.12
        tail = np.clip(rng.normal(centre, (hi - lo) * tail_shrink, size=n_tail), lo, hi)
        soh = np.concatenate([body, tail])
    else:
        soh = body
    rng.shuffle(soh)
    return soh


def simulate_pulse(mat, soh, cn, soc, rng, current_c=0.5, pulse_s=5.0, rest_s=75.0,
                   fs=100.0, noise_v=2.0e-4, cell_bias=None, u0=3.7):
    """One 100 Hz charge-pulse trace.  Returns (t, v, theta_true).

    The record starts with one sample *before* the current step edge, which is
    the steady-state OCV, mirroring PulseBat's U1 ("OCV after 10 min rest").
    """
    r0, r1, c1, r2, c2 = cell_params(mat, soh, cn, soc, cell_bias)
    i_abs = current_c * cn                       # magnitude of the charge current
    tau1, tau2 = r1 * c1, r2 * c2
    dt = 1.0 / fs

    t = np.arange(0.0, pulse_s, dt)
    s = np.arange(0.0, rest_s + 1e-9, dt)

    v_pulse = u0 + i_abs * (r0
                            + r1 * (1.0 - np.exp(-t / tau1))
                            + r2 * (1.0 - np.exp(-t / tau2)))
    a1 = 1.0 - np.exp(-pulse_s / tau1)
    a2 = 1.0 - np.exp(-pulse_s / tau2)
    v_rest = u0 + i_abs * (r1 * a1 * np.exp(-s / tau1)
                           + r2 * a2 * np.exp(-s / tau2))

    v_pulse = v_pulse + rng.normal(0.0, noise_v, size=v_pulse.shape)
    v_rest = v_rest + rng.normal(0.0, noise_v, size=v_rest.shape)

    t_out = np.concatenate([[-dt], t, pulse_s + s])
    v_out = np.concatenate([[u0], v_pulse, v_rest])
    return t_out, v_out, np.array([r0, r1, c1, r2, c2])


def turning_points_from_trace(t, v, pulse_s=5.0):
    """(U_ocv, U_on, U_off, U_after, U_rest), as PulseBat's U1,U2,U3,U4,U5."""
    dt = t[1] - t[0]
    n_pulse = int(round(pulse_s / dt))          # samples at t = 0 .. pulse_s-dt
    i_end = n_pulse                             # index of the last on-pulse sample
    return (float(v[0]),                        # OCV before the step
            float(v[1]),                        # first sample with current on
            float(v[i_end]),                    # last sample with current on
            float(v[i_end + 1]),                # first sample after removal
            float(v[-1]))                       # end of the rest


def build_dataset(mat, n_cells, capacities, socs, rng, long_tail=True, tail_frac=0.28,
                  fs=100.0, current_c=0.5, keep_traces=True):
    """Pulse samples for one material system.

    Returns dict(rows=[dict(cell, cn, soc, soh, theta, t, v, i_abs)], ...).
    """
    soh_per_cell = soh_draw(n_cells, mat, rng, long_tail=long_tail, tail_frac=tail_frac)
    rows = []
    for ci in range(n_cells):
        cn = float(capacities[ci % len(capacities)])
        soh = float(soh_per_cell[ci])
        bias = (rng.lognormal(0, 0.10), rng.lognormal(0, 0.12), rng.lognormal(0, 0.15))
        for soc in socs:
            t, v, theta = simulate_pulse(mat, soh, cn, soc, rng, current_c=current_c,
                                         fs=fs, cell_bias=bias)
            rows.append(dict(cell=ci, cn=cn, soc=float(soc), soh=soh, theta=theta,
                             t=t if keep_traces else None, v=v if keep_traces else None,
                             i_abs=current_c * cn))
    return dict(mat=mat, rows=rows, n_cells=n_cells)
