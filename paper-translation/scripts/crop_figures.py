# -*- coding: utf-8 -*-
"""按图注坐标从 PDF 裁取图件（确定性锚点法，无需图像目视）。
用法:
  python crop_figures.py --pdf 原文.pdf --out figures --dpi 200 \
      --anchors "1:row).;2:reference.;3:Right:;..." [--boxes "6:7:56,300,556,700;..."] \
      [--pdftotext 路径] [--pdftoppm 路径]
anchors: 分号分隔的 图号:图注末词。脚本自动定位 "Figure N." 图注起点（要求该词位于栏首且上方
留白足够，以排除正文行内引用 "…see Figure 7."），以末词 yMax 定下界；同页叠图以上图下界+2pt
为上界，页首图上界取页眉词框 bbox+4pt。坐标(pt)×dpi/72 转像素。
boxes: 分号分隔的 图号:页码:x0,y0,x1,y1（pt），用于末词分词异常/自动定界失败时精确框覆盖，
会跳过该图的锚点法。
退出码非零表示有图未产出（缺图注起点或末词未命中）。"""
import argparse, os, re, shutil, subprocess, sys, tempfile
from statistics import median

from PIL import Image

# MiKTeX 候选路径用环境变量模板，避免写死本机用户名（技能目录会同步到其他机器/账户）；调用时展开。
MIKTEX_TEMPLATES = (
    r"%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64",
    r"%ProgramFiles%\MiKTeX\miktex\bin\x64",
)
WORD_RE = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]+)</word>')
CAPTION_NUM_RE = re.compile(r"^\d+\.$")
# 图注起始行“正常词距”的上限：随页宽缩放（612pt 页约 12.2pt），
# 小于常见分栏中缝留白，避免把并排右栏图注的第一个词接成通栏证据。
CAPTION_WORD_GAP_RATIO = 0.02
CAPTION_MIN_WORD_GAP = 8.0
# 同一视觉行带的 yMin 容差（与 caption_starts 的同行检查一致）。
CAPTION_LINE_Y_TOL = 3.0


def reconfigure(stream):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def positive_int(s):
    """argparse 类型：正整数（--dpi 用；0/负数会让 pdftoppm 失败或产出空图）。"""
    try:
        v = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"应为正整数: {s!r}")
    if v <= 0:
        raise argparse.ArgumentTypeError(f"应为正整数: {s!r}")
    return v


def find_tool(name, explicit):
    if explicit and os.path.exists(explicit):
        return explicit
    miktex = [os.path.join(os.path.expandvars(d), name + ".exe") for d in MIKTEX_TEMPLATES]
    for c in [*miktex, name]:
        try:
            subprocess.run([c, "-v"], capture_output=True, timeout=10)
            return c
        except Exception:  # noqa: BLE001
            continue
    sys.exit(f"未找到 {name}，请用 --{name} 指定路径")


def parse_anchors(raw):
    anchors = {}
    for item in raw.split(";"):
        item = item.strip()
        if not item:
            continue
        try:
            n, tok = item.split(":", 1)
            anchors[int(n)] = tok
        except ValueError:
            sys.exit(f'--anchors 格式应为 "图号:图注末词"（分号分隔），无法解析: {item!r}')
    return anchors


def parse_boxes(raw):
    boxes = {}
    for item in raw.split(";"):
        item = item.strip()
        if not item:
            continue
        try:
            fno, spec = item.split(":", 1)
            pno, box = spec.split(":", 1)
            x0, y0, x1, y1 = [float(v) for v in box.split(",")]
            boxes[int(fno)] = (int(pno), x0, y0, x1, y1)
        except ValueError:
            sys.exit(f'--boxes 格式应为 "图号:页码:x0,y0,x1,y1"（分号分隔），无法解析: {item!r}')
    return boxes


def page_words(pages):
    out = []
    for W, H, body in pages:
        W, H = float(W), float(H)
        ws = [(float(a), float(b), float(c), float(d), t) for a, b, c, d, t in WORD_RE.findall(body)]
        out.append((W, H, sorted(ws, key=lambda w: (w[1], w[0]))))
    return out


def caption_starts(W, words):
    """返回 [(图号, y, x)]：候选图注起点。要求 "Figure" 位于栏首，且上方留白足够（排除行内引用）。"""
    left = [w for w in words if w[2] <= W / 2]
    right = [w for w in words if w[0] >= W / 2]
    left_origin = min((w[0] for w in left), default=0.0)
    right_origin = min((w[0] for w in right), default=W / 2)
    ys = sorted({round(w[1], 1) for w in words})
    pitches = [b - a for a, b in zip(ys, ys[1:]) if 3 < b - a < 60]
    gap = max(14.0, 1.7 * median(pitches)) if pitches else 18.0
    cands = []
    for i, w in enumerate(words[:-1]):
        if w[4] != "Figure" or not CAPTION_NUM_RE.match(words[i + 1][4]):
            continue
        x, y = w[0], w[1]
        fno = int(words[i + 1][4][:-1])
        in_left = x < W / 2
        col = left if in_left else right
        if abs(x - (left_origin if in_left else right_origin)) > 8:
            continue  # 不在栏首（行内引用）
        if any(z[2] <= x + 0.5 and abs(z[1] - y) < 3 for z in col if z is not w):
            continue  # 同一行前面还有词
        above = [z[3] for z in col if z[3] <= y + 0.5 and z[3] > 55]
        if above and y - max(above) < gap:
            continue  # 上方是正文行，不是图与图注之间的留白
        cands.append((fno, round(y, 2), x))
    return cands


def caption_line_spans_midline(W, words, sy, wx):
    """图注起始行是否从 wx 起以正常词距连续跨过 W/2（通栏/单栏整行证据）。

    右栏图注（wx >= W/2）本身不算跨栏。“从 wx 向右”按词 xMin 排序，
    相邻词间距超过随页宽缩放的上限即视为断栏；同行带按 yMin 容差判定。
    """
    if wx >= W / 2:
        return False
    gap = max(CAPTION_MIN_WORD_GAP, W * CAPTION_WORD_GAP_RATIO)
    line = sorted(
        (w for w in words
         if w[0] >= wx - 0.5 and abs(w[1] - sy) <= CAPTION_LINE_Y_TOL),
        key=lambda w: w[0],
    )
    reach = wx
    for w in line:
        if w[0] - reach > gap:
            break
        reach = max(reach, w[2])
        if reach > W / 2:
            return True
    return False


def anchor_bottom(W, words, sy, wx, token):
    """图注末词的 yMax+3。

    仅当图注起始行从 wx 起以正常词距连续跨过页宽中线（通栏，含单栏整行）时，
    才在全页同词候选里取最小 yMax；否则只认同栏候选，无命中返回 None
    （没有跨栏证据时不回退到另一栏）。
    """
    hits = [w for w in words if w[4] == token and w[1] > sy - 2]
    if not hits:
        return None
    if caption_line_spans_midline(W, words, sy, wx):
        return min(w[3] for w in hits) + 3
    in_left = wx < W / 2
    same = [w[3] for w in hits if (w[0] < W / 2) == in_left]
    return min(same) + 3 if same else None


def main():
    reconfigure(sys.stdout)
    reconfigure(sys.stderr)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", default="figures")
    ap.add_argument("--dpi", type=positive_int, default=200, help="渲染 dpi（正整数，默认 200）")
    ap.add_argument("--anchors", default="", help='例: "1:row).;2:reference."')
    ap.add_argument("--boxes", default="", help='精确框覆盖，例: "6:7:56,300,556,700"（图号:页码:x0,y0,x1,y1）')
    ap.add_argument("--pdftotext"); ap.add_argument("--pdftoppm")
    a = ap.parse_args()
    anchors = parse_anchors(a.anchors)
    boxes = parse_boxes(a.boxes)
    if not anchors and not boxes:
        ap.error("至少给 --anchors 或 --boxes")
    pdftotext = find_tool("pdftotext", a.pdftotext)
    pdftoppm = find_tool("pdftoppm", a.pdftoppm)

    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="cropfig-")
    scale = a.dpi / 72.0
    failed = []
    rendered = {}

    def page_image(pno):
        if pno not in rendered:
            prefix = os.path.join(tmp, f"pg{pno}")
            subprocess.run([pdftoppm, "-f", str(pno), "-l", str(pno), "-r", str(a.dpi),
                            "-png", "-singlefile", a.pdf, prefix], check=True)
            rendered[pno] = prefix + ".png"
        return Image.open(rendered[pno])

    try:
        xml = os.path.join(tmp, "bbox.xml")
        subprocess.run([pdftotext, "-enc", "UTF-8", "-bbox", a.pdf, xml], check=True)
        pages = page_words(re.findall(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>',
                                      open(xml, encoding="utf-8", errors="replace").read(), re.S))
        # 精确框覆盖（校验页码与坐标范围，避免静默产出黑图）
        for fno in sorted(boxes):
            pno, x0, y0, x1, y1 = boxes[fno]
            if not 1 <= pno <= len(pages):
                print(f"✘ 图 {fno}: --boxes 页码 {pno} 超出 PDF 页数 {len(pages)}"); failed.append(fno); continue
            W, H, _ = pages[pno - 1]
            if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
                print(f"✘ 图 {fno}: --boxes 坐标越界或顺序错误（页宽 {W:.0f}×高 {H:.0f}pt）"); failed.append(fno); continue
            img = page_image(pno); IW, IH = img.size
            crop = img.crop((int(x0 * scale), int(y0 * scale),
                             min(IW, int(x1 * scale)), min(IH, int(y1 * scale))))
            crop.save(os.path.join(a.out, f"fig{fno}.png"), optimize=True)
            print(f"图 {fno}: p.{pno} [精确框] ({x0:.0f},{y0:.0f})-({x1:.0f},{y1:.0f})pt → {crop.size[0]}x{crop.size[1]}px")
        # 锚点法
        by_page = {}
        for pno, (W, H, words) in enumerate(pages, 1):
            by_page[pno] = caption_starts(W, words)
        plans = {}
        for fno in sorted(anchors):
            if fno in boxes:
                continue
            hit = None
            for pno in sorted(by_page):
                for cand_fno, sy, wx in by_page[pno]:
                    if cand_fno != fno:
                        continue
                    bottom = anchor_bottom(pages[pno - 1][0], pages[pno - 1][2], sy, wx, anchors[fno])
                    if bottom is None:
                        continue
                    hit = (pno, sy, wx, bottom)
                    break
                if hit:
                    break
            if not hit:
                print(f"✘ 图 {fno}: 未找到图注起点或末词 [{anchors[fno]}] 未命中"
                      f"（-bbox 可能把上下标拆开，或用 --boxes 精确框）")
                failed.append(fno)
                continue
            pno, sy, wx, bottom = hit
            plans[fno] = [pno, sy, wx, bottom]
        for pno in sorted({p[0] for p in plans.values()}):
            # 同页多图：按图注起点自上而下排，后面的图以上图下界为上界
            same = sorted((f for f, p in plans.items() if p[0] == pno), key=lambda f: plans[f][1])
            for idx, fno in enumerate(same):
                p = plans[fno]
                _, H, words = pages[pno - 1]
                hb = max([w[3] for w in words if w[1] < 50], default=40)
                if idx == 0:
                    p[2] = max(hb + 4, 44)
                else:
                    p[2] = plans[same[idx - 1]][3] + 2
                if p[3] <= p[2] + 10:
                    print(f"✘ 图 {fno}: 裁框高度异常（top {p[2]:.0f}pt ≥ bottom {p[3]:.0f}pt），请用 --boxes")
                    failed.append(fno)
                    continue
                img = page_image(pno); IW, IH = img.size
                crop = img.crop((0, int(p[2] * scale), IW, min(int(p[3] * scale), IH)))
                crop.save(os.path.join(a.out, f"fig{fno}.png"), optimize=True)
                print(f"图 {fno}: p.{pno} y=[{p[2]:.0f},{p[3]:.0f}]pt → {crop.size[0]}x{crop.size[1]}px")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if failed:
        print(f"\n未产出: {sorted(set(failed))}")
        sys.exit(1)


if __name__ == "__main__":
    main()
