# -*- coding: utf-8 -*-
r"""并行分块下载 Zenodo 文件（单连接只有 126 KB/s，4 并发可到 666 KB/s）。

    python repro\tools\par_fetch.py <zenodo文件名> <输出路径> [并发数]

文件名要 URL 编码过一次（空格 -> %20）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

IP = "188.185.45.63"
HOST = "zenodo.org"
BASE = "https://zenodo.org/records/13360631/files/"


def total_size(url: str) -> int:
    p = subprocess.run(["curl.exe", "-sSI", "--max-time", "60", "--resolve",
                        f"{HOST}:443:{IP}", url], capture_output=True)
    for line in p.stdout.decode("latin-1").splitlines():
        if line.lower().startswith("content-length:"):
            return int(line.split(":")[1].strip())
    raise RuntimeError("no content-length")


def main():
    name, dest = sys.argv[1], sys.argv[2]
    nconn = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    url = BASE + name + "?download=1"

    size = total_size(url)
    print(f"size = {size/1048576:.2f} MB, connections = {nconn}")

    chunk = size // nconn + 1
    procs = []
    tmp = []
    t0 = time.time()
    for i in range(nconn):
        s = i * chunk
        e = min(size - 1, s + chunk - 1)
        if s >= size:
            break
        part = f"{dest}.part{i:02d}"
        tmp.append(part)
        procs.append(subprocess.Popen(
            ["curl.exe", "-sS", "--max-time", "1800", "--resolve",
             f"{HOST}:443:{IP}", "-r", f"{s}-{e}", "-o", part, url]))

    while any(p.poll() is None for p in procs):
        done = sum(os.path.getsize(t) for t in tmp if os.path.exists(t))
        print(f"\r  {done/1048576:7.2f} / {size/1048576:.2f} MB  "
              f"({done/1024/max(time.time()-t0,1e-9):.0f} KB/s)", end="", flush=True)
        time.sleep(2)

    bad = [p.returncode for p in procs if p.returncode != 0]
    print()
    if bad:
        print("curl failed:", bad)
        return 1

    with open(dest, "wb") as f:
        for t in tmp:
            with open(t, "rb") as g:
                while True:
                    b = g.read(1 << 22)
                    if not b:
                        break
                    f.write(b)
    for t in tmp:
        os.remove(t)

    got = os.path.getsize(dest)
    print(f"wrote {dest}  {got/1048576:.2f} MB  in {time.time()-t0:.1f}s  "
          f"({'OK' if got == size else 'SIZE MISMATCH'})")
    return 0 if got == size else 1


if __name__ == "__main__":
    sys.exit(main())

