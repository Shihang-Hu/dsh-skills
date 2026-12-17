#!/usr/bin/env python
"""DSH skill `zotero-meta-calibrate` 的确定性 IO 工具（stdlib-only）。

子命令：
  export    导出结构化快照（默认最近 24h；--all 全库），含 citekey、PDF 首页文本、可疑提示
  precheck  抓取 Crossref/OpenAlex/arXiv，产出「确定性差异提示」（只指路，不判定）
  apply     把审核通过的提案写回 Zotero（版本锁、citekey 保护、写后校验与回滚日志）
  revert    按 applied-*.json 回滚

约定：citekey 永不修改；不改 extra/tags/relations/citationKey；默认不清空字段
（`--allow-clear` 才可清空白名单字段）；`url` 默认保留用户现值（`--allow-url-change` 才可改/清空）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import zc_bbt  # noqa: E402
import zc_patch  # noqa: E402
import zc_pdf  # noqa: E402
import zc_sources  # noqa: E402
import zc_zotero as zz  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

NON_REGULAR = {"attachment", "note", "annotation"}
PREPRINT_HINT = re.compile(r"arxiv|ssrn|biorxiv|medrxiv|research\s*square|chemrxiv|preprint", re.I)
CJK_SURNAMES = frozenset(
    "lu wang zhou zhang liu chen huang li hu fu shi guo yang guan luo tang deng cao xie xue "
    "wu xu sun ma zhu he gao lin yu zheng fan peng jiang shen han feng dong cheng cai pan yuan "
    "wei su ye song ren ding yao qiu qin meng long duan hou jin pang zhao qian chu jia xia zhong".split()
)
CONFIDENCE_RANK = {"low": 0, "medium": 1, "high": 2}
# 提案的 decision 取值：keep 表示「核对后无需改动」，apply 只写 update。
DECISIONS = {"update", "keep"}


# ---------- 通用 ----------

def now_stamp() -> str:
    """秒级时间戳 + 毫秒尾数，避免同一秒内多次写回互相覆盖日志。"""
    t = time.time()
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) + f"{int(t * 1000) % 1000:03d}"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def csv_set(raw: str | None) -> set[str]:
    return {x.strip() for x in (raw or "").split(",") if x.strip()}


def parse_added(raw: str) -> datetime | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def confirm(prompt: str) -> bool:
    """交互确认。非交互 stdin（如 DSH 工具环境）下 input() 立即抛 EOFError：取消并提示改用 --yes。

    KeyboardInterrupt 不捕获，交由 main 统一处理（退出码 130）。
    """
    try:
        ans = input(prompt).strip().lower()
    except EOFError:
        print("检测到非交互 stdin（DSH 工具环境）：用户确认后请加 --yes；已取消")
        return False
    return ans in ("y", "yes")


# ---------- 可疑提示（启发式，只做筛选） ----------

def swapped_name_warnings(data: dict) -> list[str]:
    out = []
    for i, c in enumerate(data.get("creators") or [], 1):
        first = (c.get("firstName") or "").strip()
        last = (c.get("lastName") or "").strip()
        if not first or not last or c.get("name"):
            continue
        if first.lower() in CJK_SURNAMES and re.search(r"[-\s]", last):
            out.append(f"第 {i} 位疑似姓/名颠倒（firstName={first}，lastName={last}）")
    return out


def suspect_reasons(data: dict) -> list[str]:
    r: list[str] = []
    t = data.get("itemType", "")
    title = (data.get("title") or "").strip()
    creators = data.get("creators") or []
    pub = data.get("publicationTitle") or ""
    url = data.get("url") or ""
    doi = zc_sources.extract_doi(data)
    if not creators:
        r.append("无作者")
    if t in ("journalArticle", "conferencePaper", "preprint") and not doi:
        r.append("缺少 DOI")
    if not data.get("date"):
        r.append("缺少日期")
    if t == "journalArticle" and not pub:
        r.append("缺少期刊名")
    if (t == "journalArticle" and PREPRINT_HINT.search(pub)) or (PREPRINT_HINT.search(url) and t == "journalArticle"):
        r.append("期刊文章疑似预印本")
    if t == "preprint" and doi and not doi.lower().startswith("10.48550/"):
        r.append("预印本带非 arXiv DOI，可能已有正式版")
    if t == "journalArticle" and not (data.get("pages") or "").strip():
        r.append("缺少页码")
    if len(title) > 20 and title == title.upper() and re.search(r"[A-Z]{4,}\s", title):
        r.append("标题全大写")
    if any((c.get("firstName") or "").strip() and not (c.get("lastName") or "").strip() for c in creators):
        r.append("作者姓名拆分异常（有名无姓）")
    r.extend(swapped_name_warnings(data))
    if re.search(r"^\s*DOI:\s*\S+", data.get("extra") or "", re.M | re.I) and not (data.get("DOI") or "").strip():
        r.append("DOI 写在 Extra 而非 DOI 字段")
    return r


# ---------- export ----------

def pick_pdf(children: list[dict]) -> dict | None:
    pdfs = []
    for ch in children:
        d = ch.get("data", {})
        if d.get("itemType") != "attachment":
            continue
        if d.get("linkMode") not in ("imported_file", "imported_url", "linked_file"):
            continue
        ct = (d.get("contentType") or "").lower()
        path = d.get("path") or d.get("filename") or ""
        if ct == "application/pdf" or path.lower().endswith(".pdf"):
            pdfs.append(ch)
    if not pdfs:
        return None
    main = [p for p in pdfs if not re.search(r"supplement|supporting|appendix|\bSI\b",
                                             (p["data"].get("title") or "") + (p["data"].get("filename") or ""), re.I)]
    return (main or pdfs)[0]


def cmd_export(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    scope = "all" if args.all else ("selected" if (args.citekeys or args.keys) else f"added_within_{args.hours}h")
    if args.types:
        scope += f";types={args.types}"
    if args.limit:
        scope += f";limit={args.limit}"
    bbt = zc_bbt.Bbt()
    bbt_ok = bbt.available()
    with zz.ZoteroLocal() as z:
        server_id = z.ping()
        items, library_version = z.top_items()
        items = [it for it in items if (it.get("data") or {}).get("itemType") not in NON_REGULAR]
        total = len(items)

        if args.types:
            want = csv_set(args.types)
            items = [it for it in items if (it.get("data") or {}).get("itemType") in want]
        if args.citekeys or args.keys:
            want_ck = csv_set(args.citekeys)
            want_k = {k.upper() for k in csv_set(args.keys)}
            if want_ck and not bbt_ok:
                print("  ! BBT 不可用：已改用条目 citationKey 字段匹配（可能不全）；建议启用 Better BibTeX")
            ck_map = bbt.citation_keys([it["key"] for it in items]) if want_ck and bbt_ok else {}
            for it in items:
                it["_bbt_ck"] = (ck_map.get(it["key"], "")
                                 or ((it.get("data") or {}).get("citationKey") or "").strip())
            if want_ck:
                items = [it for it in items if it["_bbt_ck"] in want_ck]
            if want_k:
                items = [it for it in items if it["key"].upper() in want_k]

        select_scope = bool(args.all or args.citekeys or args.keys)
        if not select_scope and args.hours is not None:
            since = datetime.now(timezone.utc) - timedelta(hours=args.hours)
            kept = []
            for it in items:
                added = parse_added((it.get("data") or {}).get("dateAdded") or "")
                if added and added >= since:
                    kept.append(it)
            print(f"  时间窗口：最近 {args.hours} 小时新增 → {len(kept)}/{len(items)} 条")
            items = kept
        if args.limit:
            items = items[: args.limit]
        if (args.citekeys or args.keys) and not items:
            print("✘ 选中的条目为 0：检查 --citekeys/--keys 拼写，以及 BBT/citationKey 是否可用")
            return 1

        keys = [it["key"] for it in items]
        ck_map = bbt.citation_keys(keys) if (bbt_ok and keys) else {}
        col_map: dict[str, str] = {}
        try:
            for c in z.collections():
                col_map[c["key"]] = (c.get("data") or {}).get("name", "")
        except zz.ZoteroError:
            pass

        pdf_ok = 0
        pdf_attempts = 0
        for i, it in enumerate(items, 1):
            data = it.get("data") or {}
            it["citekey"] = ck_map.get(it["key"], data.get("citationKey") or "")
            it["suspect_reasons"] = suspect_reasons(data)
            it["collections"] = [col_map.get(k, k) for k in (data.get("collections") or [])]
            if args.no_pdf:
                continue
            pdf_attempts += 1
            try:
                pdf = pick_pdf(z.children(it["key"]))
            except zz.ZoteroError as e:
                it["pdf_error"] = str(e)
                continue
            if not pdf:
                continue
            try:
                path = zz.file_url_to_path(z.file_url(pdf["key"]))
            except (zz.ZoteroError, ValueError) as e:
                it["pdf_error"] = str(e)
                continue
            it["pdf"] = {"path": path, "attachmentKey": pdf["key"]}
            if Path(path).exists():
                try:
                    it["pdf_text"] = zc_pdf.first_pages_text(path, n_pages=args.pdf_pages, max_chars=args.pdf_chars)
                    pdf_ok += 1
                except (OSError, RuntimeError) as e:
                    it["pdf_error"] = str(e)
            if i % 25 == 0 or i == len(items):
                print(f"  PDF 处理 {i}/{len(items)}")
        for it in items:
            it.pop("_bbt_ck", None)

    meta = {
        "exported_at": now_iso(),
        "server_id": server_id,
        "library_version": library_version,
        "zotero_base": zz.DEFAULT_BASE_URL,
        "bbt_available": bbt_ok,
        "count": len(items),
        "library_total": total,
        "scope": scope,
        "pdf_scanned": pdf_attempts,
        "pdf_text_ok": pdf_ok,
    }
    dump_json(out_dir / "snapshot.json", {"meta": meta, "items": items})
    dump_index(out_dir / "index.md", meta, items)
    print(f"\n已导出 {len(items)} 条（全库 {total}）→ {out_dir / 'snapshot.json'}")
    print(f"  PDF 首页文本：{pdf_ok}/{pdf_attempts}")
    suspicious = [it for it in items if it["suspect_reasons"]]
    if suspicious:
        print(f"  启发式可疑 {len(suspicious)} 条：" + ", ".join(f"{it['citekey'] or it['key']}({'/'.join(it['suspect_reasons'])})" for it in suspicious[:20]))
    return 0


def dump_index(path: Path, meta: dict, items: list[dict]) -> None:
    lines = [
        f"# Zotero 导出索引（{meta['exported_at']}）",
        "",
        f"- 范围：{meta['scope']}；条目 {meta['count']}（全库 {meta['library_total']}）；库版本 {meta['library_version']}",
        f"- PDF 首页文本：{meta['pdf_text_ok']}/{meta['pdf_scanned']}",
        "",
        "| citekey | key | 年 | 第一作者 | 标题 | DOI | PDF | 可疑 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for it in items:
        d = it.get("data") or {}
        creators = d.get("creators") or []
        first = ""
        if creators:
            c = creators[0]
            first = c.get("name") or f"{c.get('lastName', '')}, {c.get('firstName', '')}".strip(", ")
        title = (d.get("title") or "").replace("|", "\\|")[:80]
        year = (d.get("date") or "")[:4]
        doi = (d.get("DOI") or "").replace("|", "\\|")
        pdf = "✓" if it.get("pdf_text") else ("path" if it.get("pdf") else "")
        susp = "；".join(it.get("suspect_reasons") or [])
        lines.append(
            f"| {it.get('citekey', '')} | {it['key']} | {year} | {first} | {title} | {doi} | {pdf} | {susp} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------- precheck ----------

NOT_FOUND_MARKERS = ("HTTP 404", "arXiv 无此 ID")


def unavailable_sources(result: dict) -> str:
    """所有尝试过的来源都没取到数据（网络失败或 404）时返回「来源: 错误」描述，否则返回空串。

    fetch_* 把错误转成 {"error": ...} 正常返回、不抛异常；只看顶层 error 时，断网会表现成「全都对」。
    """
    tried = {name: s for name, s in (result.get("sources") or {}).items() if isinstance(s, dict)}
    failed = {name: s["error"] for name, s in tried.items() if s.get("error")}
    if not tried or len(failed) != len(tried):
        return ""
    return "；".join(f"{name}: {text}" for name, text in failed.items())


def is_transport_failure(description: str, *, sources: dict | None = None) -> bool:
    """没取到数据且不是「无此 DOI / 无此 ID」时才算取证失败：404 只提示，不影响退出码。

    有 sources 时逐源检查：一个源 404、另一个源网络失败不能因为前者被整体降格。
    仅传 description 的旧调用按「；」拆开各源错误后同样判断。
    """
    if not description:
        return False
    if sources is not None:
        tried = [s for s in sources.values() if isinstance(s, dict)]
        failed = [s.get("error") for s in tried if s.get("error")]
        if not tried or len(failed) != len(tried):
            return False
        return any(not any(marker in str(err) for marker in NOT_FOUND_MARKERS)
                   for err in failed)
    parts = [part for part in description.split("；") if part.strip()]
    return bool(parts) and any(not any(marker in part for marker in NOT_FOUND_MARKERS)
                               for part in parts)


def cmd_precheck(args: argparse.Namespace) -> int:
    run_dir = Path(args.run).expanduser().resolve()
    snap = load_json(run_dir / "snapshot.json")
    items = snap["items"]
    if args.only:
        want = csv_set(args.only)
        items = [it for it in items if it.get("citekey") in want or it.get("key") in want or it.get("key", "").upper() in {w.upper() for w in want}]
    if args.limit:
        items = items[: args.limit]

    if not items:
        print("✘ 没有匹配的条目（快照为空，或 --only/--limit 未命中）")
        return 1

    results: list[dict] = []
    done = 0

    def work(it: dict) -> dict:
        return zc_sources.precheck_item(it, want_arxiv=not args.no_arxiv)

    with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as ex:
        futs = {ex.submit(work, it): it for it in items}
        for fut in as_completed(futs):
            it = futs[fut]
            done += 1
            try:
                results.append(fut.result())
            except Exception as e:  # noqa: BLE001
                results.append({"key": it.get("key"), "citekey": it.get("citekey", ""), "error": f"{type(e).__name__}: {e}", "hints": []})
            if done % 20 == 0:
                print(f"  预检 {done}/{len(items)}")

    order = {it["key"]: i for i, it in enumerate(items)}
    results.sort(key=lambda r: order.get(r.get("key"), 10 ** 9))
    flagged = [r for r in results if r.get("hints")]
    # 「有告警级差异」只数字段差异；来源没取到数据的提示（field=sources）单独计数
    warns = [r for r in results
             if any(h.get("severity") != "info" and h.get("field") != "sources" for h in r.get("hints", []))]
    no_src = [(r, desc) for r in results if (desc := unavailable_sources(r))]
    hard = [(r, desc) for r, desc in no_src
            if is_transport_failure(desc, sources=r.get("sources"))]
    errors = [r for r in results if r.get("error")]
    no_src_ids = {id(r) for r, _ in no_src}
    error_ids = {id(r) for r in errors}
    hard_ids = {id(r) for r, _ in hard}
    failed_ids = error_ids | hard_ids
    unavailable_ids = error_ids | no_src_ids
    listed = {id(r) for r in warns} | no_src_ids
    info_only = [r for r in flagged if id(r) not in listed]
    out = Path(args.out).expanduser().resolve() if args.out else run_dir
    dump_json(out / "evidence.json", {"meta": {"generated_at": now_iso(), "count": len(results), "flagged": len(flagged),
                                               "warn": len(warns), "source_unavailable": len(unavailable_ids),
                                               "errors": len(errors), "failed": len(failed_ids)}, "items": results})
    err_summary = f"，{len(errors)} 条预检异常" if errors else ""
    print(f"\n预检完成：{len(results)} 条，{len(warns)} 条有告警级差异（{len(flagged)} 条含提示），"
          f"{len(no_src)} 条来源未取到数据{err_summary}（未取到结果合计 {len(unavailable_ids)} 条）"
          f" → {out / 'evidence.json'}")
    for r in errors:
        print(f"  ✗ {r.get('citekey') or r.get('key')}: 预检异常，未完成——{str(r.get('error') or '')[:220]}")
    for r, desc in no_src[:40]:
        print(f"  ✗ {r.get('citekey') or r.get('key')}: 来源未取到数据，本条未做比对——{desc[:220]}")
    for r in warns[:40]:
        notes = "；".join(h["note"] for h in r["hints"] if h.get("severity") != "info")[:220]
        print(f"  - {r.get('citekey') or r.get('key')}: {notes}")
    if len(warns) > 40:
        print(f"  …（其余 {len(warns) - 40} 条见 evidence.json）")
    if info_only:
        print(f"  另有 {len(info_only)} 条仅有 info 级提示（中间名首字母等，一般无需改写）")
    if failed_ids and len(failed_ids) == len(results):
        if errors:
            detail = str(errors[0].get("error") or "")
            print(f"✘ 全部 {len(failed_ids)} 条预检失败（含 {len(errors)} 条预检异常；网络或来源不可用）：{detail[:220]}")
        else:
            print(f"✘ 全部 {len(failed_ids)} 条预检失败（来源全部取证失败，未做比对）：{hard[0][1][:220]}")
        return 1
    return 0


# ---------- 提案读取/校验 ----------

def load_proposals(path: Path) -> list[dict]:
    path = Path(path).expanduser().resolve()
    if path.is_dir():
        proposals: list[dict] = []
        for f in sorted(path.glob("*.json")):
            obj = load_json(f)
            if isinstance(obj, list):
                proposals.extend(obj)
            elif isinstance(obj, dict):
                proposals.append(obj)
        return proposals
    obj = load_json(path)
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict) and "items" in obj:
        return list(obj["items"])
    if isinstance(obj, dict):
        return [obj]
    raise SystemExit(f"无法解析提案文件：{path}")


def select_proposals(proposals: list[dict], *, only: set[str], skip: set[str], min_confidence: str, fields: set[str]) -> list[dict]:
    rank = CONFIDENCE_RANK.get(min_confidence, 0)
    out = []
    kept = 0
    for p in proposals:
        # 提案由人/代理手写：key/citekey 类型不符时跳过该条，不能让 apply 整体 traceback
        raw_key = p.get("key")
        key = raw_key.strip() if isinstance(raw_key, str) else ""
        if not key:
            print(f"  ! 跳过缺少字符串 key 的提案：{str(p)[:80]}")
            continue
        raw_ck = p.get("citekey")
        if raw_ck is not None and not isinstance(raw_ck, str):
            print(f"  ! 忽略非字符串 citekey（{key}）：{raw_ck!r}")
        ck = raw_ck.strip() if isinstance(raw_ck, str) else ""
        if (only and key not in only and ck not in only) or (key in skip or ck in skip):
            continue
        raw_decision = p.get("decision")
        if raw_decision is None:
            decision = "update"
        elif isinstance(raw_decision, str):
            decision = raw_decision.strip().lower()
        else:
            decision = None
        if decision not in DECISIONS:
            print(f"  ! 跳过 decision 非法的提案（{ck or key}）：{raw_decision!r}，应为 update/keep")
            continue
        if decision != "update":
            kept += 1
            continue
        raw_conf = p.get("confidence")
        conf = raw_conf.strip().lower() if isinstance(raw_conf, str) else ""
        if CONFIDENCE_RANK.get(conf, 0) < rank:
            continue
        if fields and not (set((p.get("fields") or {})) & fields or ("creators" in fields and p.get("creators") is not None)):
            continue
        out.append(p)
    if kept:
        print(f"  · decision=keep 的提案 {kept} 条，无需写回（已确认无需改动）")
    return out


def citekey_source_label(keys: list[str], bbt_keys: dict[str, str], api_keys: dict[str, str]) -> str:
    """写后校验输出与日志里的 citekey 来源说明：按实际取到值的来源统计，不按 BBT 是否可用猜。

    BBT 可能可用但 item.citationkey 调用失败/未返回某些 key，此时实际来源是条目自带
    citationKey 字段；混用时两种来源都注明。
    """
    bbt_n = sum(1 for k in keys if (bbt_keys.get(k) or "").strip())
    api_n = sum(1 for k in keys
                if not (bbt_keys.get(k) or "").strip() and (api_keys.get(k) or "").strip())
    if bbt_n and not api_n:
        return "BBT"
    if api_n and not bbt_n:
        return "Zotero citationKey 字段"
    if bbt_n and api_n:
        return "BBT + Zotero citationKey 字段（混合）"
    return "无（无法校验）"


# ---------- apply ----------

def cmd_apply(args: argparse.Namespace) -> int:
    run_dir = Path(args.run).expanduser().resolve() if args.run else None
    snapshot_map: dict[str, dict] = {}
    if run_dir:
        snap = load_json(run_dir / "snapshot.json")
        snapshot_map = {it["key"]: it for it in snap["items"]}
        library_version = snap.get("meta", {}).get("library_version")
    else:
        library_version = None

    proposals = select_proposals(
        load_proposals(Path(args.proposals)), only=csv_set(args.only), skip=csv_set(args.skip),
        min_confidence=args.min_confidence, fields=csv_set(args.fields),
    )
    if not proposals:
        print("没有可用的提案。")
        return 0

    keys = [p["key"] for p in proposals]
    with zz.ZoteroLocal() as z:
        current_items = z.items_by_keys(keys)
        current = {it["key"]: it for it in current_items}
        bbt = zc_bbt.Bbt()
        bbt_ok = bbt.available()
        bbt_pre = bbt.citation_keys(keys) if bbt_ok else {}

        def api_ck(items_by_key: dict[str, dict]) -> dict[str, str]:
            """Zotero 条目自带的 citationKey（BBT 不可用时的 citekey 兜底来源）。"""
            return {k: ((it.get("data") or {}).get("citationKey") or "").strip()
                    for k, it in items_by_key.items()}

        api_pre = api_ck(current)
        pre_ck = {k: (bbt_pre.get(k) or api_pre.get(k, "")) for k in keys}
        citekey_source = citekey_source_label(keys, bbt_pre, api_pre)

        diffs: list[dict] = []
        skipped: list[str] = []
        for p in proposals:
            key = p["key"]
            cur = current.get(key)
            if not cur:
                skipped.append(f"{key}: 条目不存在（可能在 Zotero 中被删除）")
                continue
            pv = p.get("version")
            if not isinstance(pv, int):
                skipped.append(f"{key}: 提案缺少整数 version（必须从导出快照复制；不允许省略）")
                continue
            if snapshot_map:
                snap_item = snapshot_map.get(key)
                if snap_item is None:
                    skipped.append(f"{key}: 不在本次导出快照内，请检查提案与导出批次是否对应")
                    continue
                snap_version = snap_item.get("version")
                if isinstance(snap_version, int) and snap_version != pv:
                    skipped.append(f"{key}: 提案 version {pv} 与快照 {snap_version} 不符，请从快照复制")
                    continue
            cur_ck = pre_ck.get(key, "")
            if p.get("citekey") and cur_ck and p["citekey"] != cur_ck:
                skipped.append(f"{key}: citekey 与提案不符（提案 {p['citekey']}，现在 {cur_ck}）")
                continue
            snap_ck = (snapshot_map.get(key) or {}).get("citekey", "")
            if snap_ck and cur_ck and snap_ck != cur_ck:
                skipped.append(f"{key}: 导出后 citekey 变化（{snap_ck} → {cur_ck}），请重新导出")
                continue
            version = cur.get("version")
            if pv != version:
                skipped.append(f"{key}: 条目在导出后被修改（version {pv} → {version}），请重新导出后校准")
                continue
            try:
                patch, changes, warnings = zc_patch.build_patch(
                    cur.get("data") or {}, {**p, "version": version},
                    allow_type_change=args.allow_type_change, allowed_fields=csv_set(args.fields) or None,
                    allow_clear=args.allow_clear, drop_url_change=not args.allow_url_change,
                )
            except zc_patch.ProposalError as e:
                skipped.append(f"{key}: 提案无效：{e}")
                continue
            if not changes:
                continue
            if not p.get("evidence"):
                warnings.append("提案缺少 evidence（无来源可追溯）：按 §0.4 证据优先，应先补可核对来源再写回；仅警告，不阻断")
            diffs.append({"proposal": p, "patch": patch, "changes": changes, "warnings": warnings,
                          "citekey": cur_ck or p.get("citekey", ""), "old": cur.get("data") or {}})

        if skipped:
            print("跳过的提案：")
            for s in skipped:
                print(f"  ! {s}")
        if not diffs:
            print("没有需要写回的变更。")
            return 0

        print(f"\n可写回：{len(diffs)} 条")
        for d in diffs:
            print(f"  - {d['citekey'] or d['patch']['key']} [{d['proposal'].get('confidence', '')}]: " + "；".join(d["changes"]))
            for w in d["warnings"]:
                print(f"      ! {w}")

        if args.dry_run:
            print("\n[dry-run] 将提交的写请求：")
            print(json.dumps([d["patch"] for d in diffs], ensure_ascii=False, indent=1))
            if not bbt_ok:
                extra = "，已改用 Zotero citationKey 字段兜底" if any(pre_ck.values()) else "，且条目无 citationKey 字段"
                print(f"\n注：BBT 不可用{extra}；已跳过 BBT 渲染校验（见 §7）。")
            unverified = [d for d in diffs if not pre_ck.get(d["patch"]["key"])]
            if unverified:
                print("  ! 以下条目写前取不到 citekey，写后也无法校验："
                      + ", ".join(d["citekey"] or d["patch"]["key"] for d in unverified))
            return 0

        if not args.yes:
            if not confirm(f"\n即将修改 Zotero 中 {len(diffs)} 个条目（citekey/extra/tags 不会动）。继续？[y/N] "):
                print("已取消。")
                return 0

        out_dir = Path(args.out).expanduser().resolve() if args.out else (run_dir or Path.cwd())
        out_dir.mkdir(parents=True, exist_ok=True)
        log_path = out_dir / f"applied-{now_stamp()}.json"
        log: dict[str, Any] = {
            "applied_at": now_iso(),
            "run": str(run_dir) if run_dir else "",
            "proposals": str(Path(args.proposals).expanduser().resolve()),
            "library_version_before": library_version,
            "bbt_available": bbt_ok,
            "citekey_source": citekey_source,
            "status": "pending",
            "results": {"success": {}, "unchanged": {}, "failed": {}},
            "citekey_changed": {},
            "field_issues": {},
            "render_issues": {},
            "render_skipped": {},
            "versions_after": {},
            "items": [],
        }
        for d in diffs:
            old_fields: dict[str, Any] = {}
            for f in d["patch"]:
                if f in ("key", "version"):
                    continue
                if f == "creators":
                    old_fields["creators"] = zc_patch.normalize_creators(d["old"].get("creators"))
                elif f == "itemType":
                    old_fields["itemType"] = d["old"].get("itemType", "")
                else:
                    old_fields[f] = str(d["old"].get(f) or "")
            log["items"].append({
                "key": d["patch"]["key"], "citekey": d["citekey"], "old": old_fields,
                "new": {k: v for k, v in d["patch"].items() if k not in ("key", "version")},
                "warnings": d["warnings"],
            })

        # 先落盘 pending 日志：用户已确认、但尚未写 Zotero。此后任何中断都能看出本次写回范围与旧值。
        try:
            dump_json(log_path, log)
            dump_json(out_dir / "apply-report.json", log)
        except Exception as exc:  # noqa: BLE001 —— 预写盘失败绝不能在 Zotero 已无日志的情况下开始写入
            print(f"✘ 预写日志失败，已在写入 Zotero 前中止：{type(exc).__name__}: {exc}")
            return 1

        results = log["results"]
        try:
            z.ping()
            patches = [d["patch"] for d in diffs]
            results = zz.write_items_chunked(z, patches)
            log["results"] = results
            # 写后校验：重读条目 + citekey + BBT 渲染
            after = {it["key"]: it for it in z.items_by_keys([p["key"] for p in patches])}
            bbt_post = bbt.citation_keys([p["key"] for p in patches]) if bbt_ok else {}
            api_post = api_ck(after)
            post_ck = {k: (bbt_post.get(k) or api_post.get(k, "")) for k in [p["key"] for p in patches]}
            changed_ck = {k: (pre_ck.get(k), post_ck.get(k)) for k in post_ck
                          if pre_ck.get(k) and post_ck.get(k) and pre_ck[k] != post_ck[k]}
            render_issues: dict[str, list[str]] = {}
            render_skipped: dict[str, list[str]] = {}
            field_issues: dict[str, list[str]] = {}
            csl_map = bbt.export_csl_json([post_ck[k] for k in post_ck if post_ck.get(k)]) if bbt_ok else {}
            for d in diffs:
                key = d["patch"]["key"]
                if key not in after:
                    render_skipped.setdefault(key, []).append("写后重读未返回该条目，未做 BBT 渲染校验")
                    continue
                new_data = after[key].get("data") or {}
                bad = []
                for f, v in d["patch"].items():
                    if f in ("key", "version"):
                        continue
                    if f == "itemType":
                        if new_data.get("itemType") != v:
                            bad.append("itemType 未生效")
                    elif f == "creators":
                        if not zc_patch.creators_equal(new_data.get("creators"), v):
                            bad.append("creators 未生效")
                    elif str(new_data.get(f) or "").strip() != str(v).strip():
                        bad.append(f"{f} 未生效（现为 {str(new_data.get(f))[:60]!r}）")
                if bad:
                    field_issues[key] = bad
                ck = post_ck.get(key, "")
                if not bbt_ok:
                    render_skipped.setdefault(key, []).append("BBT 不可用，未做 BBT 渲染校验")
                elif not ck:
                    render_skipped.setdefault(key, []).append("写后无可用 citekey，未做 BBT 渲染校验")
                elif ck not in csl_map:
                    render_skipped.setdefault(key, []).append(
                        "BBT CSL 导出未返回该 citekey（导出失败或遗漏），未做 BBT 渲染校验")
                else:
                    issues = zc_patch.csl_creator_issues(new_data.get("creators"), csl_map[ck])
                    if issues:
                        render_issues[key] = issues
            creator_changed = {d["patch"]["key"] for d in diffs if "creators" in d["patch"]}
            render_blocking = sorted(k for k in render_skipped if bbt_ok and k in creator_changed)
            log.update({
                "status": "written",
                "citekey_changed": changed_ck,
                "field_issues": field_issues,
                "render_issues": render_issues,
                "render_skipped": render_skipped,
                "versions_after": {k: v.get("version") for k, v in after.items()},
            })
            dump_json(log_path, log)
            dump_json(out_dir / "apply-report.json", log)
        except Exception as exc:  # noqa: BLE001 —— 任何中断都要留下可回滚日志
            log["status"] = "failed"
            log["error"] = f"{type(exc).__name__}: {exc}"
            dump_json(log_path, log)
            dump_json(out_dir / "apply-report.json", log)
            print(f"\n✘ 写回中断：{log['error']}")
            print(f"  可能已有部分条目写入！部分日志 → {log_path}")
            print("  可用 revert --log 回滚日志中记录的条目；确认库状态后重新导出、重新校准。")
            return 1

        print(f"\n完成：成功 {len(results['success'])}，无变化 {len(results['unchanged'])}，失败 {len(results['failed'])}")
        for k, v in results["failed"].items():
            print(f"  ✗ {k}: {v}")
        if changed_ck:
            print("\n⚠ citekey 发生变化（与预期不符）：")
            for k, (a, b) in changed_ck.items():
                print(f"  {k}: {a} → {b}")
        elif any(pre_ck.get(k) and post_ck.get(k) for k in post_ck):
            print(f"citekey 校验：未变化 ✓（来源：{citekey_source}）")
        else:
            print("citekey 校验：跳过（BBT 与 citationKey 字段都不可用，写回前后未比对）")
        if field_issues:
            print("\n⚠ 字段写后校验异常：")
            for k, v in field_issues.items():
                print(f"  {k}: " + "；".join(v))
        if render_issues:
            print("\n⚠ BBT 渲染作者名异常（可能导致 .bib 作者字段错误）：")
            for k, v in render_issues.items():
                print(f"  {k}: " + "；".join(v))
        if render_skipped:
            print("\n⚠ BBT 渲染校验未完成（以下条目未做姓名切分校验）：")
            for k, v in render_skipped.items():
                print(f"  {k}: " + "；".join(v))
            if render_blocking:
                print("  写入已成功，但以下 creators 已变更的条目未能校验，按写后校验异常计："
                      + ", ".join(render_blocking))
        if results["failed"]:
            print("\n提示：写回已部分完成；重试时只需为失败条目重新生成提案。")
        print(f"\n回写日志（可回滚）→ {log_path}")
        bad = (bool(results["failed"]) or bool(changed_ck) or bool(field_issues)
               or bool(render_issues) or bool(render_blocking))
        if render_skipped and not bad:
            print(f"\n⚠ 注意：本次退出码 0，但有 {len(render_skipped)} 条未完成 citekey/渲染校验"
                  "（见上方 render_skipped），不得视为已校验。")
        return 1 if bad else 0


# ---------- revert ----------

def _norm_field(f: str, v: Any) -> str:
    """回滚比对用的字段归一化：只处理已知的 Zotero 侧归一化（大小写/连字符/空白）。"""
    s = str(v or "").strip()
    if f == "DOI":
        s = s.casefold()
    elif f in ("pages", "volume", "issue"):
        s = s.replace("–", "-").replace("—", "-").replace(" ", "")
    return s


def build_revert_patch(item_log: dict, cur_data: dict, cur_version: int) -> tuple[dict | None, list[str]]:
    """由 applied-*.json 的一条日志生成回滚 PATCH，只允许白名单字段。

    日志可被人工改过，因此 old 不能直接拼进 PATCH：只接受 zc_patch.ALLOWED_FIELDS 中的
    字符串字段、creators（严格校验，非法整字段忽略）与 itemType；key/version 及其它一切字段忽略，
    并在第二个返回值里列出被忽略的字段名。最后用 assert_patch_safe 兜底。
    返回 (patch, skipped)：patch=None 表示没有任何可写字段。
    """
    key = str(item_log.get("key") or "").strip()
    if not key:
        raise ValueError("日志条目缺少 key")
    skipped: list[str] = []
    patch: dict[str, Any] = {"key": key, "version": cur_version}
    old = item_log.get("old") or {}
    if not isinstance(old, dict):
        return None, ["old"]
    for f, v in old.items():
        if f in ("key", "version"):
            skipped.append(f)
            continue
        if f == "creators":
            if not isinstance(v, list):
                skipped.append(f)
                continue
            try:
                zc_patch.validate_creators(v)  # 与 apply 一致：非法作者项整字段忽略，不许静默丢/降级
            except zc_patch.ProposalError:
                skipped.append(f"{f}（作者项非法）")
                continue
            norm = zc_patch.normalize_creators(v)
            if not norm:  # 与 apply 一致：不写空作者列表（避免误清空作者）
                skipped.append(f)
            elif not zc_patch.creators_equal(cur_data.get("creators"), norm):
                patch["creators"] = norm
            continue
        if f == "itemType":
            if not isinstance(v, str) or not v.strip():
                skipped.append(f)
            elif v.strip() != (cur_data.get("itemType") or ""):
                patch["itemType"] = v.strip()
            continue
        if f not in zc_patch.ALLOWED_FIELDS or not isinstance(v, str):
            skipped.append(f)
            continue
        if _norm_field(f, v) != _norm_field(f, cur_data.get(f)):
            patch[f] = v
    if len(patch) <= 2:
        return None, skipped
    zc_patch.assert_patch_safe(patch)
    return patch, skipped


def cmd_revert(args: argparse.Namespace) -> int:
    log = load_json(Path(args.log).expanduser().resolve())
    raw_items = log.get("items") or []
    # 日志可被人工改过：缺 key 的条目无法定位 Zotero 条目，跳过而不是 KeyError
    items = [it for it in raw_items
             if isinstance(it, dict) and isinstance(it.get("key"), str) and it["key"].strip()]
    if len(items) != len(raw_items):
        print(f"  ! 日志中有 {len(raw_items) - len(items)} 条缺少字符串 key，已跳过")
    if not items:
        print("日志中没有可回滚的条目。")
        return 0
    versions_after = log.get("versions_after") or {}
    with zz.ZoteroLocal() as z:
        keys = [it["key"] for it in items]
        current = {it["key"]: it for it in z.items_by_keys(keys)}
        patches = []
        skipped = 0
        for it in items:
            cur = current.get(it["key"])
            if not cur:
                print(f"  ! {it['key']} 已不存在，跳过")
                skipped += 1
                continue
            cur_data = cur.get("data") or {}
            # 优先用写回后的 version 判断是否被动过（比字符串比对可靠）；旧日志没有该字段时退回字段比对
            expected_version = versions_after.get(it["key"])
            if isinstance(expected_version, int) and cur.get("version") != expected_version:
                print(f"  ! {it['key']} 写回后被再次修改（version {expected_version} → {cur.get('version')}），跳过以免覆盖")
                skipped += 1
                continue
            diverged = []
            for f, v in (it.get("new") or {}).items():
                if f == "creators":
                    if not zc_patch.creators_equal(cur_data.get("creators"), v):
                        diverged.append(f)
                elif _norm_field(f, cur_data.get(f)) != _norm_field(f, v):
                    diverged.append(f)
            if diverged:
                print(f"  ! {it['key']} 当前值与写回记录不符（{', '.join(diverged)}），"
                      f"可能已被后续修改，跳过以免覆盖")
                skipped += 1
                continue
            p, ignored = build_revert_patch(it, cur_data, cur.get("version"))
            if ignored:
                print(f"  ! {it['key']} 日志中的非白名单/非法字段已忽略: {', '.join(ignored)}")
            if p:
                patches.append(p)
            elif ignored:
                skipped += 1
        if not patches:
            print(f"没有需要回滚的条目" + (f"（{skipped} 条因交集/分歧被跳过）" if skipped else "") + "。")
            return 1 if skipped else 0
        print(f"将回滚 {len(patches)} 个条目：")
        for p in patches:
            print(f"  - {p['key']}: " + ", ".join(k for k in p if k not in ("key", "version")))
        if args.dry_run:
            print("\n[dry-run] 写请求：")
            print(json.dumps(patches, ensure_ascii=False, indent=1))
            return 0
        if not args.yes and not confirm("继续？[y/N] "):
            print("已取消。")
            return 0
        results = zz.write_items_chunked(z, patches)
        print(f"回滚完成：成功 {len(results['success'])}，无变化 {len(results['unchanged'])}，失败 {len(results['failed'])}")
        for k, v in results["failed"].items():
            print(f"  ✗ {k}: {v}")
        out_dir = Path(args.out).expanduser().resolve() if args.out else Path(args.log).parent
        dump_json(out_dir / f"reverted-{now_stamp()}.json", {"reverted_at": now_iso(), "results": results})
        return 1 if results["failed"] else 0


# ---------- CLI ----------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="DSH Zotero 元数据校准的确定性 IO：export（快照）→ precheck（取证提示）→ apply（写回）→ revert（回滚）。",
        epilog=(
            "示例：\n"
            "  python zc.py export --out .tmp/zotero-calibrate-20261205-0900\n"
            "  python zc.py apply --proposals .tmp/.../proposals --run .tmp/... --dry-run\n"
            "退出码：0 成功或未检出异常（不代表全部校验已覆盖）；1 失败/校验异常；2 参数错误；130 用户中断。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser(
        "export", help="导出结构化快照（只读）",
        description="导出 Zotero 个人库（users/0）的结构化快照与索引；只读，不修改 Zotero。默认导出最近 24 小时新增。",
        epilog=(
            "示例：\n"
            "  python zc.py export --out .tmp/zotero-calibrate-20261205-0900\n"
            "  python zc.py export --out .tmp/zotero-calibrate-all --all --types journalArticle --no-pdf\n"
            "退出码：0 成功；1 读取失败或 Zotero API 访问失败；2 参数错误。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    e.add_argument("--out", required=True, help="导出目录（必填，如 .tmp/zotero-calibrate-YYYYMMDD-HHMM）")
    e.add_argument("--hours", type=int, default=24,
                   help="只导出最近 N 小时新增的条目（默认 24，不能为负；与 --types 叠加）")
    e.add_argument("--all", action="store_true", help="全库导出（忽略 --hours；与 --types 同用则按类型全库导出）")
    e.add_argument("--types", default="", help="限定条目类型，逗号分隔（如 journalArticle,conferencePaper）；默认不限")
    e.add_argument("--citekeys", default="",
                   help="只导出指定 citekey（逗号分隔；需 BBT，不可用时退回条目 citationKey 字段，可能不全）；给定时 --hours 失效")
    e.add_argument("--keys", default="", help="只导出指定 Zotero item key（逗号分隔）；给定时 --hours 失效")
    e.add_argument("--limit", type=int, default=0, help="最多导出 N 条（默认 0=不限，不能为负；在类型/时间等过滤后截断）")
    e.add_argument("--no-pdf", action="store_true", help="不解析 PDF 附件、不抽取首页文本（默认解析）")
    e.add_argument("--pdf-pages", type=int, default=2, help="抽取 PDF 前 N 页写入 pdf_text（默认 2，须 >=1）")
    e.add_argument("--pdf-chars", type=int, default=6000, help="每篇 PDF 文本的字符上限（默认 6000，须 >=1）")
    e.set_defaults(func=cmd_export)

    p = sub.add_parser(
        "precheck", help="抓取 Crossref/OpenAlex/arXiv，生成差异提示",
        description="抓取 Crossref/OpenAlex/arXiv 原始字段，生成 evidence.json 与确定性差异提示（只指路，不是最终判定）。",
        epilog=(
            "示例：\n"
            "  python zc.py precheck --run .tmp/zotero-calibrate-20261205-0900 --concurrency 4\n"
            "  python zc.py precheck --run .tmp/zotero-calibrate-20261205-0900 --only Lu2021a --no-arxiv\n"
            "退出码：0 已完成（个别条目来源未取到数据或预检异常也为 0，见 ✗ 行与 meta.*）；"
            "1 没有命中条目，或全部条目预检失败（预检异常/非 404 取证失败）；2 参数错误。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--run", required=True, help="export 的目录（必填，读取其中的 snapshot.json）")
    p.add_argument("--out", default="", help="输出目录（默认写到 run 目录）")
    p.add_argument("--concurrency", type=int, default=4,
                   help="并发抓取线程数（默认 4；仅影响速度，不改变结果；小于 1 时按 1 处理）")
    p.add_argument("--limit", type=int, default=0,
                   help="只预检快照中的前 N 条（默认 0=不限，不能为负；在 --only 过滤后截断）")
    p.add_argument("--only", default="", help="只预检这些 key/citekey（逗号分隔）")
    p.add_argument("--no-arxiv", action="store_true", help="不查询 arXiv（默认对能识别 arXiv ID 的条目也查 arXiv）")
    p.set_defaults(func=cmd_precheck)

    a = sub.add_parser(
        "apply", help="写回审核通过的提案（版本锁 + citekey 保护）",
        description="按提案写回审核通过的元数据；建议先 --dry-run 预览。写回带版本锁、citekey 保护、写后校验与可回滚日志。",
        epilog=(
            "示例：\n"
            "  python zc.py apply --proposals .tmp/.../proposals --run .tmp/... --dry-run\n"
            "  python zc.py apply --proposals .tmp/.../proposals --run .tmp/... --yes   # 仅在用户看过 diff 并确认后\n"
            "退出码：0 未检出异常（BBT 不可用或写后无可用 citekey 时 render_skipped 非空仍可能为 0，不代表已校验）；"
            "1 有失败条目、citekey 变化、字段/渲染异常，或写回中断/读取失败；2 参数错误；130 用户中断。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    a.add_argument("--proposals", required=True,
                   help="提案文件或目录（必填；目录读取其中 *.json，每个文件可为单条或一组提案）")
    a.add_argument("--run", default="",
                   help="export 的目录（强烈建议给出：用于快照批次/version/citekey 交叉校验；省略时只与 Zotero 当前值比对）")
    a.add_argument("--out", default="", help="写回日志输出目录（默认 run 目录；无 --run 时为当前目录）")
    a.add_argument("--only", default="", help="只处理这些 key/citekey（逗号分隔）")
    a.add_argument("--skip", default="", help="跳过这些 key/citekey（逗号分隔）")
    a.add_argument("--min-confidence", default="low", choices=["low", "medium", "high"],
                   help="最低 confidence（low/medium/high，默认 low；低于该值的提案不写回）")
    a.add_argument("--fields", default="", help="只写这些字段（逗号分隔；作者列表用 creators）；默认不限字段")
    a.add_argument("--allow-type-change", action="store_true",
                   help="允许按提案 itemType 修改条目类型（默认忽略并告警；高风险 opt-in，可能影响字段与 BBT 渲染）")
    a.add_argument("--allow-clear", action="store_true",
                   help="允许提案用 null 显式清空白名单字段（默认忽略 null；空串始终忽略；高风险 opt-in）")
    a.add_argument("--allow-url-change", action="store_true",
                   help="允许修改或清空库内已有 url（默认保留用户现值：改值/清空均忽略并告警；清空还需 --allow-clear）")
    a.add_argument("--dry-run", action="store_true", help="只读预览：打印将提交的写请求，不写入 Zotero（建议每次先跑）")
    a.add_argument("--yes", action="store_true",
                   help="跳过交互确认直接写入（仅在用户明确同意后使用；非交互环境必须给）")
    a.set_defaults(func=cmd_apply)

    r = sub.add_parser(
        "revert", help="按 applied-*.json 回滚",
        description="按 applied-*.json 回滚已写入的 Zotero 条目；只还原白名单字段，写回后被改过或字段不符的条目会跳过。",
        epilog=(
            "示例：\n"
            "  python zc.py revert --log .tmp/.../applied-20261205-091500123.json --dry-run\n"
            "  python zc.py revert --log .tmp/.../applied-20261205-091500123.json --yes   # 仅在用户确认后\n"
            "退出码：0 回滚成功或无需回滚；1 有失败条目、有跳过且未回滚任何内容、或读取/访问失败；2 参数错误；130 用户中断。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    r.add_argument("--log", required=True, help="要回滚的 applied-*.json 写回日志（必填）")
    r.add_argument("--out", default="", help="reverted-*.json 的输出目录（默认写到日志所在目录）")
    r.add_argument("--dry-run", action="store_true", help="只读预览：打印将提交的回滚写请求，不写入 Zotero（建议先跑）")
    r.add_argument("--yes", action="store_true",
                   help="跳过交互确认直接回滚（仅在用户确认后使用；非交互环境必须给）")
    r.set_defaults(func=cmd_revert)

    args = ap.parse_args(argv)
    if getattr(args, "hours", None) is not None and args.hours < 0:
        ap.error("--hours 不能为负")
    if getattr(args, "limit", None) is not None and args.limit < 0:
        ap.error("--limit 不能为负")
    for name, minimum in (("pdf_pages", 1), ("pdf_chars", 1)):
        value = getattr(args, name, None)
        if value is not None and value < minimum:
            ap.error(f"--{name.replace('_', '-')} 必须 >= {minimum}")
    if getattr(args, "limit", 0) == 0:
        args.limit = None
    try:
        return args.func(args)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"✘ 读取失败（文件不存在或 JSON 损坏）：{e}")
        return 1
    except zz.ZoteroError as e:
        print(f"✘ Zotero 访问失败：{e}")
        return 1
    except KeyboardInterrupt:
        print("\n已中断")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
