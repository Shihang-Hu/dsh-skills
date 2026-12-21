# -*- coding: utf-8 -*-
"""译文结构自检：UTF-8 / 占位残留 / 符号残留 / 标题页码 / 图注格式 / 译注编号与内联引用 / 术语表 / 图片链接 / 参考文献章节 / 数值键。

用法: python check_translation.py 译文.md [更多.md ...] [--keys 关键值1,关键值2,...]
退出码: 全部通过 0，否则 1。

--keys 的每个键按文件逐一匹配（键必须出现在传入的译文里）；多文件 + --keys 直接拒绝，键须取自该篇源文。
"""
import argparse
import io
import os
import re
import sys

# 抽取残留与未完成标记
PLACEHOLDER = [
    (r"TODO", "TODO"), (r"FIXME", "FIXME"), (r"待补", "待补"), (r"【待", "【待"),
    (r"\bCONT\b", "CONT"), (r"[（(]占位[）)]|\[占位\]", "占位"),
]
# H2 固定栏目按整标题（可带可选章节编号）锚定匹配，不做任意子串豁免。
# 只移除“1.”“1.2”“1、”或“1 ”这类章节编号，避免把 "3D ..." 的前缀当成编号。
HEADING_NUMBER_RE = re.compile(r"^\s*\d+(?:\.\d+)*(?:[.、]\s*|\s+)")
REFERENCES_HEADING_RE = re.compile(
    r"^(?:参考文献(?:\s*[（(]\s*REFERENCES\s*[）)])?"
    r"|REFERENCES(?:\s*[（(]\s*参考文献\s*[）)])?)$",
    re.I,
)
NOTES_HEADING_RE = re.compile(r"^译注汇总(?:\s*[（(][^（）()]*[）)])?$")
ORCID_HEADING_RE = re.compile(r"^ORCID(?![A-Za-z0-9])", re.I)
# 私有区（PUA）字符与替换字符：PDF 数学字体抽取出错后未复原的典型残渣
BAD_CHARS = re.compile("[\ue000-\uf8ff\ufffd]")
CAPTION_RE = re.compile(r"^> \*\*图 (\d+(?:\.\d+)?)\*\*\u3000")
# 独立成行的纯文本页码；强调格式会触发 markdownlint MD036
PAGE_MARK_RE = re.compile(r"^\s*[（(]原文 p[^）)\n]+[）)]\s*$")
# 旧式强调页码行（含斜体外句号变体）
PAGE_MARK_UNSAFE_RE = re.compile(r"^\s*[*_]+[（(]原文 p[^）)\n]+[）)][。.]?[*_]+[。.]?\s*$")


def h2_kind(head):
    """按整标题给 H2 分类：'notes' / 'references' / 'orcid'，普通标题返回 None。"""
    title = HEADING_NUMBER_RE.sub("", head.strip(), count=1).strip()
    if NOTES_HEADING_RE.match(title):
        return "notes"
    if REFERENCES_HEADING_RE.match(title):
        return "references"
    if ORCID_HEADING_RE.match(title):
        return "orcid"
    return None


def check_file(path):
    issues = []
    raw = open(path, "rb").read()
    try:
        t = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        return [f"UTF-8 严格解码失败: {e}"], None
    lines = t.splitlines()

    # 占位残留
    for i, ln in enumerate(lines, 1):
        for pat, name in PLACEHOLDER:
            if re.search(pat, ln):
                issues.append(f"L{i} 占位残留 [{name}]: {ln.strip()[:50]}")

    # 私有区/替换字符残留（对应 SKILL.md §2 的符号复原）
    for i, ln in enumerate(lines, 1):
        chars = BAD_CHARS.findall(ln)
        if chars:
            labels = " ".join(f"U+{ord(c):04X}" for c in chars)
            issues.append(f"L{i} 未复原符号残留 [{labels}]: {ln.strip()[:50]}")

    # 页码标注：每个 ## 标题（除豁免项）后 9 行内须有合规的独立纯文本行；隔 ### 不算越界。
    page_format_reported = set()
    for i, ln in enumerate(lines):
        if ln.startswith("## "):
            head = ln[3:]
            if h2_kind(head) is not None:
                continue
            markers = []
            for j in range(i + 1, min(i + 10, len(lines))):
                if re.match(r"^#{1,2} ", lines[j]):
                    break
                if "（原文 p" in lines[j] or "(原文 p" in lines[j]:
                    markers.append((j, lines[j]))
            if any(PAGE_MARK_RE.match(s) for _, s in markers):
                continue
            if markers:
                j, s = markers[0]
                page_format_reported.add(j)
                issues.append(
                    f"L{j + 1} 页码标注格式不合规（独立成行，纯文本）: "
                    f"{s.strip()[:50]}"
                )
            else:
                issues.append(f"L{i + 1} ## 标题缺页码标注: {head[:40]}")

    # 豁免标题不强制标注，但残留的旧式强调页码行仍须报错。
    for j, ln in enumerate(lines):
        if j not in page_format_reported and PAGE_MARK_UNSAFE_RE.match(ln):
            issues.append(
                f"L{j + 1} 页码标注格式不合规（独立成行，纯文本）: "
                f"{ln.strip()[:50]}"
            )

    # 图注格式 + 图号唯一
    captions = {}
    for i, ln in enumerate(lines, 1):
        if ln.startswith("> **图"):
            m = CAPTION_RE.match(ln)
            if not m:
                issues.append(f"L{i} 图注格式异常: {ln.strip()[:40]}")
                continue
            captions.setdefault(m.group(1), []).append(i)
    for fno, at in captions.items():
        if len(at) > 1:
            issues.append(f"图 {fno} 出现 {len(at)} 处图注（行 {', '.join(map(str, at))}）")

    # 译注编号连续 + 正文内联引用可解析
    note_max = 0
    m = re.search(r"^## 译注汇总\s*$", t, re.M)
    if not m:
        issues.append("缺少 ## 译注汇总")
    else:
        seg = t[m.end():]
        nxt = re.search(r"^## ", seg, re.M)
        if nxt:
            seg = seg[:nxt.start()]
        nums = []
        for ln in seg.splitlines():
            mm = re.match(r"^\s*(\d+)\.\s", ln)
            if mm:
                nums.append(int(mm.group(1)))
        if nums and nums != list(range(1, len(nums) + 1)):
            issues.append(f"译注编号不连续: {nums}")
        if not nums:
            issues.append("译注汇总无编号条目")
        note_max = len(nums)
    for i, ln in enumerate(lines, 1):
        for ref in re.findall(r"见译注汇总第\s*(\d+)\s*条", ln):
            n = int(ref)
            if note_max and not 1 <= n <= note_max:
                issues.append(f"L{i} 内联引用「见译注汇总第 {n} 条」越界（共 {note_max} 条）")

    # 参考文献不应收录（§4：一律不译、不收入，仅在译注说明条数与所在页）
    # 标题由 h2_kind 按整标题识别（参考文献 / REFERENCES / 双语形式，可带章节编号）；
    # 只留标题 + 「不收入/未收录」说明（斜体/引用行）不算收录，出现条目内容才报错。
    ref_i = next((i for i, ln in enumerate(lines)
                  if ln.startswith("## ") and h2_kind(ln[3:]) == "references"), None)
    if ref_i is not None:
        entries = []
        for s in lines[ref_i + 1:]:
            if s.startswith("## "):
                break
            s = s.strip()
            if not s:
                continue
            if s[0] in "*>" and any(k in s for k in ("不收入", "未收录", "不译", "保留原文", "略")):
                continue  # 「未收录」说明行
            if set(s) <= {"-", "—", "_"}:
                continue  # 分隔线
            entries.append(s)
        if entries:
            issues.append("收录了参考文献章节正文（§4 要求不译不收，仅在译注里说明条数与所在页）")

    # 术语表
    if "| 英文 | 中译 |" not in t:
        issues.append("缺少术语表表头 | 英文 | 中译 |")

    # 图片链接解析（支持 markdown 的 "路径 title" 与 <带空格路径> 写法；要求相对路径）
    base = os.path.dirname(os.path.abspath(path))
    for i, ln in enumerate(lines, 1):
        for raw in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", ln):
            link = raw.strip()
            if link.startswith("<") and ">" in link:
                link = link[1:link.index(">")]
            elif link.split():
                link = link.split()[0]  # 去掉 title
            if re.match(r"^(?:[A-Za-z]:[\\/]|/|https?://)", link):
                issues.append(f"L{i} 图片应使用相对路径: {link}")
                continue
            if not os.path.exists(os.path.join(base, link)):
                issues.append(f"L{i} 图片链接缺失: {link}")
    return issues, t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--keys", default="", help="逗号分隔的数值/关键值抽查键（须取自本文档源文；只支持单篇）")
    a = ap.parse_args()

    keys = [k.strip() for k in a.keys.split(",") if k.strip()]
    if keys and len(a.files) > 1:
        print("✘ --keys 只支持单篇校验：数值键必须取自该篇源文，请逐篇运行")
        sys.exit(1)
    texts = {}
    fail = 0
    for f in a.files:
        try:
            issues, text = check_file(f)
        except OSError as e:
            print(f"### {f}: 无法读取（{e}）")
            fail += 1
            texts[f] = ""
            continue
        texts[f] = text or ""
        print(f"### {f}: {'通过' if not issues else str(len(issues)) + ' 项问题'}")
        for x in issues:
            print(f"  ✘ {x}")
        fail += len(issues)

    if keys:
        for k in keys:
            hits = sum(t.count(k) for t in texts.values())
            weak = len(k) < 4 or (k.isdigit() and len(k) <= 2)
            if hits == 0:
                print(f"✘ 数值键缺失: {k}")
                fail += 1
            else:
                print(f'  键 "{k}": 命中 {hits} 次')
            if weak:
                note = "；多命中，请人工确认" if hits > 3 else ""
                print(f'⚠ 弱键: "{k}" 命中 {hits} 次，过短易假命中（请换更长、更具体的取值）{note}')
            elif hits > 3:
                print(f'⚠ 多命中: "{k}" 命中 {hits} 次，请人工确认')
        print(f"数值键抽查: {len(keys)} 项（缺失即失败；弱键仅警告，不阻断）")

    print(f"\n结论: {'全部通过' if fail == 0 else f'{fail} 项未通过'}")
    sys.exit(0 if fail == 0 else 1)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    main()
