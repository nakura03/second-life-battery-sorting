# -*- coding: utf-8 -*-
r"""
最小可运行复现示例（单文件，只依赖 numpy / pandas / openpyxl）

对应论文 Table 5.1 里 "NMC 21 Ah, RMSE 2.08%" 这一行。
跑法（从仓库根目录）：

    python repro/minimal_example.py

它把论文的整条链路走一遍：
    转折点电压 -> 二阶 RC 参数 -> 100 Hz / 1 Hz 复阻抗 -> 容量归一化
    -> SOC 抛物线 -> 二阶多项式升阶 -> IDW 加权岭回归 -> 留一电池交叉验证

输出应为  RMSE 2.29 % / MAE 1.70 %  （论文 2.08 % / 1.42 %）。

注意：这个教学版保留了原始 SOC，是 6 输入 / 28 列；论文规格是 5 输入 / 21 列，
严格版结果（NMC 2.89 %）见 `exp_l2b_protocol_audit.py` 与仓库 README。
"""
import numpy as np
import pandas as pd

XLSX = "data/pulsebat/NMC_21Ah_W_5000.xlsx"
CN = 21.0          # 额定容量 Ah
I = 0.5 * CN       # 0.5C 充电脉冲电流 A（正数表示充电方向）
TAU1, TAU2 = 0.02, 150.0   # 两个时间常数的物理先验（秒）
T, TR = 5.0, 75.0          # 脉宽 5 s，静置 75 s


# ============================================================ 第 2 步：特征 A
def four_impedance_features(u1, u2, u3, u4, u5):
    """U1 OCV, U2 脉冲首点, U3 脉冲末点, U4 撤流首点, U5 静置末点 -> 4 个特征"""
    # (1) 欧姆内阻：用两个独立估计取平均
    #     U2-U1 = I*R0 是"加电流"的瞬间跳变
    #     U3-U4 = I*R0 是"撤电流"的瞬间跳变
    r0 = 0.5 * ((u2 - u1) / I + (u3 - u4) / I)

    # (2) 两个松弛方程解出两个支路电阻
    a1, a2 = 1 - np.exp(-T / TAU1), 1 - np.exp(-T / TAU2)
    e1, e2 = np.exp(-TR / TAU1), np.exp(-TR / TAU2)
    rhs = np.array([(u3 - u1) / I - r0,      # 5 s 时刻仍剩多少极化
                    (u5 - u1) / I])          # 75 s 静置后还剩多少
    x1, x2 = np.linalg.solve([[1.0, 1.0], [e1, e2]], rhs)
    r1 = max(x1, 0.0) / a1
    r2 = max(x2, 0.0) / a2

    # (3) 反演到频域  Z = R0 + R1/(1+jwR1C1) + R2/(1+jwR2C2)
    z = []
    for f in (100.0, 1.0):
        w = 2 * np.pi * f
        zz = r0 + r1 / (1 + 1j * w * TAU1) + r2 / (1 + 1j * w * TAU2)
        z += [zz.real, zz.imag]
    return np.array(z)                       # [Z100', Z100'', Z1', Z1'']


# ============================================================ 第 3 步：特征 B/C
def design_matrix(z, cn, soc, stats=None):
    """容量归一化 + SOC 抛物线 + 二阶升阶（含交叉项）

    stats=(mean,std) 必须从训练集算出来再传给测试集，否则就是数据泄漏。
    """
    zn = z * cn.reshape(-1, 1)                        # Z_norm = Z * C_nominal
    raw = np.hstack([zn,
                     soc.reshape(-1, 1),                        # SOC 本身
                     ((soc - 50.0) ** 2).reshape(-1, 1)])       # (SOC-50)^2
    if stats is None:
        mu, sd = raw.mean(0), raw.std(0)
        sd[sd < 1e-12] = 1.0
        stats = (mu, sd)
    raw = (raw - stats[0]) / stats[1]
    p = raw.shape[1]
    cross = [(raw[:, i] * raw[:, j]).reshape(-1, 1)
             for i in range(p) for j in range(i, p)]
    return np.hstack([np.ones((len(raw), 1)), raw, np.hstack(cross)]), stats


# ============================================================ 第 4 步：IDW + 岭回归
def idw_weights(y, eps=1e-3):
    """w_i = 1/(p(y_i)+eps)，p 用高斯核密度估计（Silverman 经验带宽）"""
    n = len(y)
    sd = y.std(ddof=1)
    iqr = np.subtract(*np.percentile(y, [75, 25]))
    spread = min(sd, iqr / 1.349) if iqr > 0 else sd
    bw = 0.9 * max(spread, 1e-6) * n ** (-0.2)
    d = (y[:, None] - y[None, :]) / bw
    p = np.exp(-0.5 * d ** 2).sum(1) / (n * bw * np.sqrt(2 * np.pi))
    w = 1.0 / (p + eps)
    return w / w.mean()


def fit_weighted_ridge(phi, y, w, alpha):
    sw = np.sqrt(w)
    A, b = phi * sw[:, None], y * sw
    reg = np.eye(phi.shape[1]) * alpha
    reg[0, 0] = 0.0                       # 截距不惩罚
    return np.linalg.solve(A.T @ A + reg, A.T @ b)


# ============================================================ 主流程
def main():
    df = pd.read_excel(XLSX, sheet_name="SOC ALL").dropna(subset=["U1", "U5"])

    z = np.array([four_impedance_features(*[float(r[f"U{i}"]) for i in (1, 2, 3, 4, 5)])
                  for _, r in df.iterrows()])
    cn = df["Qn"].to_numpy(float)
    soc = df["SOC"].to_numpy(float)
    y = df["SOH"].to_numpy(float)          # 目标：真实 SOH
    cell = df["ID"].astype(str).to_numpy()  # 电池身份，用于留一

    print(f"样本 {len(y)} 条，{len(np.unique(cell))} 只电芯")
    print(f"特征均值 (mOhm): Z100' {z[:,0].mean()*1e3:.3f}  Z100'' {z[:,1].mean()*1e3:.3f}"
          f"  Z1' {z[:,2].mean()*1e3:.3f}  Z1'' {z[:,3].mean()*1e3:.3f}")

    # ---------------- 留一电池交叉验证 ----------------
    pred = np.full_like(y, np.nan)
    for c in np.unique(cell):
        tr, te = cell != c, cell == c

        # 内层：在训练电芯上再切 4 折选 alpha（不能用测试电芯！）
        tr_cells = np.unique(cell[tr])
        folds = np.array_split(np.random.default_rng(0).permutation(tr_cells), 4)
        best_a, best = 1.0, np.inf
        for alpha in (1e-3, 1e-2, 1e-1, 1.0, 1e1, 1e2, 1e3):
            errs = []
            for f in folds:
                ite = np.isin(cell, f)
                itr = tr & ~ite
                phi_tr, st = design_matrix(z[itr], cn[itr], soc[itr])
                w = idw_weights(y[itr])
                coef = fit_weighted_ridge(phi_tr, y[itr], w, alpha)
                phi_te, _ = design_matrix(z[ite], cn[ite], soc[ite], st)
                errs.append(np.mean((y[ite] - phi_te @ coef) ** 2))
            if np.mean(errs) < best:
                best, best_a = np.mean(errs), alpha

        # 外层：用选好的 alpha 在全部训练电芯上重训，预测被留出的那只
        phi_tr, st = design_matrix(z[tr], cn[tr], soc[tr])
        coef = fit_weighted_ridge(phi_tr, y[tr], idw_weights(y[tr]), best_a)
        phi_te, _ = design_matrix(z[te], cn[te], soc[te], st)
        pred[te] = phi_te @ coef

    rmse = np.sqrt(np.mean((y - pred) ** 2)) * 100
    mae = np.mean(np.abs(y - pred)) * 100
    print(f"\nLOBO-CV   RMSE = {rmse:.2f} %   MAE = {mae:.2f} %")
    print(f"论文 Table 5.1  NMC 21 Ah:  RMSE = 2.08 %   MAE = 1.42 %")


if __name__ == "__main__":
    main()

