"""提案 → Zotero PATCH：字段白名单、受保护字段、diff、可读描述。纯逻辑，无 I/O。"""
from __future__ import annotations

import re
import unicodedata

# Zotero / Better BibTeX 等管理的字段，绝不写入
# （key / version 是写请求的信封键，不在此列）
FORBIDDEN_FIELDS: frozenset[str] = frozenset({
    "citationKey", "extra", "accessDate", "tags", "relations", "collections",
    "dateAdded", "dateModified", "contentType", "charset", "filename", "linkMode",
    "md5", "mtime", "note", "annotations", "attachments", "children",
})

ALLOWED_FIELDS: frozenset[str] = frozenset({
    "title", "shortTitle", "abstractNote",
    "publicationTitle", "journalAbbreviation", "volume", "issue", "pages", "date",
    "DOI", "url", "ISSN", "ISBN",
    "conferenceName", "proceedingsTitle", "place", "publisher", "organization",
    "series", "seriesTitle", "seriesNumber", "seriesText",
    "language", "edition", "number",
    "bookTitle", "university", "degree", "thesisType",
    "repository", "archiveID", "genre",
})

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.I)


def normalize_doi(doi: str | None) -> str:
    d = (doi or "").strip()
    return DOI_PREFIX_RE.sub("", d).rstrip(".,;)")


def normalize_creators(creators: list[dict] | None) -> list[dict]:
    """统一为 {"creatorType","firstName","lastName"} 或 {"creatorType","name"}（单字段：中文名/机构）。"""
    out: list[dict] = []
    for c in creators or []:
        if not isinstance(c, dict):
            continue
        ct = (c.get("creatorType") or "author").strip() or "author"
        name = (c.get("name") or "").strip()
        if not name and c.get("fieldMode") == 1:
            name = (c.get("lastName") or "").strip()
        if name:
            out.append({"creatorType": ct, "name": name})
            continue
        first = (c.get("firstName") or "").strip()
        last = (c.get("lastName") or "").strip()
        if not first and not last:
            continue
        if not last:
            out.append({"creatorType": ct, "name": first})
        else:
            out.append({"creatorType": ct, "firstName": first, "lastName": last})
    return out


def _canon_creator(c: dict, *, ignore_case: bool = False) -> tuple[str, str]:
    """规范化单个作者用于比较：creatorType 大小写无关，姓名做 NFC + 空白折叠。

    姓名大小写默认保留差异（ignore_case=False）：姓名大小写可能是有意义的数据
    （如德文前缀 von/van 的小写），提案里显式的 `Von Stechow` → `von Stechow`
    必须能被识别为真实变更，否则会被静默丢弃。
    """
    n = c.get("name") or " ".join(x for x in (c.get("firstName", ""), c.get("lastName", "")) if x)
    n = re.sub(r"\s+", " ", unicodedata.normalize("NFC", n)).strip()
    if ignore_case:
        n = n.casefold()
    return (c["creatorType"].casefold(), n)


def creators_equal(a: list[dict] | None, b: list[dict] | None, *,
                   ignore_case: bool = False) -> bool:
    """比较两份作者列表是否相同（顺序敏感）。

    默认区分大小写，因此提案中仅大小写不同的姓名修正会被写回；
    仅当调用方明确希望忽略大小写时才传 ignore_case=True。
    """
    return ([_canon_creator(c, ignore_case=ignore_case) for c in normalize_creators(a)]
            == [_canon_creator(c, ignore_case=ignore_case) for c in normalize_creators(b)])


def display_creators(creators: list[dict] | None, max_names: int = 6) -> str:
    parts = []
    for c in normalize_creators(creators):
        n = c.get("name") or ", ".join(x for x in (c.get("lastName", ""), c.get("firstName", "")) if x)
        if c.get("creatorType", "author") != "author":
            n = f"{n} [{c['creatorType']}]"
        parts.append(n)
    if len(parts) > max_names:
        return "; ".join(parts[:max_names]) + f"; … (+{len(parts) - max_names})"
    return "; ".join(parts)


def describe_creators_change(old: list[dict] | None, new: list[dict] | None) -> str:
    o, n = normalize_creators(old), normalize_creators(new)
    if len(o) != len(n):
        return f"{len(o)} 位 → {len(n)} 位：{display_creators(n)}"
    diffs = []
    for i, (a, b) in enumerate(zip(o, n)):
        if _canon_creator(a) != _canon_creator(b):
            diffs.append(f"第 {i + 1} 位：{display_creators([a])} → {display_creators([b])}")
    return "; ".join(diffs) or display_creators(n)


class ProposalError(Exception):
    pass


def validate_creators(creators: object) -> None:
    """校验提案原始 creators 列表：静默丢弃/降级会改变作者人数或姓名切分，必须 fail-loud。

    - 必须是数组，且每个元素都是 JSON 对象（normalize_creators 会静默跳过非 dict）；
    - 每位作者必须有非空的 lastName 或单字段 name（只有 firstName 会被降级成单字段 name）。
    - creatorType/name/firstName/lastName 可选或 null，出现时必须是字符串（否则 .strip() 会抛
      AttributeError，使单条坏提案击穿 apply/revert）。
    normalize_creators 本身仍保持宽松（它还用于比较 Zotero 现有作者），不做修改。
    """
    if not isinstance(creators, list):
        raise ProposalError("提案 creators 必须是数组")
    for i, c in enumerate(creators, 1):
        if not isinstance(c, dict):
            raise ProposalError(f"提案 creators 第 {i} 位不是 JSON 对象")
        for field in ("creatorType", "name", "firstName", "lastName"):
            value = c.get(field)
            if value is not None and not isinstance(value, str):
                raise ProposalError(f"提案 creators 第 {i} 位 {field} 必须是字符串或 null")
        name = c.get("name")
        last = c.get("lastName")
        has_name = isinstance(name, str) and bool(name.strip())
        has_last = isinstance(last, str) and bool(last.strip())
        if not has_name and not has_last:
            raise ProposalError(
                f"提案 creators 第 {i} 位既无 lastName 也无单字段 name（仅 firstName）："
                "请提供 lastName 或单字段 name 后重试"
            )


def build_patch(current: dict, proposal: dict, *, allow_type_change: bool = False,
                allowed_fields: set[str] | None = None,
                drop_url_change: bool = True,
                allow_clear: bool = False) -> tuple[dict, list[str], list[str]]:
    """按提案生成 PATCH。返回 (patch, 变更描述列表, 警告列表)。

    proposal 支持的键：fields{field: new}, creators（完整新列表）, itemType, evidence, confidence, notes。
    字段值为 null 表示"显式清空"：仅当 allow_clear=True（CLI --allow-clear）时才提交空串，
    否则忽略并告警；缺省字段与空串一律忽略（默认不清空）。url 默认保留用户现值：
    改值/清空均忽略并告警，需 drop_url_change=False（CLI --allow-url-change）才提交。
    """
    if not isinstance(proposal, dict):
        raise ProposalError("提案必须是 JSON 对象")
    # 提案由人/代理手写：类型不符时按提案无效跳过，不能让 apply 整体 traceback
    raw_key = proposal.get("key")
    if not isinstance(raw_key, str) or not raw_key.strip():
        raise ProposalError("提案缺少字符串 key")
    key = raw_key.strip()
    if key != current.get("key"):
        raise ProposalError(f"提案 key={key} 与条目不符（{current.get('key')}）")
    version = proposal.get("version")
    if not isinstance(version, int):
        raise ProposalError("提案缺少整数 version（从导出快照复制）")

    warnings: list[str] = []
    changes: list[str] = []
    patch: dict = {"key": key, "version": version}

    cur_type = current.get("itemType", "")
    raw_type = proposal.get("itemType")
    if raw_type is not None and not isinstance(raw_type, str):
        raise ProposalError("提案 itemType 必须是字符串")
    target_type = (raw_type or cur_type).strip()
    if target_type and target_type != cur_type:
        if not allow_type_change:
            warnings.append(f"建议改条目类型 {cur_type} → {target_type}，未启用 --allow-type-change，已忽略")
        else:
            patch["itemType"] = target_type
            changes.append(f"itemType: {cur_type} → {target_type}")

    fields = proposal.get("fields") or {}
    if not isinstance(fields, dict):
        raise ProposalError("提案 fields 必须是对象")
    for f, raw in fields.items():
        if not isinstance(f, str):
            continue
        if f in FORBIDDEN_FIELDS:
            warnings.append(f"忽略受保护字段 {f}")
            continue
        if f not in ALLOWED_FIELDS:
            warnings.append(f"忽略白名单外字段 {f}")
            continue
        if allowed_fields and f not in allowed_fields:
            warnings.append(f"忽略未启用的字段 {f}（--fields 限制）")
            continue
        old = str(current.get(f) or "").strip()
        if raw is None:  # 显式清空：必须同时启用 --allow-clear（两道闸）
            if f == "url" and drop_url_change and old:
                warnings.append("url 清空默认忽略（保留用户现值）；确需清空请加 --allow-url-change --allow-clear")
                continue
            if not allow_clear:
                warnings.append(f"字段 {f} 请求清空（null），未启用 --allow-clear，已忽略")
                continue
            if not old:
                continue  # 已经是空值，无需写回
            patch[f] = ""
            changes.append(f"{f}: {old[:80]} → (清空)")
            continue
        new = str(raw).strip()
        if not new:
            warnings.append(f"字段 {f} 为空串，已忽略（如需清空请写 null 并加 --allow-clear）")
            continue
        if f == "url" and drop_url_change and old:
            warnings.append("url 改值默认忽略（保留用户现值）；确需修改请加 --allow-url-change")
            continue
        if f == "DOI" and normalize_doi(old) == normalize_doi(new) and old:
            continue
        if old == new:
            continue
        patch[f] = new
        changes.append(f"{f}: {old[:80] if old else '(空)'} → {new[:120]}")

    creators = proposal.get("creators")
    if creators is not None:
        if allowed_fields is not None and "creators" not in allowed_fields:
            warnings.append("忽略作者列表（--fields 未包含 creators）")
        else:
            validate_creators(creators)
            new_c = normalize_creators(creators)
            cur_c = normalize_creators(current.get("creators"))
            if not new_c:
                warnings.append("提案作者列表为空，已忽略（不会清空作者）")
            elif not creators_equal(cur_c, new_c):
                patch["creators"] = new_c
                changes.append("creators: " + describe_creators_change(cur_c, new_c))

    assert_patch_safe(patch)
    return patch, changes, warnings


def assert_patch_safe(patch: dict) -> None:
    bad = FORBIDDEN_FIELDS.intersection(patch)
    if bad:
        raise ProposalError(f"PATCH 含受保护字段，已拒绝: {sorted(bad)}")
    if "key" not in patch or "version" not in patch:
        raise ProposalError("PATCH 缺少 key/version")
    for k, v in patch.items():
        if k in ("key", "version", "itemType", "creators"):
            continue
        if not isinstance(v, str):
            raise ProposalError(f"字段 {k} 的值必须是字符串")


def _norm_name(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip().casefold()


def csl_creator_issues(item_creators: list[dict] | None, csl_item: dict | None) -> list[str]:
    """比较库内 creators 与 Better CSL JSON 渲染出的 author/editor，发现姓名切分/编码异常。

    CSL 数据来自同一库，正常情况下应与库内完全一致；不一致说明 BBT 对姓名切分有问题，或
    库内数据本身有问题（例如 firstName 含多 token 被 BBT 拆进 family）。

    CSL 对 `von`/`van`/`de` 等前缀使用 `non-dropping-particle` 字段（family 只放主干姓氏），
    比较时要把粒子拼回 family，否则会把正常的粒子姓名误报为切分异常。
    """
    issues: list[str] = []
    cur = normalize_creators(item_creators)
    for role in ("author", "editor"):
        cur_role = [c for c in cur if c.get("creatorType", "author") == role]
        csl_role = [c for c in ((csl_item or {}).get(role) or []) if isinstance(c, dict)]
        if len(cur_role) != len(csl_role):
            issues.append(f"{role} 数量：库内 {len(cur_role)} 位，CSL 渲染 {len(csl_role)} 位")
            continue
        for i, (c, s) in enumerate(zip(cur_role, csl_role), 1):
            got_fam = (s.get("family") or s.get("literal") or "").strip()
            particle = (s.get("non-dropping-particle") or "").strip()
            if particle and got_fam and not got_fam.casefold().startswith(particle.casefold() + " "):
                got_fam = f"{particle} {got_fam}"
            got_giv = (s.get("given") or "").strip()
            want_fam = c["name"] if c.get("name") else c.get("lastName", "")
            want_giv = "" if c.get("name") else c.get("firstName", "")
            if _norm_name(want_fam) != _norm_name(got_fam) or _norm_name(want_giv) != _norm_name(got_giv):
                issues.append(
                    f"{role} 第 {i} 位切分不一致：库内 family/given={want_fam!r}/{want_giv!r}，"
                    f"CSL={got_fam!r}/{got_giv!r}"
                )
    return issues
