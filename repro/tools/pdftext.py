"""Minimal stdlib-only PDF text extractor (no third-party deps).

Handles: classic xref PDFs and PDFs with compressed object streams,
FlateDecode streams, Type0/Identity-H fonts with ToUnicode CMaps,
simple fonts with ToUnicode or WinAnsiEncoding.
"""
import re
import sys
import zlib
from collections import OrderedDict

WS = b"\x00\t\n\x0c\r "
DELIM = b"()<>[]{}/%"


class PDFError(Exception):
    pass


class Obj:
    __slots__ = ("num", "gen", "raw", "stream", "dict_src")

    def __init__(self, num, gen, raw):
        self.num = num
        self.gen = gen
        self.raw = raw
        self.dict_src = raw
        self.stream = None

    def __repr__(self):
        return f"<Obj {self.num} {self.gen}>"


def find_objects(data):
    """Return dict num -> Obj for all 'N G obj ... endobj' occurrences."""
    objs = {}
    for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b", data):
        num = int(m.group(1))
        start = m.end()
        end = data.find(b"endobj", start)
        if end == -1:
            continue
        body = data[start:end]
        o = Obj(num, int(m.group(2)), body)
        # locate stream
        sm = re.search(rb"stream\r\n|stream\n|stream\r", body)
        if sm:
            sstart = sm.end()
            eend = body.rfind(b"endstream")
            if eend == -1:
                eend = len(body)
            raw = body[sstart:eend]
            if raw.endswith(b"\r\n"):
                raw = raw[:-2]
            elif raw.endswith(b"\n") or raw.endswith(b"\r"):
                raw = raw[:-1]
            o.stream = raw
            o.dict_src = body[: sm.start()]
        objs[num] = o
    return objs


def decompress_stream(o, objs):
    if o.stream is None:
        return None
    d = o.dict_src
    if b"FlateDecode" in d:
        try:
            return zlib.decompress(o.stream)
        except zlib.error:
            try:
                return zlib.decompressobj().decompress(o.stream)
            except zlib.error:
                return None
    if b"/Filter" in d:
        # unsupported filter - try raw
        return None
    return o.stream


def expand_object_streams(objs):
    """Expand /Type /ObjStm containers into individual Obj entries."""
    added = {}
    for num, o in list(objs.items()):
        if b"/ObjStm" not in o.dict_src:
            continue
        data = decompress_stream(o, objs)
        if not data:
            continue
        n_m = re.search(rb"/N\s+(\d+)", o.dict_src)
        first_m = re.search(rb"/First\s+(\d+)", o.dict_src)
        if not (n_m and first_m):
            continue
        n = int(n_m.group(1))
        first = int(first_m.group(1))
        header = data[:first].split()
        pairs = []
        for i in range(n):
            try:
                pairs.append((int(header[2 * i]), int(header[2 * i + 1])))
            except (IndexError, ValueError):
                break
        for i, (onum, off) in enumerate(pairs):
            end = pairs[i + 1][1] if i + 1 < len(pairs) else len(data) - first
            body = data[first + off : first + end]
            if onum in objs:
                continue
            added[onum] = Obj(onum, 0, body)
    objs.update(added)
    return added


# ---------- tokenizer for content streams / dicts ----------

def tokenize(data):
    i = 0
    n = len(data)
    while i < n:
        c = data[i : i + 1]
        if c in WS:
            i += 1
            continue
        if c == b"%":
            while i < n and data[i : i + 1] not in b"\r\n":
                i += 1
            continue
        if c == b"(":
            depth = 1
            i += 1
            out = bytearray()
            while i < n and depth:
                ch = data[i : i + 1]
                if ch == b"\\":
                    nxt = data[i + 1 : i + 2]
                    mp = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b",
                          b"f": b"\f", b"(": b"(", b")": b")", b"\\": b"\\"}
                    if nxt in mp:
                        out += mp[nxt]
                        i += 2
                    elif nxt.isdigit():
                        octal = b""
                        j = i + 1
                        while j < n and len(octal) < 3 and data[j : j + 1].isdigit():
                            octal += data[j : j + 1]
                            j += 1
                        out.append(int(octal, 8) & 0xFF)
                        i = j
                    elif nxt in b"\r\n":
                        i += 2
                    else:
                        out += nxt
                        i += 2
                    continue
                if ch == b"(":
                    depth += 1
                elif ch == b")":
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                out += ch
                i += 1
            yield ("str", bytes(out))
            continue
        if c == b"<":
            if data[i : i + 2] == b"<<":
                yield ("dict_start", b"<<")
                i += 2
                continue
            j = data.find(b">", i)
            if j == -1:
                j = n
            hexs = re.sub(rb"[^0-9A-Fa-f]", b"", data[i + 1 : j])
            if len(hexs) % 2:
                hexs += b"0"
            yield ("str", bytes.fromhex(hexs.decode("ascii")))
            i = j + 1
            continue
        if c == b">":
            if data[i : i + 2] == b">>":
                yield ("dict_end", b">>")
                i += 2
                continue
            i += 1
            continue
        if c in b"[]{}":
            yield ("delim", c)
            i += 1
            continue
        if c == b"/":
            j = i + 1
            while j < n and data[j : j + 1] not in WS and data[j : j + 1] not in DELIM:
                j += 1
            yield ("name", data[i + 1 : j])
            i = j
            continue
        # number or operator
        j = i
        while j < n and data[j : j + 1] not in WS and data[j : j + 1] not in DELIM:
            j += 1
        tok = data[i:j]
        if not tok:
            i += 1
            continue
        try:
            float(tok)
            yield ("num", tok)
        except ValueError:
            yield ("op", tok)
        i = j


def parse_dict_tokens(src):
    """Parse a PDF dict body into a nested python dict (best effort)."""
    stack = [{}]
    keys = [None]
    last = None
    for kind, val in tokenize(src):
        if kind == "dict_start":
            d = {}
            if keys[-1] is not None:
                stack[-1][keys[-1]] = d
            stack.append(d)
            keys.append(None)
        elif kind == "dict_end":
            if len(stack) > 1:
                stack.pop()
                keys.pop()
        elif kind == "name":
            keys[-1] = val.decode("latin-1")
        elif kind in ("str", "num"):
            if keys[-1] is not None:
                stack[-1][keys[-1]] = val
                keys[-1] = None
        elif kind == "delim" and val == b"[":
            arr = []
            if keys[-1] is not None:
                stack[-1][keys[-1]] = arr
        elif kind == "op":
            if val == b"R" and keys[-1] is not None:
                pass
    return stack[0]


# ---------- font handling ----------

def parse_cmap(data):
    """Parse a ToUnicode CMap -> dict of code(int) -> str."""
    cmap = {}
    if not data:
        return cmap
    # bfchar blocks
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            try:
                code = int(src, 16)
                cmap[code] = hexstr_to_text(dst)
            except ValueError:
                pass
    # bfrange blocks
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        # <lo> <hi> <dst>
        for lo, hi, dst in re.findall(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block
        ):
            try:
                lo_i, hi_i = int(lo, 16), int(hi, 16)
                base = hexstr_to_text(dst)
                if not base:
                    continue
                for k in range(hi_i - lo_i + 1):
                    if base:
                        cmap[lo_i + k] = base[:-1] + chr(ord(base[-1]) + k)
            except ValueError:
                pass
        # <lo> <hi> [ <d1> <d2> ... ]
        for lo, hi, arr in re.findall(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", block, re.S
        ):
            try:
                lo_i = int(lo, 16)
                dsts = re.findall(rb"<([0-9A-Fa-f]*)>", arr)
                for k, dst in enumerate(dsts):
                    cmap[lo_i + k] = hexstr_to_text(dst)
            except ValueError:
                pass
    return cmap


def hexstr_to_text(h):
    if not h:
        return ""
    try:
        b = bytes.fromhex(h.decode("ascii") if isinstance(h, bytes) else h)
    except (ValueError, AttributeError):
        return ""
    # UTF-16BE
    try:
        return b.decode("utf-16-be")
    except UnicodeDecodeError:
        return b.decode("latin-1", "replace")


def build_font_map(objs, font_dict_src, resources_src):
    """resource name -> (cmap, bytes_per_code)"""
    fonts = {}
    fonts2 = {}
    if resources_src:
        md = re.search(rb"/Font\s*<<(.*?)>>", resources_src, re.S)
        if md:
            for nm, ref in re.findall(rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", md.group(1)):
                fonts[nm.decode("latin-1")] = int(ref)
        # single indirect Font dict
        m2 = re.search(rb"/Font\s+(\d+)\s+0\s+R", resources_src)
        if m2:
            fo = objs.get(int(m2.group(1)))
            if fo:
                for nm, ref in re.findall(
                    rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", fo.raw
                ):
                    fonts[nm.decode("latin-1")] = int(ref)
    out = {}
    for name, ref in fonts.items():
        fo = objs.get(ref)
        if not fo:
            continue
        two_byte = b"/Type0" in fo.raw or b"Identity-H" in fo.raw
        cmap = {}
        tm = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", fo.raw)
        if tm:
            to = objs.get(int(tm.group(1)))
            if to:
                cmap = parse_cmap(decompress_stream(to, objs))
        out[name] = (cmap, 2 if two_byte else 1)
    return out


def decode_text(raw, font):
    cmap, width = font if font else ({}, 1)
    out = []
    if width == 2:
        for i in range(0, len(raw) - 1, 2):
            code = raw[i] << 8 | raw[i + 1]
            if code in cmap:
                out.append(cmap[code])
            else:
                out.append("")
    else:
        for b in raw:
            if b in cmap:
                out.append(cmap[b])
            else:
                out.append(bytes([b]).decode("latin-1"))
    return "".join(out)


def page_content(objs, page):
    """Concatenate decoded content streams of a page."""
    src = page.raw
    parts = []
    cm = re.search(rb"/Contents\s+(\d+)\s+0\s+R", src)
    if cm:
        co = objs.get(int(cm.group(1)))
        if co:
            parts.append(decompress_stream(co, objs) or b"")
    else:
        am = re.search(rb"/Contents\s*\[(.*?)\]", src, re.S)
        if am:
            for ref in re.findall(rb"(\d+)\s+0\s+R", am.group(1)):
                co = objs.get(int(ref))
                if co:
                    parts.append(decompress_stream(co, objs) or b"")
    return b"\n".join(parts)


def page_resources_src(objs, page):
    m = re.search(rb"/Resources\s+(\d+)\s+0\s+R", page.raw)
    if m:
        ro = objs.get(int(m.group(1)))
        return ro.raw if ro else b""
    m = re.search(rb"/Resources\s*(<<)", page.raw)
    if m:
        start = page.raw.find(b"<<", m.start())
        depth = 0
        i = start
        while i < len(page.raw) - 1:
            if page.raw[i : i + 2] == b"<<":
                depth += 1
                i += 2
                continue
            if page.raw[i : i + 2] == b">>":
                depth -= 1
                i += 2
                if depth == 0:
                    return page.raw[start:i]
                continue
            i += 1
    return b""


def extract_text(path):
    data = open(path, "rb").read()
    objs = find_objects(data)
    expand_object_streams(objs)

    pages = []
    for num in sorted(objs):
        o = objs[num]
        if re.search(rb"/Type\s*/Page\b", o.raw) and b"/Pages" not in o.raw[:80]:
            pages.append(o)
    # order pages by /Kids traversal when possible
    pages = order_pages(objs, pages)

    out_pages = []
    for page in pages:
        res = page_resources_src(objs, page)
        fonts = build_font_map(objs, b"", res)
        content = page_content(objs, page)
        out_pages.append(render_content(content, fonts))
    return out_pages


def order_pages(objs, pages):
    """Try to follow /Pages /Kids order; fall back to object numbering."""
    roots = [o for o in objs.values() if re.search(rb"/Type\s*/Pages\b", o.raw)
             and b"/Parent" not in o.raw]
    ordered = []
    seen = set()

    def walk(o):
        if o is None or o.num in seen:
            return
        seen.add(o.num)
        if re.search(rb"/Type\s*/Pages\b", o.raw):
            km = re.search(rb"/Kids\s*\[(.*?)\]", o.raw, re.S)
            if km:
                for ref in re.findall(rb"(\d+)\s+0\s+R", km.group(1)):
                    walk(objs.get(int(ref)))
        elif re.search(rb"/Type\s*/Page\b", o.raw):
            ordered.append(o)

    # find page tree root via /Root /Pages if available
    root_pages = None
    for o in objs.values():
        if re.search(rb"/Type\s*/Catalog", o.raw):
            m = re.search(rb"/Pages\s+(\d+)\s+0\s+R", o.raw)
            if m:
                root_pages = objs.get(int(m.group(1)))
    if root_pages is not None:
        walk(root_pages)
    if len(ordered) < len(pages):
        for p in sorted(pages, key=lambda x: x.num):
            if p.num not in seen:
                ordered.append(p)
    return ordered or pages


_NUM_RE = re.compile(rb"^-?\d*\.?\d+$")


def _num(b):
    try:
        return float(b)
    except (TypeError, ValueError):
        return 0.0


def render_content(content, fonts):
    """Walk content stream, emit text with newlines on text-position jumps."""
    out = []
    cur_font = None
    in_text = False
    last_y = None
    last_x = None
    stack = []  # list of (kind, bytes) with kind in {name, str, num}

    for kind, val in tokenize(content):
        if kind == "name":
            stack.append(("name", b"/" + val))
            continue
        if kind == "str":
            stack.append(("str", val))
            continue
        if kind == "num":
            stack.append(("num", val))
            continue
        if kind == "delim":
            continue
        if kind != "op":
            continue
        op = val
        nums = [_num(s) for k, s in stack if k == "num"]
        strs = [s for k, s in stack if k == "str"]
        names = [s for k, s in stack if k == "name"]

        if op == b"BT":
            last_x = last_y = None
        elif op == b"ET":
            out.append("\n")
        elif op == b"Tf":
            if names:
                cur_font = fonts.get(names[-1][1:].decode("latin-1"))
        elif op in (b"Td", b"TD"):
            tx, ty = (nums[-2], nums[-1]) if len(nums) >= 2 else (0.0, 0.0)
            if last_y is not None and (abs(ty) > 0.01 or abs(tx) > 20):
                out.append("\n")
            elif last_x is not None and tx > 1.0:
                out.append(" ")
            last_y, last_x = ty, tx
        elif op == b"Tm":
            tx, ty = (nums[-2], nums[-1]) if len(nums) >= 2 else (0.0, 0.0)
            if last_y is not None and abs(ty - last_y) > 0.6:
                out.append("\n")
            elif last_x is not None and tx < last_x - 4:
                out.append("\n")
            last_y, last_x = ty, tx
        elif op == b"T*":
            out.append("\n")
        elif op == b"Tj":
            if strs:
                out.append(decode_text(strs[-1], cur_font))
        elif op == b"TJ":
            out.append("".join(decode_text(s, cur_font) for s in strs))
        elif op == b"'":
            out.append("\n")
            if strs:
                out.append(decode_text(strs[-1], cur_font))
        elif op == b'"':
            out.append("\n")
            if strs:
                out.append(decode_text(strs[-1], cur_font))
        stack = []
    return "".join(out)


if __name__ == "__main__":
    pages = extract_text(sys.argv[1])
    sep = "\n\n===== PAGE {} =====\n\n"
    txt = "".join(sep.format(i + 1) + p for i, p in enumerate(pages))
    if len(sys.argv) > 2:
        open(sys.argv[2], "w", encoding="utf-8").write(txt)
        print(f"pages={len(pages)} chars={len(txt)} -> {sys.argv[2]}")
    else:
        print(txt)
