# 退役电池脉冲阻抗 SOH 分选 · 独立复现

对 Tang Guodong（NUS 苏州研究院，2026）学位论文的独立复现。方法链：
5 s 脉冲 → 二阶 RC → 100 Hz / 1 Hz 阻抗（4 特征）→ × 额定容量 →
(SOC−50)² → 二阶多项式 → 岭回归 + 逆密度加权 → 留一电池交叉验证。

严格按论文 **5 输入 / 21 列**复现，LMO / NMC / LFP 的 RMSE 为
**7.34 / 2.89 / 4.46**（论文 **3.24 / 2.08 / 3.90**）。
LMO 的差距不是代码错误：只评单一 SOC 时为 **3.08–3.61**，加入脉冲前电压
`U1` 后为 **2.63**。完整结论与整个项目的下一步（方法谱系 → 统一 benchmark →
分选决策图）见 **[图解简报](briefing.html)**。

## 快速开始

```bash
pip install -r requirements.txt
python repro/run_all.py
```

核心流程只读 `data/pulsebat/`（1.7 MB，已入库），单核约 8 分钟。

## 数据与文档

- **数据**：6 个 PulseBat 处理表已入库；原始 100 Hz 数据（6–7 GB）的下载方式、
  大小与校验和见 [`data/README.md`](data/README.md)。
- **简报**：[`briefing.html`](briefing.html)（单文件、零依赖；下载后打开，或开启 Pages）。
- **报告**：[复现报告](docs/复现报告.md) · [勘误](docs/复现报告_勘误.md) ·
  [Zenodo 补充](docs/复现报告_补充_Zenodo真实数据.md) · [结论卡](docs/结论卡_两项验证.md)。

## 许可

代码 MIT；PulseBat 数据 MIT / CC BY 4.0。论文版权归原作者，本仓库只做短引用与结果对账。
