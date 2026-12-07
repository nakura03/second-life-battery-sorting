# 数据来源与获取指南

本仓库**直接包含** 6 个 PulseBat 处理表（约 1.7 MB，MIT / CC BY 4.0），
**不包含** 6–7 GB 的原始工作簿。原始数据完全公开，按下面的步骤可以自行取得；
第 2 节给出每个文件的确切名字、大小、校验和与本地放置路径。

---

## 1. 随仓库分发的处理表（`data/pulsebat/`）

每个工作簿的 `SOC ALL` 表是「一只电芯 × 一个 SOC 档 = 一行」的转折点特征表，
列为 `ID / SOC / SOCR / SOH / Qn / Pt / U1…U41`（不同规格列数略有差异）。
`U1…U5` 是 **0.5C 充电脉冲** 的五个转折点：

| 列 | 含义 |
|---|---|
| `U1` | 脉冲前静置末点的电压（近似 OCV） |
| `U2` | 充电脉冲第一个采样点（欧姆跳变后） |
| `U3` | 充电脉冲最后一个采样点（t = 5 s） |
| `U4` | 撤流后第一个采样点 |
| `U5` | 撤流后静置 75 s 的末点 |
| `U6…U9` | 同一脉冲对的 0.5C **放电** 段四点 |
| `U10…U41` | 1C / 1.5C / 2C / 2.5C 的同样结构 |

因此每个 SOC 档实际含 10 种脉宽里 **5 s 这一档**的 5 个倍率 × 正负脉冲。

| 文件 | 电芯数 | 行数 | SOC 范围 | SOH 范围 | 字节 | SHA-256（前 16 位） |
|---|---:|---:|---|---:|---:|---|
| `LMO_10Ah_W_5000.xlsx` | 95 | 950 | 5–50 % | 0.519–0.948 | 375 259 | `845e67d3ae6d1df9` |
| `LMO_25Ah_W_5000.xlsx` | 96 | 948 | 5–50 % | 0.426–0.955 | 318 417 | `2f0aeb404733f321` |
| `LMO_26Ah_W_5000.xlsx` | 98 | 980 | 5–50 % | 0.787–1.029 | 327 491 | `bb5f860bb1496d2b` |
| `NMC_21Ah_W_5000.xlsx` | 52 | 520 | 5–50 % | 0.746–1.009 | 179 936 | `cc826a7c5901a150` |
| `LFP_35Ah_W_5000.xlsx` | 56 | 560 | 5–50 % | 0.744–0.962 | 190 521 | `3acc96033ba54741` |
| `NMC_2.1Ah_W_5000.xlsx` | 67 | 670 | 5–50 % | 0.612–0.923 | 300 371 | `60822626f9ecddb7` |

完整校验：

```
845e67d3ae6d1df9ac98eb2f6a6fa5cfaa03fa1c8edd07a5ac78b76f0fcb3f42  LMO_10Ah_W_5000.xlsx
2f0aeb404733f321bbead5b2b40d2b91510df3916e6dcd96887ec95c6b5e8968  LMO_25Ah_W_5000.xlsx
bb5f860bb1496d2b156705c47c3111c2d82ad8db80ffc7e40a81327c84bb94d0  LMO_26Ah_W_5000.xlsx
cc826a7c5901a15075cfcc38184153f83223b3438ed92fd9b17adce34b7af5ee  NMC_21Ah_W_5000.xlsx
3acc96033ba5474171ff8ddd0eef159e37e10034473e33814fd8aa398e4d7538  LFP_35Ah_W_5000.xlsx
60822626f9ecddb77470a9d4764c90031dcce8aa3ed9d271d486ee9a35da323c  NMC_2.1Ah_W_5000.xlsx
```

> **为什么处理表只到 50 % SOC？** 不是数据缺失，而是 PulseBat 的设计：
> SOC 以**额定容量**为分母，SOC 调节上限 = 该电芯的实测 SOH − 5 %。
> 10 Ah 这批电芯 SOH 最高 0.948，所以官方处理表统一只发布到 50 %。
> 想覆盖 50–90 %，必须读原始工作簿（见第 2 节）。

`data/examples/` 是 PulseBat 官方的两个示例脚本（`step_1.py` 容量标定、
`step_2.py` 从原始记录抽取 `U1…U9`），用来核对本仓库的端点定义。

---

## 2. 原始数据（不随仓库分发）

### 2.1 官方入口

- 数据集主页：<https://doi.org/10.5281/zenodo.13360631>
  （Zenodo record `13360631`，许可 **CC BY 4.0**）
- 代码与处理表：<https://github.com/terencetaothucb/Pulse-Voltage-Response-Generation>
  （**MIT**）
- 数据论文：Tao S. et al., *PulseBat: A field-accessible dataset for second-life
  battery diagnostics from realistic histories using multidimensional rapid pulse
  test*, arXiv:2502.16848 (2025)
- 方法论文：Tao S. et al., *Generative learning assisted state-of-health estimation
  for sustainable battery recycling with random retirement conditions*,
  Nature Communications (2024), <https://doi.org/10.1038/s41467-024-54454-0>

### 2.2 两个压缩包

| 文件 | 大小 | MD5 | 内容 |
|---|---:|---|---|
| `Batch 1-Model Establishment.zip` | 7 405 595 876 B | `eb30573e736630b7acb1c7aa15773629` | 2.1 / 10 / 21 / 35 Ah 的原始工作簿 + 处理表 |
| `Batch 2-Model Validation.zip` | 7 004 319 977 B | `087d47ca1ef1457a3f301adf05989340` | 25 / 26 Ah 的原始工作簿 + 处理表 |

下载按钮（浏览器直接点；文件大，建议保留断点续传）：

```
https://zenodo.org/records/13360631/files/Batch%201-Model%20Establishment.zip?download=1
https://zenodo.org/records/13360631/files/Batch%202-Model%20Validation.zip?download=1
```

**如果 Zenodo 在当前网络不可达**（本项目开发时就遇到过：`zenodo.org` 被 DNS
污染到 `0.0.0.0`，而 `223.5.5.5` 能返回真实地址）：

1. 先确认真实 IP：`Resolve-DnsName zenodo.org -Server 223.5.5.5`；
2. 用 `curl --resolve` 绕过本机 DNS；
3. 或直接用本仓库的 `repro/tools/remotezip.py`：它先取 ZIP 尾部中央目录，
   再按 byte range 只抓需要的成员，**不必下载 7 GB 整包**。

```powershell
# 列出压缩包里的成员（不下载整包）
python repro/tools/remotezip.py list "https://zenodo.org/records/13360631/files/Batch%202-Model%20Validation.zip?download=1"

# 按子串找 10 Ah 的原始工作簿
python repro/tools/remotezip.py find "https://zenodo.org/records/13360631/files/Batch%201-Model%20Establishment.zip?download=1" "LMO_C_10_B_10"

# 抽一个成员（第 4 个参数是并发数）
python repro/tools/remotezip.py get "https://zenodo.org/records/13360631/files/Batch%202-Model%20Validation.zip?download=1" "RawData/25Ah LMO/LMO_C_25_B_90_SOC_5-85_Part_1-1_ID_515092905201.xlsx" "data/raw/LMO25_B90_SOC5-85.xlsx" 8
```

> `remotezip.py` 把 `ZENODO_IP` 写在文件顶部。换网络后必须重新解析并更新，
> 否则 `--resolve` 会连到过期地址。

### 2.3 本仓库实验实际用到的原始文件

> 注意：`docs/` 里的实验记录写于 2026-12；当时 Zenodo 对项目所在网络返回
> **HTTP 403**（"unusual traffic"），所以 10 Ah 原始波形至今没有取到。
> 25 Ah 的三个文件是 2026-12-04 通过 `223.5.5.5` + Range 取到的。

**已取到（未入库，`.gitignore` 已排除）：**

| 本地路径（期望） | 压缩包内成员 | 大小 | 用途 |
|---|---|---:|---|
| `data/raw/LMO25_B157_SOC5-70.xlsx` | `RawData/25Ah LMO/` 下用 `find 515100102714` 定位 | 61 649 394 | L5 高 SOC 曲线、L8 两法对照 |
| `data/raw/LMO25_B61_SOC5-80.xlsx` | `RawData/25Ah LMO/` 下用 `find 515093002193` 定位 | 69 367 165 | 同上 |
| `data/raw/LMO25_B90_SOC5-85.xlsx` | `RawData/25Ah LMO/LMO_C_25_B_90_SOC_5-85_Part_1-1_ID_515092905201.xlsx` | 73 756 005 | 同上 |

只有 B90 的完整成员名被记录在案；另外两只请用 `remotezip.py find <物理 ID>`
定位（B157 / B61 是本地标签，不是文件名的一部分）。目录名以压缩包中央目录为准，
若上游改版请重新 `find`。

**仍缺（下一步 P0）：10 Ah 原始波形。** 已预先按 SOH 分层选好 9 只
（低 / 中 / 高各 3 只），文件名形如：

```
LMO_C_10_B_10_SOC_5-55_Part_1-1_ID_PIP15827A00220999.xlsx
LMO_C_10_B_25_SOC_5-65_Part_1-1_ID_PIP15825A00103075.xlsx
LMO_C_10_B_17_SOC_5-65_Part_1-1_ID_PIP15829A06101445.xlsx
...
```

完整清单（含 SOH、分层、选择规则、预期路径、状态）见
[`repro/out/l9_download_manifest.json`](../repro/out/l9_download_manifest.json)。
取到后放到 `data/raw/`，`repro/exp_l9_lmo10_paired.py` 会自动扫描。

### 2.4 原始工作簿的结构

每个 xlsx 有三种表：`工步层`（step-level：时间、电流、电压、工步号）、
`循环层`、`记录层`（100 Hz 采样）。`repro/tools/workstep.py` 负责从工步层
重放出 `U1…U5`；它已在 25 Ah 的 630 个端点上与官方处理表逐值对齐
（最大偏差 **0.000 mV**，见 `docs/复现报告_补充_Zenodo真实数据.md`）。

---

## 3. 引用

```bibtex
@dataset{tao2024pulsebat,
  title     = {Pulse Voltage Response Generation: TBSI-Lijing Battery Dataset},
  author    = {Tao, Shengyu and Ma, Guangyuan},
  year      = {2024},
  doi       = {10.5281/zenodo.13360631},
  publisher = {Zenodo},
  license   = {CC BY 4.0}
}
```

使用数据时请同时引用 Nature Communications 论文（见 2.1），并遵守
PulseBat README 中的致谢要求。
