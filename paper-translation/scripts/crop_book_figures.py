# -*- coding: utf-8 -*-
"""书版（专著/双栏、图居中、图注多种排印风格）图件裁取。
版式参数按页面宽度等比缩放（默认标定值对应 612pt 宽的双栏页），换开本无需改常量。
算法：
  1) pdftotext -bbox 取词级坐标与页面尺寸 → 按 y 聚合成"视觉行带"；
  2) 词对 (Figure, N.M) 锚定图注，按三种排印签名判定（阈值随页面宽度等比缩放）：
     indent(首词≈页面 14–16%、带宽>62%页宽) / margin(首词≈9–13%、带宽>72%页宽) /
     right(首词在栏间中缝、带宽>28%页宽)；
     排除"上一行同栏段≥4 词且同缩进"的续行（防正文行内引用与图注内交叉引用误判；
     ≥4 词门槛用于放过单字图内标签）；
  3) 图注块按"栏内段首词"延展（合并带——同高度左右栏都有词——不干扰）；
  4) pdftoppm 渲染 → 墨迹掩膜(灰度<245 或彩色) → 自图注上方向上做行投影，
     以"空白带超过阈值"定位图面顶（阈值随图注行距自适应，逐级放宽 4 档）；
  5) 裁框：右栏图注先只按右栏扫描与裁切（左栏正文不干扰上界），若图面墨迹跨过
     栏间中缝则判为通栏图、扩到整页宽；其余风格以图面墨迹列范围 ∪ 图注横向范围定左右界；
  6) 边缘扩展循环：只要边缘 2px 内有墨就向外扩（最多 4000 轮）——
     尽量不截断内容；代价是图注末端估计偏短时可能多带数行正文；
  7) 自验：四边 2px 无墨、填充率 ∈ [0.03,0.65]、高度≥40pt。2px 只保证边缘不压内容，
     图内大块空白带仍可能让上界提前（上半图被误裁）且三项自验仍通过，交付前需人工复核。

用法：
  python crop_book_figures.py --pdf ch4.pdf --figs 4.1,4.2 --out figures --prefix ch4
输出：<out>/<prefix>_fig<M>.png（M 为图号 N.M 中的 M）。退出码非零表示有图未产出。"""
import argparse, os, re, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image

# MiKTeX 候选路径用环境变量模板，避免写死本机用户名（技能目录会同步到其他机器/账户）；调用时展开。
MIKTEX_TEMPLATES = (
    r"%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64",
    r"%ProgramFiles%\MiKTeX\miktex\bin\x64",
)

def find_tool(name, explicit=None):
    if explicit and os.path.exists(explicit):
        return explicit
    miktex = [os.path.join(os.path.expandvars(d), name + ".exe") for d in MIKTEX_TEMPLATES]
    for c in (*miktex, name):
        try:
            subprocess.run([c, "-v"], capture_output=True, timeout=15)
            return c
        except Exception:  # noqa: BLE001
            continue
    sys.exit(f"未找到 {name}，请用 --{name} 指定路径")


def positive_int(s):
    """argparse 类型：正整数（--dpi 用；0/负数会让 pdftoppm 失败或产出空图）。"""
    try:
        v = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"应为正整数: {s!r}")
    if v <= 0:
        raise argparse.ArgumentTypeError(f"应为正整数: {s!r}")
    return v


def fig_suffix(figno, log):
    """图号 N.M → 输出名里的 M；无点号时记错误并返回 None。"""
    parts = figno.split(".")
    if len(parts) != 2 or not parts[1]:
        log.append(f"图{figno}: ✘ 图号应形如 4.1（章号.图号）")
        return None
    return parts[1]

def parse_words(pdftotext, pdf, tmp):
    xml = os.path.join(tmp, "bbox.xml")
    subprocess.run([pdftotext, "-enc", "UTF-8", "-bbox", pdf, xml], check=True)
    raw = open(xml, encoding="utf-8", errors="replace").read()
    pages = re.findall(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', raw, re.S)
    out = []
    for w, h, body in pages:
        ws = [(float(a), float(b), float(c), float(d), t) for a, b, c, d, t in
              re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]+)</word>', body)]
        ws.sort(key=lambda x: (round(x[1], 1), x[0]))
        out.append({"width": float(w), "height": float(h), "words": ws})
    return out

def bands(words):
    """同高度词 → 视觉行带 (y0, x0, x1, y1, words)。合并带（左右栏同高）保持原样，
    下游一律用"栏内段"判定，避免击穿朴素行聚类。"""
    bs = []
    for w in words:
        if bs and abs(w[1] - bs[-1][0]) < 4.5:
            bs[-1][1].append(w)
        else:
            bs.append([w[1], [w]])
    return [(b[0], min(w[0] for w in b[1]), max(w[2] for w in b[1]), max(w[3] for w in b[1]),
             sorted(b[1], key=lambda z: z[0])) for b in bs]

REF_WIDTH = 612.0  # 下列版式比例按 612pt 宽的双栏页标定；其它开本按页面宽度等比缩放

def seg(bs_item, style, split=306.0):
    return [w for w in bs_item[4] if (w[0] >= split if style == "right" else w[2] <= split)]

def find_caption(bands_all, figno, page_widths=None):
    """在每页的视觉行带里找 (Figure, N.M) 图注锚点，返回候选（含排印风格）。"""
    cands = []
    for pno, bs in enumerate(bands_all, 1):
        width_pt = (page_widths[pno - 1] if page_widths and pno - 1 < len(page_widths)
                    else REF_WIDTH)
        scale = width_pt / REF_WIDTH
        split = 306.0 * scale
        for bi, (y, x0, x1, y1, ws) in enumerate(bs):
            for j in range(len(ws) - 1):
                if ws[j][4] == "Figure" and ws[j + 1][4].rstrip(".") == figno:
                    wx = ws[j][0]; width = x1 - x0
                    style = None
                    if 84 * scale <= wx <= 97 * scale and width > 380 * scale and wx == x0:
                        style = "indent"
                    elif 54 * scale <= wx <= 82 * scale and width > 440 * scale and wx == x0:
                        style = "margin"
                    elif 306 * scale <= wx <= 324 * scale and (x1 - wx) > 170 * scale and x1 > 500 * scale:
                        rw = [w for w in ws if w[0] >= split]
                        if rw and rw[0][0] == wx:
                            style = "right"
                    if not style:
                        continue
                    prev = [b for b in bs[:bi] if 0 < y - b[3] <= 16 and
                            len(seg(b, style, split)) >= 4 and abs(seg(b, style, split)[0][0] - wx) <= 7]
                    if prev:
                        continue
                    cands.append({"page": pno, "bi": bi, "style": style, "y": y, "x0": wx, "x1": x1})
                    break
    return cands

def cap_block(bs, cand, split=306.0):
    bi = cand["bi"]; x0 = cand["x0"]; style = cand["style"]
    def sf(b):
        s = seg(b, style, split)
        return s[0][0] if s else None
    bottom = bs[bi][3]; pitch = []
    for k in range(bi + 1, len(bs)):
        f = sf(bs[k])
        if bs[k][0] - bs[k - 1][0] > 16 or f is None or abs(f - x0) > 9:
            break
        pitch.append(bs[k][0] - bs[k - 1][0]); bottom = max(bottom, bs[k][3])
    cand["bottom"] = bottom
    cand["pitch"] = float(np.median(pitch)) if pitch else 10.5
    return cand

def render(pdftoppm, pdf, pno, dpi, tmp):
    path = os.path.join(tmp, f"pg{pno}.png")
    if not os.path.exists(path):
        subprocess.run([pdftoppm, "-f", str(pno), "-l", str(pno), "-r", str(dpi), "-png",
                        "-singlefile", pdf, os.path.join(tmp, f"pg{pno}")], check=True)
    a = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
    ink = (a.mean(axis=2) < 245) | ((a.max(axis=2) - a.min(axis=2)) > 12)
    return ink, path

def _page_scale(page_widths, pno):
    """第 pno 页相对标定页宽（612pt）的比例；未知页宽时按 1.0。"""
    width_pt = (page_widths[pno - 1] if page_widths and pno - 1 < len(page_widths)
                else REF_WIDTH)
    return width_pt / REF_WIDTH


def _rows_with_ink(ink, x0_px, x1_px):
    """页面某一横向区间内每行是否存在墨迹。"""
    return ink[:, max(0, x0_px):x1_px].any(axis=1)


def _find_top_row(ink, rows, x0_px, x1_px, cap_top_px, hdr_pt, base_px, S):
    """自图注上方向上做行投影，返回图面顶行像素 y；找不到返回 None。"""
    H = ink.shape[0]
    for thr in (base_px, int(base_px * 1.8), int(base_px * 3.2), int(H * 0.9)):
        tr = None
        blank = 0
        for r in range(max(0, cap_top_px - 2), int((hdr_pt + 4) * S), -1):
            if rows[r]:
                tr = r; blank = 0
            else:
                blank += 1
                if blank > thr:
                    break
        if tr is None:
            continue
        if not ink[max(0, tr - 12):tr - 1, x0_px:x1_px].any() or thr == int(H * 0.9):
            return tr
    return None


def crop_one(figno, bands_all, pdf, out, prefix, dpi, tools, log, page_widths=None):
    S = dpi / 72.0
    cands = [cap_block(bands_all[c["page"] - 1], c,
                       split=306.0 * _page_scale(page_widths, c["page"]))
             for c in find_caption(bands_all, figno, page_widths)]
    if not cands:
        log.append(f"图{figno}: ✘ 未找到图注锚点（检查图号/风格签名）"); return False
    order = {"indent": 0, "margin": 1, "right": 2}
    for c in sorted(cands, key=lambda c: (order[c["style"]], c["page"], c["y"])):
        pno = c["page"]; bs = bands_all[pno - 1]
        ink, src = render(tools["pdftoppm"], pdf, pno, dpi, tools["tmp"])
        H, W = ink.shape
        # 版式坐标按实际页面宽度等比换算：固定页边只在标定开本上成立，换开本会裁掉内容。
        scale = (W / S) / REF_WIDTH if S else 1.0
        left = int(round(56 * scale)); right = int(round(556 * scale))
        split = int(round(306 * scale))
        if c["style"] == "right":
            cx0, cx1 = split, right      # 右栏图注先只扫右栏，避免左栏正文干扰上界
        elif c["x1"] > 360 * scale:
            cx0, cx1 = left, right
        elif c["x0"] < split:
            cx0, cx1 = left, split
        else:
            cx0, cx1 = split, right
        hdr = max([b[3] for b in bs if b[0] < 50 * scale], default=40 * scale)
        cap_top_px = int(c["y"] * S)
        base = max(int(20 * S), int(2.6 * c["pitch"] * S))
        x0_px, x1_px = int(cx0 * S), int(cx1 * S)
        top_row = _find_top_row(ink, _rows_with_ink(ink, x0_px, x1_px),
                                x0_px, x1_px, cap_top_px, hdr, base, S)
        if top_row is not None and c["style"] == "right" and cx0 != left:
            # 通栏判据：图面墨迹跨过栏间中缝时按整页宽裁；否则保持右栏（不并入左栏正文）。
            gutter = ink[top_row:cap_top_px,
                         max(0, int((split - 4) * S)):int((split + 4) * S)]
            if gutter.any():
                cx0 = left
                x0_px = int(cx0 * S)
                top_row = _find_top_row(ink, _rows_with_ink(ink, x0_px, x1_px),
                                        x0_px, x1_px, cap_top_px, hdr, base, S)
        if top_row is None:
            log.append(f"图{figno}: p{pno} [{c['style']}] 上界未定，跳过"); continue
        band = ink[top_row:cap_top_px, x0_px:x1_px]
        xs = np.where(band.any(axis=0))[0]
        xa = x0_px + (int(xs.min()) if len(xs) else 0)
        xb = x0_px + (int(xs.max()) if len(xs) else int(x1_px - x0_px))
        xa = min(xa, int(c["x0"] * S)); xb = max(xb, int(c["x1"] * S))
        y0 = max(0, top_row - 5); y1 = min(H, int((c["bottom"] + 3) * S))
        # 无截断硬保证 + 紧致吸附：四边各保持 2px 净空，逐像素外扩直至满足
        for _ in range(4000):
            moved = False
            if y0 > 0 and ink[y0:y0 + 2, xa:xb].any(): y0 -= 1; moved = True
            if y1 < H and ink[y1 - 2:y1, xa:xb].any(): y1 += 1; moved = True
            if xa > 0 and ink[y0:y1, xa:xa + 2].any(): xa -= 1; moved = True
            if xb < W and ink[y0:y1, xb - 2:xb].any(): xb += 1; moved = True
            if not moved:
                break
        sub = ink[y0:y1, xa:xb]; fill = sub.mean(); h_pt = (y1 - y0) / S
        edge_ok = not (sub[:2].any() or sub[-2:].any() or sub[:, :2].any() or sub[:, -2:].any())
        ok = edge_ok and 0.03 <= fill <= 0.65 and h_pt >= 40
        M = fig_suffix(figno, log)
        if M is None:
            return False
        dst = os.path.join(out, f"{prefix}_fig{M}.png")
        log.append(f"图{figno}: p{pno} [{c['style']}] y[{y0/S:.0f},{y1/S:.0f}]pt {xb-xa}x{y1-y0}px "
                   f"fill={fill:.2f} " + " ".join(k for k, v in
                   (("edge", edge_ok), ("fill", 0.03 <= fill <= 0.65), ("size", h_pt >= 40)) if not v)
                   + ("  ✔" if ok else "  ⚠"))
        if ok:
            Image.open(src).crop((xa, y0, xb, y1)).save(dst, optimize=True)
            return True
    return False

def crop_by_box(figno, spec, pdf, out, prefix, dpi, tools, log, page_count):
    """精确框覆盖：spec='页码:x0,y0,x1,y1'（pt）。用于自动定界失败的疑难图。"""
    S = dpi / 72.0
    M = fig_suffix(figno, log)
    if M is None:
        return False
    try:
        pno, box = spec.split(":", 1)
        pno = int(pno)
        x0, y0, x1, y1 = [float(v) for v in box.split(",")]
    except Exception:  # noqa: BLE001
        log.append(f"图{figno}: ✘ --boxes 格式应为 页码:x0,y0,x1,y1"); return False
    if not 1 <= pno <= page_count:
        log.append(f"图{figno}: ✘ --boxes 页码 {pno} 超出 PDF 页数 {page_count}"); return False
    ink, src = render(tools["pdftoppm"], pdf, pno, dpi, tools["tmp"])
    H, W = ink.shape
    if not (0 <= x0 < x1 and 0 <= y0 < y1 and x1 * S <= W and y1 * S <= H):
        log.append(f"图{figno}: ✘ --boxes 坐标越界或顺序错误（页 {W}x{H}px）"); return False
    dst = os.path.join(out, f"{prefix}_fig{M}.png")
    Image.open(src).crop((int(x0 * S), int(y0 * S), int(x1 * S), int(y1 * S))).save(dst, optimize=True)
    log.append(f"图{figno}: p{pno} [精确框] ({x0},{y0})-({x1},{y1})pt ✔")
    return True

def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--figs", required=True, help="逗号分隔图号，如 4.1,4.2")
    ap.add_argument("--out", default="figures")
    ap.add_argument("--prefix", default=None, help="输出名前缀（如 ch4）；默认取 PDF 文件名")
    ap.add_argument("--dpi", type=positive_int, default=200, help="渲染 dpi（正整数，默认 200）")
    ap.add_argument("--boxes", default="", help='精确框覆盖，如 "4.9:13:312,244,556,320;…"（图号:页码:x0,y0,x1,y1）')
    ap.add_argument("--pdftotext"); ap.add_argument("--pdftoppm")
    a = ap.parse_args()
    prefix = a.prefix or re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(a.pdf))[0])
    os.makedirs(a.out, exist_ok=True)
    figs = [x.strip() for x in a.figs.split(",") if x.strip()]
    if not figs:
        ap.error("--figs 至少给一个图号（如 4.1）")
    override = {}
    for item in a.boxes.split(";"):
        if item.strip():
            try:
                fno, spec = item.split(":", 1)
            except ValueError:
                print(f'--boxes 格式应为 "图号:页码:x0,y0,x1,y1"（分号分隔），无法解析: {item!r}',
                      file=sys.stderr)
                sys.exit(2)
            override[fno.strip()] = spec
    tmp = tempfile.mkdtemp(prefix="bookfig-")
    try:
        tools = {"pdftotext": find_tool("pdftotext", a.pdftotext),
                 "pdftoppm": find_tool("pdftoppm", a.pdftoppm), "tmp": tmp}
        pages = parse_words(tools["pdftotext"], a.pdf, tmp)
        page_widths = [pg["width"] for pg in pages]
        bands_all = [bands(pg["words"]) for pg in pages]  # 每页只算一次
        log, failed = [], []
        extra = sorted(set(override) - set(figs))
        for f in extra:
            log.append(f"图{f}: ! --boxes 给了精确框但 --figs 未列出，已按 --boxes 一并处理")
        figs = figs + extra
        for f in figs:
            if not re.fullmatch(r"\d+\.\d+", f):
                log.append(f"图{f}: ✘ 图号应形如 4.1（章号.图号）")
                failed.append(f)
                continue
            if f in override:
                ok = crop_by_box(f, override[f], a.pdf, a.out, prefix, a.dpi, tools, log, len(pages))
            else:
                ok = crop_one(f, bands_all, a.pdf, a.out, prefix, a.dpi, tools, log, page_widths)
            if not ok:
                failed.append(f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join(log))
    n = len(figs)
    print(f"\n产出 {n - len(failed)}/{n}；未产出: {sorted(set(failed)) if failed else '无'}")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
