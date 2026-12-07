# data/raw/ —— 原始 100 Hz 工作簿（不随仓库分发）

这个目录在 `.gitignore` 里，只保留本说明。放入文件后，以下脚本会自动使用：

| 脚本 | 需要的文件 | 作用 |
|---|---|---|
| `repro/exp_l5_soc_high.py` | `LMO25_B157_SOC5-70.xlsx`、`LMO25_B61_SOC5-80.xlsx`、`LMO25_B90_SOC5-85.xlsx` | 从工步层抽取 5–85 % SOC 的 5 s 脉冲端点 |
| `repro/exp_l8_two_paths.py` | 同上 | 同一条脉冲上比较「端点法」与「逐点拟合」两套阻抗 |
| `repro/exp_l9_lmo10_paired.py` | 10 Ah 的 9 只原始工作簿（命名见下） | 配对检验：换阻抗提取流程后 SOH 误差变化 |

## 获取方式

见 [`../README.md`](../README.md) 第 2 节。核心是 Zenodo 压缩包
`Batch 1-Model Establishment.zip`（10 Ah）和
`Batch 2-Model Validation.zip`（25 Ah），用 `repro/tools/remotezip.py`
按 byte range 抽取，不必下载 7 GB 整包。

## 10 Ah 试点文件的命名

`exp_l9_lmo10_paired.py` 默认扫描 `data/raw/`，只要求文件名里能解析出
**物理 ID**（如 `PIP15827A00220999`）和 **SOC 范围**（如 `SOC_5-55`），
并不强制某一前缀。建议保持官方文件名，例如：

```
LMO_C_10_B_10_SOC_5-55_Part_1-1_ID_PIP15827A00220999.xlsx
LMO_C_10_B_25_SOC_5-65_Part_1-1_ID_PIP15825A00103075.xlsx
...
```

9 只电芯的完整清单、SOH 分层与预期值见
[`../../repro/out/l9_download_manifest.json`](../../repro/out/l9_download_manifest.json)。

## 校验

`exp_l9_lmo10_paired.py` 会输出每只电芯、每个 SOC 的：
脉冲段点数（501）、时长（5.000 s）、采样间隔（10 ms）、静置时长（75 s）、
实测电流方向与幅值、与官方 `U1…U5` 端点的电压差。任一项超出门限即判失败。
