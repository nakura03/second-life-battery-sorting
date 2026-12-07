"""Normalise the extracted PDF text into readable, wrapped paragraphs."""
import re
import sys
import textwrap

src = sys.argv[1] if len(sys.argv) > 1 else "repro/paper.txt"
dst = sys.argv[2] if len(sys.argv) > 2 else "repro/paper_clean.txt"

raw = open(src, encoding="utf-8").read()
pages = re.split(r"===== PAGE (\d+) =====", raw)

# lines that mark a new block in the raw extraction
BLOCK_HINT = re.compile(r"^(?:\d+(?:\.\d+)*\s+[A-Z]|Figure|Table|Abstract|References)")

out = []
for i in range(1, len(pages), 2):
    num = pages[i]
    body = pages[i + 1]
    lines = [ln.strip() for ln in body.split("\n")]
    lines = [ln for ln in lines if ln and not re.fullmatch(r"[.\s]+", ln)]
    blocks, cur = [], ""
    for ln in lines:
        if cur and BLOCK_HINT.match(ln) and len(cur) > 60:
            blocks.append(cur)
            cur = ln
        else:
            cur = (cur + " " + ln).strip() if cur else ln
    if cur:
        blocks.append(cur)

    out.append(f"\n===== PAGE {num} =====\n")
    for b in blocks:
        b = re.sub(r"[ \t]+", " ", b)
        out.append(textwrap.fill(b, 160) + "\n\n")

text = "".join(out)
open(dst, "w", encoding="utf-8").write(text)
print(f"pages={len(out)//2} chars={len(text)} lines={text.count(chr(10))} -> {dst}")
