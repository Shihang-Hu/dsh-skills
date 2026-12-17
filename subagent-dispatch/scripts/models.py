#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""校验本机子智能体模型清单 LOCAL_MODELS.md（不入库）；只用标准库，Python 3.11+。

用法: python models.py check [--file PATH] [--routes provider/model ...]
  --file 清单路径（默认 ../LOCAL_MODELS.md）；--routes 线上路由，与清单做集合比对。
格式: Markdown 表，4 列（如 路由 | 计费·配额·网络 | 适用 / 不适用 | 备注（实测日期））；
解析第一张表头含「路由」的表，取路由列每行反引号里的 `provider/model`：写错、重复、列数与
表头不一致都会报出，行顺序即优先级。effort / 上下文 / 输出上限以 list_subagent_models
与 profile 为准，不写进本表；输入模态不设独立列，只按 profile 声明写进「派遣约定」并在备注记实测表现；不写 API key / 账号 / 内网地址。
退出码: 0 无问题；1 清单有问题（含与 --routes 不一致）；2 用法或文件错误。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

DEFAULT_FILE = Path(__file__).resolve().parent.parent / "LOCAL_MODELS.md"
ROUTE_RE = re.compile(r"`([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)`")
SEPARATOR_RE = re.compile(r"\|(?:\s*:?-{3,}:?\s*\|)+")

class ListError(Exception):
    """清单文件缺失、不可读或找不到路由表。"""

def split_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]

def find_table(lines: list[str]) -> tuple[int, int, list[list[str]]]:
    """返回第一张表头含「路由」的表：(路由列下标, 表头列数, 数据行)。"""
    for i, line in enumerate(lines[:-1]):
        if not line.lstrip().startswith("|") or not SEPARATOR_RE.fullmatch(lines[i + 1].strip()):
            continue
        header = split_cells(line)
        col = next((k for k, name in enumerate(header) if name.startswith("路由")), None)
        if col is None:
            continue
        end = i + 2
        while end < len(lines) and lines[end].lstrip().startswith("|"):
            end += 1
        return col, len(header), [split_cells(s) for s in lines[i + 2:end]]
    raise ListError("找不到表头含「路由」的 Markdown 表格")

def parse_routes(text: str) -> tuple[list[str], list[str]]:
    """解析清单：返回 (按清单顺序的路由列表, 问题列表)；找不到路由表时抛 ListError。"""
    route_col, width, rows = find_table(text.replace("\r\n", "\n").split("\n"))
    routes: list[str] = []
    issues: list[str] = []
    seen: set[str] = set()
    for n, row in enumerate(rows, start=1):
        if len(row) != width:
            issues.append(f"第 {n} 行有 {len(row)} 列，表头有 {width} 列")
        cell = row[route_col] if route_col < len(row) else ""
        match = ROUTE_RE.fullmatch(cell)
        if not match:
            issues.append(f"第 {n} 行路由不是反引号包裹的 `provider/model`: {cell!r}")
            continue
        key = f"{match.group(1)}/{match.group(2)}"
        if key in seen:
            issues.append(f"路由重复: {key}")
            continue
        seen.add(key)
        routes.append(key)
    return routes, issues

def cross_check(routes: list[str], online: list[str]) -> list[str]:
    """清单与线上路由做集合比对：缺失、多余各报一条。"""
    listed, live = set(routes), set(online)
    issues = [f"清单有、线上无: {r}" for r in routes if r not in live]
    issues += [f"线上有、清单无: {r}" for r in dict.fromkeys(online) if r not in listed]
    return issues

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="校验本机子智能体模型清单")
    ap.add_argument("command", choices=["check"], help="唯一子命令: check")
    ap.add_argument("--file", default=str(DEFAULT_FILE), help="清单路径（默认 ../LOCAL_MODELS.md）")
    ap.add_argument("--routes", nargs="+", metavar="PROVIDER/MODEL", help="线上路由，空格分隔")
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    try:
        routes, issues = parse_routes(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ListError) as exc:
        print(f"✘ 读取清单失败: {exc}")
        return 2
    if args.routes:
        issues += cross_check(routes, args.routes)
    if issues:
        print("\n".join(f"✘ {issue}" for issue in issues))
        return 1
    suffix = "，与线上路由一致" if args.routes else ""
    print(f"✔ 清单 {args.file}：{len(routes)} 条路由，格式无误{suffix}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
