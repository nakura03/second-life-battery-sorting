# 代码说明

目标：把论文 `IDW-Poly Ridge` 的每一步写成可运行、可检查的 numpy 代码，并让每个
数字都能追溯到 `out/` 里的一个文件。环境只要求 `numpy / pandas / openpyxl / Pillow`，
**没有 scipy、sklearn、matplotlib**：有界 Levenberg–Marquardt、KDE、岭回归、
Pillow 绘图都是自己写的。

## 跑之前

- 工作目录必须是**仓库根目录**（脚本里有 `sys.path.insert(0, "repro")` 和
  `data/pulsebat/...` 这类相对路径）。
- Python ≥ 3.10，依赖见 `requirements.txt`。
- 核心流程只需要仓库自带的 6 个处理表；PDF 与原始波形是可选的。

```powershell
python repro/run_all.py --list      # 看有哪些步骤、哪些是 optional
python repro/run_all.py             # 跑全部可用步骤（约 10–15 分钟）
python repro/run_all.py L1          # 只跑标题含 L1 的步骤
```

## 模块

| 文件 | 作用 | 论文位置 |
|---|---|---|
| `src/pulse.py` | 二阶 RC 前向模型、有界 LM 拟合、复阻抗、转折点反演 | §3.3 |
| `src/features.py` | 容量归一化、SOC 抛物线、多项式升阶 | §3.4–3.5, §4.2 |
| `src/idwridge.py` | KDE 逆密度权重、加权岭回归、LOBO-CV（折内调参） | §3.2, §4.3–4.5 |
| `src/pulsebat.py` | 6 个处理表的加载与四特征计算 | §3.1 |
| `src/synth.py` | 与论文同方程的物理生成器（跨容量 / SOC 消融用） | §3.3.1 |
| `src/plot.py` | Pillow 绘图层（axes / scatter / line / bar / legend） | — |
| `src/eda.py` | 数据概况 | — |

## 实验

| 脚本 | 输出 | 说明 |
|---|---|---|
| `exp_l1_peis.py` | `out/l1_peis_validation.json` | 在**已知真值**的合成波形上检验 5 参数拟合与 4 特征反演 |
| `exp_l2_real.py` | `out/table51_reproduction.csv` | 真实数据 Table 5.1 的三种协议（**28 列**历史版） |
| `exp_l2b_protocol_audit.py` | `out/table51_paper21.csv`、`out/l2_protocol_audit.json` | **论文严格 21 列** + 加 U1 的增量 + 分 SOC 相关号翻转 |
| `exp_l3_synth.py` | `out/l3_synth.json` | 跨容量、四段 SOC 消融、权重符号（模型生成数据） |
| `exp_l4_real_cross_capacity.py` | `out/l4_cross_capacity_real.json` | 真实 10/25/26 Ah 混合 LOBO、不归一化对照、LOCO |
| `exp_l5_soc_high.py` | `out/l5_soc_high_real.json` | 真实 25 Ah 的 SOC 5–85 % 极化曲线（需 `data/raw/`） |
| `exp_l7_fig51_digitize.py` | `out/l7_fig51_*.{json,csv}` | 从 PDF 图 5.1(a) 反推散点（需论文 PDF） |
| `exp_l8_two_paths.py` | `out/l8_path_compare.csv`、`out/l8_summary.json` | 同一脉冲两种阻抗提取法（需 3 个 25 Ah 原始工作簿） |
| `exp_l9_lmo10_paired.py` | `out/l9_*.{csv,json}` | 10 Ah 配对 SOH 检验（**待原始波形**，当前会输出 blocked 状态） |
| `exp_l9_tau_sensitivity.py` | `out/l9_tau_sensitivity*.{json,csv}` | 把 25 Ah 拟合出的 τ 搬回 10 Ah 的敏感性对照 |
| `diag5.py` | 终端 | 四特征 SVD / 条件数诊断 |
| `diag2.py` | 终端 | 特征替换实验（OCV、R0/R5、Z4 等） |
| `make_figures.py` | `out/figures/fig1…fig6` | 报告插图 |
| `make_fig7.py` | `out/figures/fig7_soc_high_real.png` | 需先跑 L5 |
| `run_all.py` | — | 顺序执行 + 可选输入检测 |
| `minimal_example.py` | 终端 | 单文件教学版（NMC 21 Ah，28 列） |

## 工具

| 文件 | 作用 |
|---|---|
| `tools/pdftext.py` | 纯标准库 PDF 文本抽取（zlib / xref / 对象流 / Type0 CMap / TJ 定位） |
| `tools/clean.py` | 正文断行、连字符修复 |
| `tools/remotezip.py` | HTTP Range 读远端 ZIP，按成员抽取，避免下载 7 GB |
| `tools/workstep.py` | 从原始工作簿「工步层」重放 `U1…U5` |
| `tools/par_fetch.py` | 并发下载 |
| `tools/delatex.py`、`tools/inspect_data.py` | 小工具 |

## 数值约定

1. **时间常数先验**：真实处理表只有转折点，5 参数不可辨识，因此固定
   `τ₁ = 20 ms`、`τ₂ = 150 s`，由两段松弛解 `R₁、R₂`。L1 量化了该近似的代价。
2. **有界 LM 代替 TRF**：两者都是带边界的信赖域方法，在同一合成问题上解一致。
   参数化为 `[R0, R1, τ1, R2, τ2]` 而非 `[R0, R1, C1, R2, C2]`，条件数更好。
3. **标准化 / KDE / 调参全部在训练折内**：`idwridge.lobo_cv` 的外层留出物理电芯，
   内层在训练电芯里再分折选 `α`；任何统计量都不跨折。
4. **指标单位**：脚本输出统一乘 100，即「SOH 百分点」。`RMSE 7.34` 指 7.34 个百分点。
5. **充电脉冲为正**：处理表的 `U1…U5` 对应 0.5C **充电**（数据集定义），
   `I = 0.5 × C_nominal`。L8 里拟合接口的电流符号是 `−12.5 A`，因为
   `pulse.fit_pulse` 沿用论文「放电为正」的约定。
6. **100 Hz 是模型外推**：脉冲采样率 100 Hz，奈奎斯特频率 50 Hz；「100 Hz 阻抗」
   由拟合的 RC 模型算出，不是实测的 100 Hz EIS 点。

## 输出目录

`out/` 里的文件是**某一时刻的运行快照**，其中：

- `table51_reproduction.csv`、`fig2_table51.png`、`fig3_diagonal.png`、
  `fig5_soc_ablation.png` 属于 **28 列历史运行**；
- `table51_paper21.csv`、`l2_protocol_audit.json`、`fig2b_table51_paper21.png`
  属于 **论文严格 21 列**，也是 README 与简报引用的口径。

两套都保留，是为了让 `docs/复现报告.md` 的每个数字仍可复算。
