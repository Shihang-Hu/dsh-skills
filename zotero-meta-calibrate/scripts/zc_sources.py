"""权威源获取（Crossref / OpenAlex / arXiv）与「确定性差异提示」。

提示仅用于给校准代理指路，不是最终判定；代理需自行用 web/PDF 核实。
姓名比对遵循两条纪律：
- OpenAlex 用 raw_author_name（出版方原始字符串），display_name 是消歧产物，不可当证据；
- 不做「补全/扩写」方向的建议；只陈述差异。
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

UA = "dsh-zotero-calibrate/1.0 (+https://github.com/deepseek-ai/deepseek-harness)"
HEADERS = {"User-Agent": UA}
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>\[\]?#&]+", re.I)
ARXIV_ABS_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(v\d+)?", re.I)

CORE_TEXT = ("title", "publicationTitle", "volume", "issue", "pages", "date", "DOI")


# ---------- 基础 ----------

def _get(url: str, params: dict | None = None, tries: int = 3) -> Any:
    for i in range(tries):
        req_url = url
        if params:
            req_url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(req_url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"__http_error__": 404}
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(1.5 * (i + 1))
                continue
            return {"__http_error__": e.code}
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if i < tries - 1:
                time.sleep(1.5 * (i + 1))
                continue
            return {"__error__": f"{type(e).__name__}: {e}"}
        except json.JSONDecodeError as e:
            return {"__error__": f"响应不是 JSON：{e}"}
    return {"__error__": "重试耗尽"}


def extract_doi(data: dict) -> str | None:
    d = (data.get("DOI") or "").strip()
    d = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", d, flags=re.I).rstrip(".,;)")
    if d:
        return d
    m = DOI_RE.search(data.get("url") or "")
    if m:
        return m.group(0).rstrip(".,;)")
    m = re.search(r"^\s*DOI:\s*(\S+)", data.get("extra") or "", re.M | re.I)
    return m.group(1).rstrip(".,;)") if m else None


def normalize_doi_text(doi: str) -> str:
    d = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", (doi or "").strip(), flags=re.I)
    return d.rstrip(".,;)").casefold()


def extract_arxiv_id(data: dict) -> str | None:
    aid = re.sub(r"^arxiv:\s*", "", (data.get("archiveID") or "").strip(), flags=re.I)
    if re.match(r"^\d{4}\.\d{4,5}", aid):
        return aid
    m = re.match(r"10\.48550/arXiv\.(.+)", (data.get("DOI") or "").strip(), re.I)
    if m:
        return m.group(1)
    m = ARXIV_ABS_RE.search(data.get("url") or "")
    return (m.group(1) + (m.group(2) or "")) if m else None


def _parts_to_iso(parts: list | None) -> str:
    if not parts or not parts[0]:
        return ""
    vals = [int(x) for x in parts[0] if x is not None]
    if not vals:
        return ""
    if len(vals) == 1:
        return f"{vals[0]:04d}"
    if len(vals) == 2:
        return f"{vals[0]:04d}-{vals[1]:02d}"
    return f"{vals[0]:04d}-{vals[1]:02d}-{vals[2]:02d}"


def norm_text(s: str | None) -> str:
    s = unicodedata.normalize("NFC", s or "")
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip().casefold()


def norm_num(s: str | None) -> str:
    t = (s or "").strip()
    if not t:
        return ""
    return t.lstrip("0") or "0"


def norm_pages(s: str | None) -> str:
    s = (s or "").strip().replace("–", "-").replace("—", "-")
    s = re.sub(r"^[a-z]{1,3}\s*(?=\d)", "", s, flags=re.I)
    return s.casefold()


# ---------- 各源 ----------

def fetch_crossref(doi: str) -> dict | None:
    j = _get(f"https://api.crossref.org/works/{urllib.parse.quote(doi)}")
    if isinstance(j, dict) and ("__http_error__" in j or "__error__" in j):
        code = j.get("__http_error__")
        return {"error": f"Crossref HTTP {code}" if code else str(j.get("__error__"))}
    m = (j or {}).get("message", {})
    authors = []
    for a in m.get("author", []) or []:
        if a.get("family"):
            authors.append({"given": a.get("given", ""), "family": a["family"]})
        elif a.get("name"):
            authors.append({"name": a["name"]})
    out = {
        "title": (m.get("title") or [""])[0],
        "subtitle": (m.get("subtitle") or [""])[0],
        "authors": authors,
        "container": (m.get("container-title") or [""])[0],
        "volume": m.get("volume", ""),
        "issue": m.get("issue", ""),
        "page": m.get("page", "") or m.get("article-number", ""),
        "issued": _parts_to_iso((m.get("issued") or {}).get("date-parts")),
        "published_print": _parts_to_iso((m.get("published-print") or {}).get("date-parts")),
        "published_online": _parts_to_iso((m.get("published-online") or {}).get("date-parts")),
        "type": m.get("type", ""),
        "doi": m.get("DOI", ""),
        "publisher": m.get("publisher", ""),
        "url": m.get("URL", ""),
    }
    return {k: v for k, v in out.items() if v not in ("", [], None, {})}


def fetch_openalex(doi: str) -> dict | None:
    j = _get(f"https://api.openalex.org/works/doi:{urllib.parse.quote(doi)}")
    if isinstance(j, dict) and ("__http_error__" in j or "__error__" in j):
        code = j.get("__http_error__")
        return {"error": f"OpenAlex HTTP {code}" if code else str(j.get("__error__"))}
    w = j or {}
    src = ((w.get("primary_location") or {}).get("source") or {})
    b = w.get("biblio") or {}
    pages = ""
    if b.get("first_page"):
        pages = b["first_page"] + (f"-{b['last_page']}" if b.get("last_page") and b.get("last_page") != b.get("first_page") else "")
    authors = []
    for a in w.get("authorships", []) or []:
        raw = a.get("raw_author_name") or ""
        disp = (a.get("author") or {}).get("display_name") or ""
        authors.append({"raw": raw, "display": disp})
    out = {
        "title": w.get("display_name", ""),
        "authors": authors,
        "source": src.get("display_name", ""),
        "volume": b.get("volume", ""),
        "issue": b.get("issue", ""),
        "page": pages,
        "date": w.get("publication_date", ""),
        "type": w.get("type", ""),
        "doi": w.get("doi", ""),
    }
    return {k: v for k, v in out.items() if v not in ("", [], None, {})}


def fetch_arxiv(arxiv_id: str) -> dict | None:
    import xml.etree.ElementTree as ET

    raw = None
    for attempt in range(2):
        url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
            {"id_list": arxiv_id, "max_results": 1})
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
            break
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
            if attempt == 0:
                time.sleep(2.0)
                continue
            return {"error": "arXiv 请求失败"}
    if raw is None:
        return {"error": "arXiv 请求失败"}
    ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return {"error": "arXiv XML 解析失败"}
    entry = root.find("a:entry", ns)
    if entry is None:
        return {"error": "arXiv 无此 ID"}

    def t(tag: str) -> str:
        el = entry.find(tag, ns)
        return re.sub(r"\s+", " ", (el.text or "")).strip() if el is not None else ""

    out = {
        "title": t("a:title"),
        "authors": [re.sub(r"\s+", " ", (n.text or "")).strip() for n in entry.findall("a:author/a:name", ns)],
        "published": t("a:published")[:10],
        "doi": re.sub(r"^https?://(?:dx\.)?doi\.org/", "", t("a:doi"), flags=re.I),
        "journal_ref": t("x:journal_ref"),
    }
    return {k: v for k, v in out.items() if v not in ("", [], None)}


# ---------- 差异提示 ----------

def _author_names_crossref(src: dict) -> list[str]:
    out = []
    for a in src.get("authors", []):
        if a.get("family"):
            out.append(f"{a.get('given', '')} {a['family']}".strip())
        elif a.get("name"):
            out.append(a["name"])
    return out


def _author_names_openalex(src: dict, *, prefer_raw: bool = True) -> list[str]:
    """OpenAlex 姓名：raw_author_name 是出版方原始串，display_name 是消歧产物，不可当证据。

    默认只取 raw；只要有一位作者缺 raw 就整源不做姓名比对（返回 []），
    既不回退 display，也避免缺项被误报成「作者数量不一致」。
    """
    out = []
    for a in src.get("authors", []):
        name = (a.get("raw") if prefer_raw else a.get("display") or a.get("raw")) or ""
        if not name:
            if prefer_raw:
                return []
            continue
        out.append(name)
    return out


def _item_names(data: dict) -> list[str]:
    out = []
    for c in data.get("creators") or []:
        if c.get("name"):
            out.append(c["name"])
        else:
            out.append(f"{c.get('firstName', '')} {c.get('lastName', '')}".strip())
    return out


def _tokens(s: str) -> list[str]:
    return [t for t in re.split(r"[\s,.\-]+", norm_text(s)) if t]


def _abbrev_match(a: str, b: str) -> bool:
    """缩写/全名风格差异：较短侧必须是单个首字母（如 p ↔ philip、a ↔ anton）。

    不能把任意前缀都算作缩写：Li ↔ Liu、Chen ↔ Cheng、Smith ↔ Smit 是常见姓氏差异，
    应走 kind='diff' 告警，而不是被吞进 style_diffs。
    """
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    return len(shorter) == 1 and shorter.isalpha() and longer.startswith(shorter)


def _token_diff(cur: str, src: str) -> dict | None:
    """逐词比较一个姓名（大小写/标点归一）。

    返回 None 表示一致；否则 kind='style' 表示只是「缩写↔全名」风格差异（不必改写），
    kind='diff' 表示确有词级差异（可能是错误），按需报告。
    """
    c, s = _tokens(cur), _tokens(src)
    if c == s:
        return None
    # 先消掉完全相同的词（多重集）
    left_c: list[str] = []
    left_s = list(s)
    for t in c:
        if t in left_s:
            left_s.remove(t)
        else:
            left_c.append(t)
    if not left_c and not left_s:
        return None
    # 再消掉「缩写 ↔ 全名」的配对
    style = False
    for a in list(left_c):
        for b in list(left_s):
            if _abbrev_match(a, b):
                left_c.remove(a)
                left_s.remove(b)
                style = True
                break
    if not left_c and not left_s:
        return {"kind": "style", "current": cur, "source": src,
                "current_only": [], "source_only": []} if style else None
    if not left_c:
        # 只剩来源多出的词：来源名更完整（缩写→全名），属于风格差异，不必改写
        style = True
    elif not left_s:
        # 只剩库内多出的词：来源没有对应词，疑似错误（如 given 里多出 'bo'）
        style = False
    return {
        "kind": "style" if style else "diff",
        "current": cur,
        "source": src,
        "current_only": left_c if not style else [],
        "source_only": left_s,
    }


def build_hints(data: dict, *, crossref: dict | None, openalex: dict | None) -> dict:
    hints: list[dict] = []

    def add(field: str, note: str, current: str = "", source: str = "", source_name: str = "",
            severity: str = "warn") -> None:
        hints.append({"field": field, "note": note, "current": current, "source": source,
                      "source_name": source_name, "severity": severity})

    # 作者
    styles: list[str] = []
    cur_names = _item_names(data)
    for sname, names in (
        ("crossref", _author_names_crossref(crossref or {})),
        ("openalex", _author_names_openalex(openalex or {})),
    ):
        if not names:
            continue
        if len(names) != len(cur_names):
            add("creators", f"作者数量与 {sname} 不一致", f"{len(cur_names)} 位", f"{len(names)} 位", sname)
            continue
        for i, (c, s) in enumerate(zip(cur_names, names), 1):
            d = _token_diff(c, s)
            if not d:
                continue
            if d["kind"] == "style":
                styles.append(f"第 {i} 位与 {sname} 仅缩写/全名风格差异：{c!r} vs {s!r}")
                continue
            note = f"第 {i} 位作者与 {sname} 有差异"
            if d["current_only"]:
                note += "（库内多出：" + " ".join(d["current_only"]) + "）"
            if d["source_only"]:
                note += "（来源多出：" + " ".join(d["source_only"]) + "）"
            # 库内多出的若只是单字母（中间名首字母之类），先按 info 级别提示
            short_extra = bool(d["current_only"]) and all(len(t) == 1 for t in d["current_only"])
            add("creators", note, d["current"], d["source"], sname, severity="info" if short_extra else "warn")

    # 标题
    cur_t = norm_text(data.get("title"))
    for sname, st in (("crossref", norm_text((crossref or {}).get("title"))), ("openalex", norm_text((openalex or {}).get("title")))):
        if st and cur_t and st != cur_t and not (st in cur_t or cur_t in st):
            add("title", f"标题与 {sname} 不一致", data.get("title", ""), (crossref or {}).get("title", "") if sname == "crossref" else (openalex or {}).get("title", ""), sname)

    # 年份
    m_year = re.match(r"\s*(\d{4})", data.get("date") or "")
    cur_year = m_year.group(1) if m_year else ""
    if cur_year:
        years = {
            "crossref_issued": ((crossref or {}).get("issued") or "")[:4],
            "crossref_print": ((crossref or {}).get("published_print") or "")[:4],
            "crossref_online": ((crossref or {}).get("published_online") or "")[:4],
            "openalex": ((openalex or {}).get("date") or "")[:4],
        }
        years = {k: v for k, v in years.items() if v}
        if years and all(v != cur_year for v in years.values()):
            add("date", "年份与所有来源不一致", data.get("date", ""), " | ".join(f"{k}={v}" for k, v in years.items()))

    # 卷/期/页
    for field, src_key in (("volume", "volume"), ("issue", "issue")):
        cur_v = norm_num(data.get(field))
        cr_v = norm_num((crossref or {}).get(src_key))
        oa_v = norm_num((openalex or {}).get(src_key))
        if cr_v and cur_v and cr_v != cur_v and (not oa_v or oa_v != cur_v):
            add(field, "与 crossref 不一致", str(data.get(field) or ""), str((crossref or {}).get(src_key) or ""), "crossref")
        elif not cur_v and (cr_v or oa_v):
            add(field, "当前为空，来源有值", "", str(cr_v or oa_v))
    cur_p = norm_pages(data.get("pages"))
    cr_p = norm_pages((crossref or {}).get("page"))
    oa_p = norm_pages((openalex or {}).get("page"))
    if cr_p and cur_p and cr_p != cur_p and (not oa_p or oa_p != cur_p):
        add("pages", "与 crossref 不一致", str(data.get("pages") or ""), str((crossref or {}).get("page") or ""), "crossref")
    elif not cur_p and (cr_p or oa_p):
        add("pages", "当前为空，来源有值", "", str(cr_p or oa_p))

    # 期刊名
    cur_j = norm_text(data.get("publicationTitle"))
    for sname, sj in (("crossref", norm_text((crossref or {}).get("container"))), ("openalex", norm_text((openalex or {}).get("source")))):
        if cur_j and sj and cur_j != sj and not (cur_j in sj or sj in cur_j):
            add("publicationTitle", f"期刊名与 {sname} 不一致", data.get("publicationTitle", ""), (crossref or {}).get("container", "") if sname == "crossref" else (openalex or {}).get("source", ""), sname)
            break

    # DOI 一致性（用当前 DOI 取回来源后，核对来源回显的 DOI）
    cur_doi = extract_doi(data) or ""
    for sname, src in (("crossref", crossref), ("openalex", openalex)):
        src_doi = normalize_doi_text((src or {}).get("doi") or "") if isinstance(src, dict) else ""
        if cur_doi and src_doi and normalize_doi_text(cur_doi) != src_doi:
            add("DOI", f"DOI 与 {sname} 不一致", cur_doi, src_doi, sname)

    # 缺失核心字段（仅在确实取到来源数据、且该字段尚无更具体提示时）
    have_src = any(isinstance(s, dict) and "error" not in s and "__http_error__" not in s and "__error__" not in s
                   for s in (crossref, openalex))
    if have_src:
        hinted = {h["field"] for h in hints}
        for f in ("DOI", "date", "volume", "pages"):
            if not str(data.get(f) or "").strip() and f not in hinted:
                add(f, "当前为空（来源可能有值）")
    elif cur_doi:
        # 有 DOI 却没有任何一路取到数据（含 404）：必须可见，不能表现得像「全都对」
        errors = [f"{sname}: {s['error']}" for sname, s in (("crossref", crossref), ("openalex", openalex))
                  if isinstance(s, dict) and s.get("error")]
        if errors:
            add("sources", "Crossref/OpenAlex 都未取到数据，本条未做比对：" + "；".join(errors))

    # 去重（同一字段同一提示只保留一条），保持顺序
    seen: set[tuple[str, str, str]] = set()
    uniq: list[dict] = []
    for h in hints:
        sig = (h["field"], h["note"], h["severity"])
        if sig in seen:
            continue
        seen.add(sig)
        uniq.append(h)
    return {"hints": uniq, "style_diffs": styles}


def gather(data: dict, *, want_arxiv: bool = True) -> dict:
    doi = extract_doi(data)
    aid = extract_arxiv_id(data)
    crossref = fetch_crossref(doi) if doi else None
    openalex = fetch_openalex(doi) if doi else None
    arxiv = fetch_arxiv(aid) if (aid and want_arxiv) else None
    return {"doi": doi, "arxiv_id": aid, "crossref": crossref, "openalex": openalex, "arxiv": arxiv}


def precheck_item(item: dict, *, want_arxiv: bool = True) -> dict:
    data = item.get("data") or {}
    src = gather(data, want_arxiv=want_arxiv)
    hints = build_hints(data, crossref=src.get("crossref"), openalex=src.get("openalex"))
    return {
        "key": item.get("key"),
        "citekey": item.get("citekey", ""),
        "doi": src.get("doi"),
        "arxiv_id": src.get("arxiv_id"),
        "sources": {k: src.get(k) for k in ("crossref", "openalex", "arxiv")},
        **hints,
    }
