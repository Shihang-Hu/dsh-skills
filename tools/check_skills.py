#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""仓库自检：校验每个技能的 DSH 格式、脚本可编译性与 SKILL.md 中的脚本引用。

用法:
  python tools/check_skills.py            # 校验仓库根（自动定位到本文件上一级）
  python tools/check_skills.py --root DIR

校验项（依据 DSH 0.2.x 的 dsh-skill-filesystem 实现）:
  1. 每个技能目录（不含 tools/ 与点开头目录）必须有 SKILL.md；
  2. frontmatter 必须以 --- 开头并有 name、description；name 为 kebab-case 且等于目录名；
  3. description 长度 <= 500（超出会被会话目录截断）；
  4. 只允许 name/description/whenToUse/metadata/disable-model-invocation/user-invocable；
     旧字段 disableModelInvocation/modelInvocable/userInvocable 会导致技能被整体忽略；
  5. scripts/*.py 语法可编译（compile，不执行）；
  6. SKILL.md 里写到的 `scripts/<文件>` 必须真实存在；
  7. scripts/ 下的脚本应在 SKILL.md 里被提到，或被同目录其他脚本 import（否则疑似死脚本，仅提示）。

退出码: 全部通过 0，否则 1。仅用标准库；frontmatter 只解析顶层 key（本仓库不使用块标量）。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MAX_DESCRIPTION = 500
ALLOWED_KEYS = {"name", "description", "whenToUse", "metadata",
                "disable-model-invocation", "user-invocable"}
LEGACY_KEYS = {"disableModelInvocation", "modelInvocable", "userInvocable"}
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
TOP_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):[ \t]*(.*)$")
SCRIPT_REF = re.compile(r"scripts[/\\]([\w.-]+\.py)")


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def parse_frontmatter(text: str) -> dict[str, str] | None:
    """只取顶层 key: value；返回 None 表示没有合法 frontmatter。"""
    m = FRONTMATTER.match(text)
    if not m:
        return None
    fields: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if not line or line[0] in " \t#":
            continue
        km = TOP_KEY.match(line)
        if km:
            fields[km.group(1)] = unquote(km.group(2))
    return fields


def check_skill(skill_dir: Path) -> list[str]:
    issues: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8")
    fields = parse_frontmatter(text)
    if fields is None:
        return ["SKILL.md 缺少 --- 包裹的 YAML frontmatter（该技能不会出现在目录中）"]
    missing = [k for k in ("name", "description") if not fields.get(k)]
    if missing:
        issues.append(f"frontmatter 缺少必填字段: {', '.join(missing)}（该技能不会出现在目录中）")
    name = fields.get("name", "")
    if name and not KEBAB.match(name):
        issues.append(f"name 不是 kebab-case: {name!r}")
    if name and name != skill_dir.name:
        issues.append(f"name ({name!r}) 与目录名 ({skill_dir.name!r}) 不一致")
    description = fields.get("description", "")
    if len(description) > MAX_DESCRIPTION:
        issues.append(f"description {len(description)} 字符 > {MAX_DESCRIPTION}，会话目录会截断")
    for key in fields:
        if key in LEGACY_KEYS:
            issues.append(f"frontmatter 用了旧字段 {key!r}：会导致整个技能被忽略")
        elif key not in ALLOWED_KEYS:
            issues.append(f"未知 frontmatter 字段 {key!r}（DSH 不会使用；如属笔误请删除）")
    scripts = sorted((skill_dir / "scripts").glob("*.py"))
    for script in scripts:
        try:
            compile(script.read_text(encoding="utf-8"), str(script), "exec")
        except SyntaxError as exc:
            issues.append(f"{script.name} 语法错误: {exc}")
    referenced = set(SCRIPT_REF.findall(text))
    existing = {p.name for p in scripts}
    for ref in sorted(referenced - existing):
        issues.append(f"SKILL.md 引用了不存在的脚本 scripts/{ref}")
    imported: set[str] = set()
    for script in scripts:
        for module in re.findall(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)",
                                 script.read_text(encoding="utf-8"), re.M):
            imported.add(module.split(".")[0])
    for script in scripts:
        stem = script.stem
        if stem in imported or re.search(rf"\b{re.escape(stem)}\b", text):
            continue
        issues.append(f"scripts/{script.name} 既未被 SKILL.md 提到也未被其他脚本 import（疑似死脚本）")
    return issues


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="校验 dsh-skills 仓库结构")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    root = Path(args.root).resolve()
    skills = [d for d in sorted(root.iterdir())
              if d.is_dir() and not d.name.startswith(".") and d.name != "tools"]
    if not skills:
        print(f"✘ 在 {root} 下没找到技能目录")
        return 1

    failures = 0
    for skill_dir in skills:
        if not (skill_dir / "SKILL.md").is_file():
            print(f"✘ {skill_dir.name}: 缺少 SKILL.md")
            failures += 1
            continue
        issues = check_skill(skill_dir)
        if issues:
            print(f"✘ {skill_dir.name}: {len(issues)} 项问题")
            for issue in issues:
                print(f"    - {issue}")
            failures += len(issues)
        else:
            print(f"✔ {skill_dir.name}")

    print(f"\n结论: {'全部通过' if failures == 0 else f'{failures} 项未通过'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
