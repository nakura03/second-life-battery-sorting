"""PEIS: pulse-excitation impedance reconstruction.

Implements Chapter 3.3 of the thesis:

  3.3.1  second-order RC equivalent circuit with pure delay
             U_model(t) = U0 - I*R0 - I*R1*(1 - exp(-t/tau1)) - I*R2*(1 - exp(-t/tau2))
         parameter set  theta = [R0, R1, C1, R2, C2]
         identified by bounded nonlinear least squares (SSE objective)

  3.3.2  frequency-domain reconstruction
             Z(jw) = R0 + R1/(1 + jw*R1*C1) + R2/(1 + jw*R2*C2)

  3.3.3  extraction of four reduced features
             Z100' , Z100'' , Z1' , Z1''

Everything is numpy-only (no scipy in this environment), so the bounded NLS
below is a Levenberg-Marquardt solver with box projection + backtracking,
standing in for the trust-region-reflective solver named in the thesis.
"""

from __future__ import annotations

import numpy as np

F_HIGH = 100.0  # Hz, interfacial / charge-transfer feature
F_LOW = 1.0     # Hz, solid-phase diffusion feature


# --------------------------------------------------------------------------
# forward model
# --------------------------------------------------------------------------
def rc_voltage(t, u0, current, r0, r1, c1, r2, c2):
    """Terminal voltage of the 2nd-order RC model under a constant current.

    `current` > 0 is a discharge (voltage sags); < 0 is a charge pulse.
    """
    tau1 = max(r1 * c1, 1e-12)
    tau2 = max(r2 * c2, 1e-12)
    t = np.asarray(t, dtype=float)
    return (
        u0
        - current * r0
        - current * r1 * (1.0 - np.exp(-t / tau1))
        - current * r2 * (1.0 - np.exp(-t / tau2))
    )


def z_complex(f, r0, r1, c1, r2, c2):
    """Complex impedance of the same equivalent circuit at frequency f [Hz]."""
    w = 2.0 * np.pi * np.asarray(f, dtype=float)
    tau1 = max(r1 * c1, 1e-12)
    tau2 = max(r2 * c2, 1e-12)
    z1 = r1 / (1.0 + 1j * w * tau1)
    z2 = r2 / (1.0 + 1j * w * tau2)
    return r0 + z1 + z2


def four_features(theta):
    """Z(100Hz)' , Z(100Hz)'' , Z(1Hz)' , Z(1Hz)'' from theta=[R0,R1,C1,R2,C2]."""
    r0, r1, c1, r2, c2 = theta
    zh = z_complex(F_HIGH, r0, r1, c1, r2, c2)
    zl = z_complex(F_LOW, r0, r1, c1, r2, c2)
    return np.array([zh.real, zh.imag, zl.real, zl.imag])


# --------------------------------------------------------------------------
# bounded Levenberg-Marquardt
# --------------------------------------------------------------------------
def _jacobian(fun, x, f0, rel=1e-6):
    n = len(x)
    jac = np.empty((len(f0), n))
    for i in range(n):
        h = rel * max(abs(x[i]), 1e-9)
        xp = x.copy()
        xm = x.copy()
        xp[i] += h
        xm[i] -= h
        jac[:, i] = (fun(xp) - fun(xm)) / (2.0 * h)
    return jac


def bounded_least_squares(fun, x0, lo, hi, max_iter=400, tol=1e-12, verbose=False):
    """Minimise ||fun(x)||^2 subject to lo <= x <= hi.

    Damped Gauss-Newton with a box projection and simple backtracking; the
    damping parameter is adapted on the ratio of predicted to actual decrease
    (Levenberg-Marquardt / trust-region style).
    """
    x = np.clip(np.asarray(x0, dtype=float), lo, hi)
    r = fun(x)
    cost = float(r @ r)
    lam = 1e-3
    for _ in range(max_iter):
        jac = _jacobian(fun, x, r)
        jtj = jac.T @ jac
        g = jac.T @ r
        improved = False
        for _trial in range(30):
            a = jtj + lam * np.diag(np.maximum(np.diag(jtj), 1e-12))
            try:
                step = np.linalg.solve(a, -g)
            except np.linalg.LinAlgError:
                lam *= 10.0
                continue
            x_new = np.clip(x + step, lo, hi)
            r_new = fun(x_new)
            cost_new = float(r_new @ r_new)
            if cost_new < cost:
                x, r, cost = x_new, r_new, cost_new
                lam = max(lam * 0.3, 1e-12)
                improved = True
                break
            lam *= 10.0
            if lam > 1e12:
                break
        if not improved:
            break
        if np.linalg.norm(step) < tol * (1.0 + np.linalg.norm(x)):
            break
    return x, cost


def fit_pulse(t, v, current, u0_init=None, theta0=None, verbose=False):
    """Identify theta=[R0,R1,C1,R2,C2] from one measured pulse segment.

    Parameters
    ----------
    t : pulse time axis [s], t[0] = 0 at the current step edge
    v : measured terminal voltage [V]
    current : amplitude of the step current [A]; >0 discharge, <0 charge
    """
    t = np.asarray(t, dtype=float)
    v = np.asarray(v, dtype=float)
    if u0_init is None:
        u0_init = float(v[0]) + current * 2e-3  # rough OCV guess

    # internally fit [R0, R1, tau1, R2, tau2] (same solution, better conditioned)
    def unpack(p):
        r0, r1, tau1, r2, tau2 = p
        return r0, r1, tau1 / max(r1, 1e-12), r2, tau2 / max(r2, 1e-12)

    def residual(p):
        r0, r1, c1, r2, c2 = unpack(p)
        return rc_voltage(t, u0_init, current, r0, r1, c1, r2, c2) - v

    if theta0 is None:
        theta0 = np.array([3e-3, 3e-3, 0.5, 5e-2, 150.0])
    p0 = np.array([theta0[0], theta0[1], theta0[2], theta0[3], theta0[4]])
    lo = np.array([1e-5, 1e-5, 1e-4, 1e-5, 1e-2])
    hi = np.array([5e-1, 5e-1, 1e3, 5e0, 1e5])
    p, sse = bounded_least_squares(residual, p0, lo, hi, verbose=verbose)
    theta = np.array(unpack(p))
    return theta, sse


# --------------------------------------------------------------------------
# turn-point inversion (bridge for datasets that publish only turning points)
# --------------------------------------------------------------------------
def invert_turnpoints(u_ocv, u_on, u_off, u_after, u_rest, current,
                      pulse_s=5.0, rest_s=75.0, tau1=0.5, tau2=150.0):
    """Recover [R0, R1, C1, R2, C2] from the turning points of one pulse.

    The PulseBat release that is publicly reachable publishes only the turning
    points (U1..U41), not the 100 Hz transient, so the two time constants cannot
    be identified.  They are therefore taken from a physical prior, and the two
    branch resistances are solved from the two independent relaxations:

        R0                     = (u_on - u_ocv) / I  and  (u_off - u_after) / I
        R1*a1 + R2*a2          = (u_off - u_ocv) / I - R0
        R1*a1*e1 + R2*a2*e2    = (u_rest - u_ocv) / I

    with a_i = 1-exp(-pulse/tau_i) and e_i = exp(-rest/tau_i).

    u_on    first sample after the current step is applied
    u_off   last sample before the current is removed
    u_after first sample after the current is removed (pure ohmic jump)
    u_rest  last sample of the rest interval
    `current` is the charge amplitude (positive number).
    """
    i = float(current)
    r0a = (u_on - u_ocv) / i
    r0b = (u_off - u_after) / i
    r0 = 0.5 * (r0a + r0b)

    a1 = 1.0 - np.exp(-pulse_s / tau1)
    a2 = 1.0 - np.exp(-pulse_s / tau2)
    e1 = np.exp(-rest_s / tau1)
    e2 = np.exp(-rest_s / tau2)

    rhs1 = (u_off - u_ocv) / i - r0
    rhs2 = (u_rest - u_ocv) / i

    m = np.array([[1.0, 1.0], [e1, e2]])
    try:
        x1, x2 = np.linalg.solve(m, np.array([rhs1, rhs2]))
    except np.linalg.LinAlgError:
        return None

    # a slightly negative branch is numeric noise, not physics
    r1 = max(max(x1, 0.0) / a1, 1e-6)
    r2 = max(max(x2, 0.0) / a2, 1e-6)
    return np.array([max(r0, 1e-6), r1, tau1 / r1, r2, tau2 / r2])
