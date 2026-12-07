# -*- coding: utf-8 -*-
r"""Remote ZIP reader over HTTP Range requests (stdlib + curl only).

Zenodo 上的 PulseBat 原始数据是两个 6~7 GB 的 zip，本机带宽约 126 KB/s，
整包下载不可行。ZIP 的中央目录在文件末尾，因此可以只取末尾若干字节拿到目录，
再按偏移量单独取需要的成员。

用法：
    python repro\tools\remotezip.py list  <url>
    python repro\tools\remotezip.py get   <url> <成员名> <输出文件>
    python repro\tools\remotezip.py find  <url> <子串>        # 按子串过滤成员名
"""
from __future__ import annotations

import io
import struct
import subprocess
import sys
import zipfile

ZENODO_IP = "188.185.45.63"     # 163.185 已不可用；由阿里 DNS 解析得到
HOST = "zenodo.org"


def http_range(url: str, start: int, end: int, retries: int = 3) -> bytes:
    """取 [start, end] 闭区间的字节。"""
    last = None
    for _ in range(retries):
        p = subprocess.run(
            ["curl.exe", "-sS", "--max-time", "300", "--resolve",
             f"{HOST}:443:{ZENODO_IP}", "-r", f"{start}-{end}", url],
            capture_output=True,
        )
        if p.returncode == 0 and p.stdout:
            return p.stdout
        last = p.stderr.decode("utf-8", "ignore")[:200]
    raise RuntimeError(f"range fetch failed: {last}")


def content_length(url: str) -> int:
    p = subprocess.run(
        ["curl.exe", "-sSI", "--max-time", "60", "--resolve",
         f"{HOST}:443:{ZENODO_IP}", url],
        capture_output=True,
    )
    for line in p.stdout.decode("latin-1").splitlines():
        if line.lower().startswith("content-length:"):
            return int(line.split(":")[1].strip())
    raise RuntimeError("no content-length")


def find_eocd(tail: bytes):
    """在末尾块中定位 EOCD 与其 zip64 扩展。"""
    i = tail.rfind(b"PK\x05\x06")
    if i < 0:
        raise RuntimeError("EOCD not found; need a bigger tail")
    eocd = tail[i:i + 22]
    (sig, disk, cd_disk, n_disk, n_total, cd_size, cd_off, clen) = struct.unpack(
        "<IHHHHIIH", eocd)

    if cd_off == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:
        # zip64：EOCD locator 在 EOCD 前 20 字节
        j = tail.rfind(b"PK\x06\x07")
        if j < 0:
            raise RuntimeError("zip64 locator not found")
        z64_off = struct.unpack("<Q", tail[j + 8:j + 16])[0]
        return dict(zip64=True, cd_size=None, cd_off=z64_off, n_total=n_total,
                    eocd_pos=i, tail=tail)
    return dict(zip64=False, cd_size=cd_size, cd_off=cd_off, n_total=n_total,
                eocd_pos=i, tail=tail)


def central_directory(url: str):
    size = content_length(url)
    tail = http_range(url, max(0, size - 65536), size - 1)
    info = find_eocd(tail)

    if not info["zip64"]:
        return http_range(url, info["cd_off"], info["cd_off"] + info["cd_size"] - 1), info

    # zip64 EOCD 记录在 locator 指向的位置
    rec = http_range(url, info["cd_off"], info["cd_off"] + 55)
    if rec[:4] != b"PK\x06\x06":
        raise RuntimeError("bad zip64 EOCD record")
    cd_size, cd_off = struct.unpack("<QQ", rec[40:56])
    info.update(cd_size=cd_size, cd_off=cd_off)
    return http_range(url, cd_off, cd_off + cd_size - 1), info


def parse_cd(cd: bytes):
    """解析中央目录 -> [dict(name, method, csize, usize, offset)]"""
    out, i = [], 0
    while i + 46 <= len(cd) and cd[i:i + 4] == b"PK\x01\x02":
        (sig, vm, vn, flag, method, mt, md, crc, csize, usize, nlen, elen, clen,
         dstart, iattr, eattr, lho) = struct.unpack("<IHHHHHHIIIHHHHHII", cd[i:i + 46])
        name = cd[i + 46:i + 46 + nlen].decode("utf-8", "replace")
        extra = cd[i + 46 + nlen:i + 46 + nlen + elen]
        # zip64 扩展字段 0x0001
        j = 0
        while j + 4 <= len(extra):
            hid, hsz = struct.unpack("<HH", extra[j:j + 4])
            if hid == 0x0001:
                k = j + 4
                if usize == 0xFFFFFFFF:
                    usize = struct.unpack("<Q", extra[k:k + 8])[0]; k += 8
                if csize == 0xFFFFFFFF:
                    csize = struct.unpack("<Q", extra[k:k + 8])[0]; k += 8
                if lho == 0xFFFFFFFF:
                    lho = struct.unpack("<Q", extra[k:k + 8])[0]; k += 8
            j += 4 + hsz
        out.append(dict(name=name, method=method, csize=csize, usize=usize,
                        offset=lho, crc=crc))
        i += 46 + nlen + elen + clen
    return out


def get_member(url: str, entry: dict, nconn: int = 1) -> bytes:
    """取一个成员并解压；nconn>1 时把压缩流切成多段并行下载。"""
    head = http_range(url, entry["offset"], entry["offset"] + 29)
    if head[:4] != b"PK\x03\x04":
        raise RuntimeError(f"bad local header for {entry['name']}")
    nlen, elen = struct.unpack("<HH", head[26:30])
    data_start = entry["offset"] + 30 + nlen + elen
    csize = entry["csize"]

    if nconn <= 1 or csize < 4 << 20:
        raw = http_range(url, data_start, data_start + csize - 1)
    else:
        raw = _parallel_range(url, data_start, csize, nconn)

    if entry["method"] == 0:
        return raw
    return _inflate(raw)


def _parallel_range(url: str, start: int, size: int, nconn: int) -> bytes:
    import os
    import tempfile
    import time

    chunk = size // nconn + 1
    parts, procs = [], []
    t0 = time.time()
    for i in range(nconn):
        s = start + i * chunk
        e = min(start + size - 1, start + (i + 1) * chunk - 1)
        if s > start + size - 1:
            break
        fd, part = tempfile.mkstemp(suffix=".part")
        os.close(fd)
        parts.append(part)
        procs.append(subprocess.Popen(
            ["curl.exe", "-sS", "--max-time", "1800", "--resolve",
             f"{HOST}:443:{ZENODO_IP}", "-r", f"{s}-{e}", "-o", part, url]))
    while any(p.poll() is None for p in procs):
        done = sum(os.path.getsize(p) for p in parts if os.path.exists(p))
        print(f"\r  {done/1048576:7.2f} / {size/1048576:.2f} MB "
              f"({done/1024/max(time.time()-t0, 1e-9):.0f} KB/s)", end="", flush=True)
        time.sleep(2)
    print()
    if any(p.returncode != 0 for p in procs):
        raise RuntimeError("parallel fetch failed")
    buf = bytearray()
    for p in parts:
        with open(p, "rb") as g:
            buf += g.read()
        os.remove(p)
    return bytes(buf)


def _inflate(raw: bytes) -> bytes:
    import zlib
    return zlib.decompress(raw, -15)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    cmd, url = sys.argv[1], sys.argv[2]

    if cmd == "list":
        cd, info = central_directory(url)
        ents = parse_cd(cd)
        print(f"entries = {len(ents)}   zip64={info['zip64']}")
        for e in ents:
            print(f"{e['usize']:>12}  m{e['method']}  {e['name']}")
        return 0

    cd, info = central_directory(url)
    ents = parse_cd(cd)

    if cmd == "find":
        pat = sys.argv[3].lower()
        hits = [e for e in ents if pat in e["name"].lower()]
        print(f"{len(hits)} / {len(ents)} matched")
        for e in hits:
            print(f"{e['usize']:>12}  {e['name']}")
        return 0

    if cmd == "get":
        name, dest = sys.argv[3], sys.argv[4]
        nconn = int(sys.argv[5]) if len(sys.argv) > 5 else 1
        e = next((x for x in ents if x["name"] == name), None)
        if e is None:
            print("not found:", name)
            return 2
        print(f"fetching {e['usize']/1048576:.1f} MB (compressed "
              f"{e['csize']/1048576:.1f} MB, {nconn} connections)")
        data = get_member(url, e, nconn)
        open(dest, "wb").write(data)
        print("wrote", dest, len(data), "bytes")
        return 0

    print("unknown command")
    return 1


if __name__ == "__main__":
    sys.exit(main())
