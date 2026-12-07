# -*- coding: utf-8 -*-
r"""直接从 xlsx 内部 XML 读取 PulseBat 的「工步层」，并按官方 step_2 规则抽 U1..U41。

为什么不用 openpyxl：原始工作簿里三个「记录层」部件各约 1 GB（未压缩），
openpyxl 打开整个工作簿要 170 s 以上；而「工步层」只有 5 MB。
直接解压 `xl/worksheets/sheetN.xml` 并流式解析，几秒钟就能完成。

工步层行序（见官方 step_2.py 注释）：
    前 5 行：静置 / CCCV 充电 / 静置 / CC 放电 / 静置
    每档 SOC 前 2 行：CC 充电到下一档、静置
    每个 SOC 内：10 种脉宽 × 5 种幅值 × 4 工步（正脉冲 / 静置 / 负脉冲 / 静置）
"""
from __future__ import annotations

import re
import zipfile
from xml.etree import ElementTree as ET

import numpy as np

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RELNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PULSE_WIDTHS = [0.03, 0.05, 0.07, 0.1, 0.3, 0.5, 0.7, 1, 3, 5]


def _col_idx(ref: str) -> int:
    """'K12' -> 10 (0-based)"""
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return n - 1


def _shared_strings(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    out = []
    with z.open("xl/sharedStrings.xml") as f:
        for _, elem in ET.iterparse(f, events=("end",)):
            if elem.tag == NS + "si":
                out.append("".join(t.text or "" for t in elem.iter(NS + "t")))
                elem.clear()
    return out


def _sheet_path(z: zipfile.ZipFile, name: str) -> str:
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rid = None
    for s in wb.iter(NS + "sheet"):
        if s.get("name") == name:
            rid = s.get(RELNS + "id")
            break
    if rid is None:
        raise KeyError(f"sheet {name!r} not found in {[s.get('name') for s in wb.iter(NS+'sheet')]}")
    for r in rels:
        if r.get("Id") == rid:
            tgt = r.get("Target").lstrip("/")
            return tgt if tgt.startswith("xl/") else "xl/" + tgt
    raise KeyError(f"relationship {rid} not found")


def read_sheet(path: str, name: str = "工步层") -> list[dict]:
    """返回 [{col_idx: value}, ...]，每个 dict 是一行。

    注意：这份 xlsx 的 <c> 单元格没有 r 属性，必须按出现顺序递增列号。
    """
    z = zipfile.ZipFile(path)
    shared = _shared_strings(z)
    sp = _sheet_path(z, name)
    rows = []
    cur, col = None, -1
    with z.open(sp) as f:
        for event, elem in ET.iterparse(f, events=("start", "end")):
            tag = elem.tag
            if event == "start":
                if tag == NS + "row":
                    cur, col = {}, -1
                continue
            if tag == NS + "c":
                ref = elem.get("r")
                col = _col_idx(ref) if ref else col + 1
                t = elem.get("t")
                v = elem.find(NS + "v")
                isn = elem.find(NS + "is")
                val = None
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr" and isn is not None:
                    val = "".join(x.text or "" for x in isn.iter(NS + "t"))
                elif v is not None:
                    try:
                        val = float(v.text)
                    except (TypeError, ValueError):
                        val = v.text
                if val is not None and val != "":
                    cur[col] = val
                elem.clear()
            elif tag == NS + "row":
                if cur:
                    rows.append(cur)
                cur = None
                elem.clear()
    z.close()
    return rows


def to_matrix(rows: list[dict], ncol: int = 14, skip_header: bool = True) -> np.ndarray:
    """转成数值矩阵。默认丢掉表头行，使行号与官方 step_2 的 pandas 索引一致。"""
    if skip_header:
        rows = rows[1:]
    m = np.full((len(rows), ncol), np.nan)
    for i, r in enumerate(rows):
        for c, v in r.items():
            if isinstance(v, (int, float)) and 0 <= c < ncol:
                m[i, c] = float(v)
    return m


def extract_features(mat: np.ndarray, soc_list=tuple(range(5, 90, 5)), pt=5, u_max=21):
    """按 step_2.py 的行号规则抽取转折点。列 10=开始电压，12=结束电压。"""
    col_begin, col_end = 10, 12
    pt_ith = PULSE_WIDTHS.index(pt)
    nrow = mat.shape[0]
    out = []
    for soc in soc_list:
        soc_ith = int(soc / 5 - 1)
        base = 5 - 1 + (10 * 5 * 4 + 2) * soc_ith + 2 + 5 * 4 * pt_ith
        if base + u_max // 2 >= nrow:
            continue
        rec = {"SOC": soc}
        ok = True
        for u in range(1, u_max + 1):
            r = base + u // 2
            col = col_end if (u == 1 or u % 2 == 1) else col_begin
            v = mat[r, col]
            if not np.isfinite(v):
                ok = False
                break
            rec[f"U{u}"] = float(v)
        if ok:
            out.append(rec)
    return out
