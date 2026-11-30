"""Better BibTeX JSON-RPC（只读）：citekey 读取、Better CSL JSON 导出（用于写后姓名渲染校验）。"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

DEFAULT_RPC_URL = os.environ.get("BBT_RPC_URL", "http://127.0.0.1:23119/better-bibtex/json-rpc")


class BbtError(Exception):
    pass


class Bbt:
    def __init__(self, url: str | None = None, timeout: float = 30.0) -> None:
        self.url = url or DEFAULT_RPC_URL
        self.timeout = timeout

    def _call(self, method: str, params: list) -> object | None:
        body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode("utf-8")
        req = urllib.request.Request(
            self.url, data=body, method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                j = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError) as e:
            raise BbtError(f"BBT RPC {method} 失败: {e}") from e
        if "error" in j:
            raise BbtError(f"BBT RPC {method} 错误: {j['error']}")
        return j.get("result")

    def available(self) -> bool:
        try:
            return self._call("user.groups", []) is not None
        except BbtError:
            return False

    def citation_keys(self, keys: list[str]) -> dict[str, str]:
        if not keys:
            return {}
        try:
            res = self._call("item.citationkey", [list(keys)])
        except BbtError:
            return {}
        out: dict[str, str] = {}
        if isinstance(res, dict):
            for k, v in res.items():
                if v:
                    out[str(k)] = str(v)
        return out

    def export_csl_json(self, citekeys: list[str]) -> dict[str, dict]:
        """Better CSL JSON 导出：干净 Unicode 的 author/editor 列表，用于写后姓名渲染校验。

        返回 {citekey: CSL 条目}。比解析 BibTeX 稳定（无 LaTeX 转义、无重音宏、按角色分字段）。
        """
        if not citekeys:
            return {}
        try:
            res = self._call("item.export", [list(citekeys), "Better CSL JSON"])
        except BbtError:
            return {}
        if isinstance(res, str):
            try:
                data = json.loads(res)
            except json.JSONDecodeError:
                return {}
        elif isinstance(res, list):
            data = res
        else:
            return {}
        out: dict[str, dict] = {}
        for entry in data:
            if isinstance(entry, dict) and entry.get("id"):
                out[str(entry["id"])] = entry
        return out

