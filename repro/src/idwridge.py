"""IDW-Poly Ridge: polynomial lifting + inverse-density-weighted ridge.

Implements Sections 4.2-4.5 of the thesis:

  4.2  polynomial feature lifting, degree 2 with cross terms
  4.3  ridge regression      W = (Phi^T Phi + alpha I)^-1 Phi^T Y
  4.4  inverse density weighting
           p(y)   from a kernel density estimate of the training SOH labels
           w_i    = 1 / (p(y_i) + eps)
           J(W)   = sum_i w_i (y_i - Phi(x_i) W)^2 + alpha ||W||^2
  4.5  alpha searched in log space under the leave-one-battery-out protocol;
       RMSE and MAE reported in percent SOH
"""

from __future__ import annotations

import numpy as np

from . import features as F


# --------------------------------------------------------------------------
def kde_density(y, grid, bandwidth=None):
    """Gaussian kernel density estimate (Silverman rule of thumb)."""
    y = np.asarray(y, dtype=float)
    n = len(y)
    if bandwidth is None:
        sd = y.std(ddof=1) if n > 1 else 1.0
        iqr = np.subtract(*np.percentile(y, [75, 25]))
        spread = min(sd, iqr / 1.349) if iqr > 0 else sd
        bandwidth = 0.9 * max(spread, 1e-6) * n ** (-0.2)
    d = (grid[:, None] - y[None, :]) / bandwidth
    return np.exp(-0.5 * d ** 2).sum(axis=1) / (n * bandwidth * np.sqrt(2 * np.pi))


def idw_weights(y, eps=1e-3, floor=1.0):
    """w_i = 1 / (p(y_i) + eps), the long-tail penalty of Section 4.4."""
    y = np.asarray(y, dtype=float)
    p = kde_density(y, y)
    w = 1.0 / (p + eps)
    return w / w.mean()  # normalised: keeps alpha on a comparable scale


# --------------------------------------------------------------------------
def weighted_ridge_fit(phi, y, w=None, alpha=1.0):
    """Closed-form weighted ridge; the intercept column is never penalised."""
    phi = np.atleast_2d(np.asarray(phi, dtype=float))
    y = np.asarray(y, dtype=float).ravel()
    n, p = phi.shape
    if w is None:
        w = np.ones(n)
    w = np.asarray(w, dtype=float).ravel()
    sw = np.sqrt(w)
    a = phi * sw[:, None]
    b = y * sw
    gram = a.T @ a
    reg = np.eye(p) * alpha
    reg[0, 0] = 0.0                     # do not shrink the intercept
    return np.linalg.solve(gram + reg, a.T @ b)


def ridge_predict(phi, coef):
    return np.atleast_2d(np.asarray(phi, dtype=float)) @ np.asarray(coef, dtype=float)


# --------------------------------------------------------------------------
def make_design(z, cn, soc, standard=None, degree=2, use_soc=True, use_parabola=True,
                use_capacity_norm=True):
    """Raw Chapter-3 features -> standardisation -> polynomial lifting."""
    if not use_capacity_norm:
        zz = np.asarray(z, dtype=float)
    else:
        zz = F.capacity_normalise(z, cn)
    cols = [zz]
    if use_soc:
        cols.append(np.asarray(soc, dtype=float).reshape(-1, 1))
    if use_parabola:
        cols.append(F.soc_parabola(soc).reshape(-1, 1))
    raw = np.hstack(cols)

    if standard is None:
        standard = F.standardise_fit(raw)
    raw_s = F.standardise_apply(raw, *standard)

    # linear terms + cross terms; the intercept is a separate column
    lin = raw_s
    cross = []
    p = lin.shape[1]
    for i in range(p):
        for j in range(i, p):
            cross.append((lin[:, i] * lin[:, j]).reshape(-1, 1))
    phi = np.hstack([np.ones((lin.shape[0], 1)), lin, np.hstack(cross)])
    return phi, standard


def rmse(y, yhat):
    d = np.asarray(y, float) - np.asarray(yhat, float)
    return float(np.sqrt(np.mean(d ** 2)))


def mae(y, yhat):
    return float(np.mean(np.abs(np.asarray(y, float) - np.asarray(yhat, float))))


# --------------------------------------------------------------------------
def lobo_cv(cell, z, cn, soc, y, alphas=(1e-3, 1e-2, 1e-1, 1.0, 1e1, 1e2, 1e3),
            idw=True, degree=2, use_soc=True, use_parabola=True,
            use_capacity_norm=True, inner_folds=4, seed=0, return_pred=False):
    """Leave-one-battery-out cross-validation with nested alpha selection.

    `cell` holds the battery identity of every sample; whole batteries are held
    out, which is the zero-sample protocol of Section 3.2.
    """
    cell = np.asarray(cell)
    z = np.asarray(z, float)
    cn = np.asarray(cn, float)
    soc = np.asarray(soc, float)
    y = np.asarray(y, float)

    cells = np.unique(cell)
    rng = np.random.default_rng(seed)
    pred = np.full_like(y, np.nan)
    chosen = []

    for c in cells:
        te = cell == c
        tr = ~te
        # ---- inner selection of alpha on training cells only ----
        tr_cells = np.unique(cell[tr])
        best_alpha, best_score = alphas[0], np.inf
        if len(tr_cells) >= inner_folds + 1:
            order = rng.permutation(tr_cells)
            folds = np.array_split(order, inner_folds)
            # 设计矩阵与 IDW 权重都不依赖 alpha，先算一次再复用（数值等价，约 7x 提速）
            cache = []
            for f in folds:
                inner_te = np.isin(cell, f)
                inner_tr = tr & ~inner_te
                if inner_tr.sum() < 5:
                    continue
                phi_tr, st = make_design(z[inner_tr], cn[inner_tr], soc[inner_tr],
                                         degree=degree, use_soc=use_soc,
                                         use_parabola=use_parabola,
                                         use_capacity_norm=use_capacity_norm)
                w = idw_weights(y[inner_tr]) if idw else None
                phi_te, _ = make_design(z[inner_te], cn[inner_te], soc[inner_te],
                                        standard=st, degree=degree, use_soc=use_soc,
                                        use_parabola=use_parabola,
                                        use_capacity_norm=use_capacity_norm)
                cache.append((inner_te, inner_tr, phi_tr, w, phi_te))
            for alpha in alphas:
                errs = []
                for inner_te, inner_tr, phi_tr, w, phi_te in cache:
                    coef = weighted_ridge_fit(phi_tr, y[inner_tr], w, alpha)
                    errs.append(rmse(y[inner_te], ridge_predict(phi_te, coef)))
                score = float(np.mean(errs)) if errs else np.inf
                if score < best_score:
                    best_score, best_alpha = score, alpha
        chosen.append(best_alpha)

        # ---- outer fit / predict ----
        phi_tr, st = make_design(z[tr], cn[tr], soc[tr], degree=degree, use_soc=use_soc,
                                 use_parabola=use_parabola,
                                 use_capacity_norm=use_capacity_norm)
        w = idw_weights(y[tr]) if idw else None
        coef = weighted_ridge_fit(phi_tr, y[tr], w, best_alpha)
        phi_te, _ = make_design(z[te], cn[te], soc[te], standard=st, degree=degree,
                                use_soc=use_soc, use_parabola=use_parabola,
                                use_capacity_norm=use_capacity_norm)
        pred[te] = ridge_predict(phi_te, coef)

    out = dict(rmse=rmse(y, pred), mae=mae(y, pred), alpha=np.array(chosen),
               n_samples=len(y), n_cells=len(cells))
    if return_pred:
        out["pred"] = pred
        out["y"] = y
        out["cell"] = cell
    return out


def fit_full(z, cn, soc, y, alpha=1.0, idw=True, degree=2, use_soc=True,
             use_parabola=True, use_capacity_norm=True):
    """Fit on everything; returns coefficients, scaler and the feature names."""
    phi, st = make_design(z, cn, soc, degree=degree, use_soc=use_soc,
                          use_parabola=use_parabola,
                          use_capacity_norm=use_capacity_norm)
    w = idw_weights(y) if idw else None
    return weighted_ridge_fit(phi, y, w, alpha), st
