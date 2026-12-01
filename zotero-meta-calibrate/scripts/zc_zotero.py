"""Zotero 10 本地 API 客户端（stdlib-only）。

读：http://127.0.0.1:23119/api/（无需鉴权）
写：POST users/0/items，需先 POST local/authorize 取得本次运行的 API Key
     （Zotero 会弹窗；勾选「Always Allow」后后续自动授权）
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE_URL = os.environ.get("ZOTERO_BASE_URL", "http://127.0.0.1:23119/api/")
APP_NAME = "DSH Zotero Calibrate"


class ZoteroError(Exception):
    pass


class LocalApiDisabled(ZoteroError):
    def __init__(self) -> None:
        super().__init__(
            "Zotero 本地 API 未开启（HTTP 403）：Zotero → 设置 → 高级 → "
            "勾选「允许此计算机上的其他应用程序与 Zotero 通信」。"
        )


class WriteAuthDenied(ZoteroError):
    pass


class ZoteroLocal:
    def __init__(self, base_url: str | None = None, timeout: float = 120.0) -> None:
        base = (base_url or DEFAULT_BASE_URL).rstrip("/") + "/"
        self.base_url = base
        self.timeout = timeout
        self.server_id: str | None = None

    # ---------- 基础 ----------

    def _req(self, method: str, path: str, *, params: dict | None = None,
             body: bytes | None = None, headers: dict | None = None) -> tuple[bytes, dict]:
        url = self.base_url + path.lstrip("/")
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        hdrs = {"Zotero-API-Version": "3", "User-Agent": "dsh-zotero-calibrate/1.0"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
                sid = r.headers.get("Zotero-Server-ID")
                if sid:
                    self.server_id = sid
                return raw, dict(r.headers)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:400]
            if e.code == 403 and method == "GET":
                raise LocalApiDisabled() from e
            raise ZoteroError(f"{method} {path} -> HTTP {e.code}: {text}") from e
        except urllib.error.URLError as e:
            raise ZoteroError(
                f"{method} {path}: 无法连接本地 API（{e.reason}）。"
                f"请确认 Zotero 正在运行、已开启「允许其他应用通信」，且端口 23119 未被占用。"
            ) from e

    def _json(self, method: str, path: str, **kw) -> object:
        raw, _ = self._req(method, path, **kw)
        return json.loads(raw.decode("utf-8"))

    def close(self) -> None:  # 兼容 with 用法
        pass

    def __enter__(self) -> "ZoteroLocal":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _sid(self) -> str:
        if not self.server_id:
            self.ping()
        if not self.server_id:
            raise ZoteroError("未取得 Zotero-Server-ID（HTTP 响应头缺失）")
        return self.server_id

    # ---------- 读 ----------

    def ping(self) -> str | None:
        _, hdrs = self._req("GET", "")
        self.server_id = hdrs.get("Zotero-Server-ID") or self.server_id
        return self.server_id

    def top_items(self, **params) -> tuple[list[dict], str]:
        req_params = {"format": "json", **params}
        raw, hdrs = self._req("GET", "users/0/items/top", params=req_params)
        self.server_id = hdrs.get("Zotero-Server-ID") or self.server_id
        items = json.loads(raw.decode("utf-8"))
        return items, hdrs.get("Last-Modified-Version", "")

    def items_by_keys(self, keys: list[str]) -> list[dict]:
        """按 itemKey 读取条目，且只返回请求的 key。

        注意：Zotero 本地 API 的 `?itemKey=` 过滤会连带返回该条目的子条目（附件/笔记），
        调用方（apply/revert 的版本与 citekey 校验）不应把子条目当成目标条目，
        因此这里按请求集合过滤。
        """
        wanted = set(keys)
        out: list[dict] = []
        for i in range(0, len(keys), 50):
            chunk = keys[i:i + 50]
            items = self._json("GET", "users/0/items",
                               params={"format": "json", "itemKey": ",".join(chunk)})
            out.extend(it for it in items if it.get("key") in wanted)
        return out

    def children(self, key: str) -> list[dict]:
        return self._json("GET", f"users/0/items/{key}/children", params={"format": "json"})

    def file_url(self, attachment_key: str) -> str:
        raw, _ = self._req("GET", f"users/0/items/{attachment_key}/file/view/url")
        return raw.decode("utf-8", "replace").strip()

    def collections(self) -> list[dict]:
        return self._json("GET", "users/0/collections", params={"format": "json"})

    # ---------- 写 ----------

    def authorize(self) -> str:
        """请求写入授权；返回本次 API Key。用户拒绝则抛 WriteAuthDenied。"""
        body = json.dumps({"appName": APP_NAME}).encode("utf-8")
        try:
            raw, _ = self._req(
                "POST", "local/authorize", body=body,
                headers={"Content-Type": "application/json", "Zotero-Server-ID": self._sid()},
            )
        except ZoteroError as e:
            msg = str(e)
            if "403" in msg:
                raise WriteAuthDenied("Zotero 弹窗中被拒绝写入授权。") from e
            if "429" in msg:
                raise ZoteroError("授权弹窗过于频繁（HTTP 429），请一分钟后再试。") from e
            raise
        j = json.loads(raw.decode("utf-8"))
        return str(j["key"])

    def write_items(self, patches: list[dict], api_key: str) -> dict:
        body = json.dumps(patches, ensure_ascii=False).encode("utf-8")
        headers = {
            "Zotero-API-Key": api_key,
            "Zotero-Server-ID": self._sid(),
            "Content-Type": "application/json",
        }
        raw, _ = self._req("POST", "users/0/items", body=body, headers=headers)
        return json.loads(raw.decode("utf-8"))


def file_url_to_path(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "file":
        raise ZoteroError(f"不是 file:// URL: {url!r}")
    return urllib.request.url2pathname(parsed.path)


def write_items_chunked(z: ZoteroLocal, patches: list[dict], *, log=print) -> dict:
    """申请一次授权后按 50 条分批写；401（key 失效）重授权，412（server-ID 过期）重 ping 后重试一次。"""
    results: dict = {"success": {}, "unchanged": {}, "failed": {}}
    key = z.authorize()
    log("  授权成功")
    for i in range(0, len(patches), 50):
        chunk = patches[i:i + 50]
        try:
            res = z.write_items(chunk, key)
        except ZoteroError as e:
            msg = str(e)
            if "401" in msg:
                key = z.authorize()
            elif "412" in msg:
                # Zotero 重启后旧 Zotero-Server-ID 失效：重新取 server-ID 并重新授权
                log("  Zotero 服务端 ID 已变化（412），重新建立会话")
                z.server_id = None
                z.ping()
                key = z.authorize()
            else:
                raise
            res = z.write_items(chunk, key)
        _merge_results(results, res, chunk)
    return results


def _merge_results(results: dict, res: dict, chunk: list[dict]) -> None:
    sidx = res.get("successIndices") or {}

    def key_of(idx: str, val: object) -> str:
        if idx in sidx:
            return str(sidx[idx])
        if isinstance(val, str) and val:
            return val
        if idx.isdigit() and int(idx) < len(chunk):
            return chunk[int(idx)]["key"]
        return idx
    for kind in ("success", "unchanged", "failed"):
        for idx, val in (res.get(kind) or {}).items():
            key = key_of(str(idx), val)
            if isinstance(val, dict) and kind == "failed":
                val = val.get("message") or f"code {val.get('code')}"
            results[kind][key] = val


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())
