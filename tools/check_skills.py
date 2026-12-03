#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""仓库自检：校验每个技能的 DSH 格式、脚本可编译性、脚本引用与 README 覆盖。

用法:
  python tools/check_skills.py            # 校验仓库根（自动定位到本文件上一级）
  python tools/check_skills.py --root DIR
  python tools/check_skills.py --tests    # 额外运行各技能 scripts/ 下的单测

校验项（依据 DSH 0.2.2-rc.5 的 dsh-skill-filesystem 实现，0.2.x 通用）:
  1. 每个技能目录（不含 tools/ 与点开头目录）必须有 SKILL.md；
  2. frontmatter 必须以 --- 开头并有 name、description；name 为 kebab-case 且等于目录名；
  3. description 长度 <= 500（超出会被会话目录截断）；
  4. 只允许 name/description/whenToUse/metadata/disable-model-invocation/user-invocable；
     旧字段 disableModelInvocation/modelInvocable/userInvocable 会导致技能被整体忽略；
     其它未知字段 DSH 会忽略，这里提示以排除笔误；
  5. scripts/*.py 语法可编译（compile，不执行）；
  6. SKILL.md 里写到的 `scripts/<文件>` 必须真实存在；
  7. scripts/ 下的脚本应在 SKILL.md 里被提到，或被同目录其他脚本 import（否则疑似死脚本；
     test_*.py 是单测，豁免此项）；
  8. README.md 的技能表须覆盖全部技能，且不链接不存在的技能；
  9. 被检查的文本文件（SKILL.md、scripts/*.py）必须是合法 UTF-8，否则只报问题而不崩溃。
  --tests 时额外运行各技能 scripts/ 下的 unittest discover（纯本地；需该技能依赖已安装），
  且每个技能的 test_*.py 必须至少收集到 1 个测试（防止测试写坏后静默通过）。

退出码: 全部通过 0，否则 1。仅用标准库；frontmatter 只解析顶层 key（本仓库不使用块标量）。
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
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
README_LINK = re.compile(r"\]\((?:\./)?([\w.-]+)/SKILL\.md\)")
TEST_FILE = re.compile(r"^test_.*\.py$")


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
    try:
        text = skill_md.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [f"SKILL.md 不是合法 UTF-8，DSH 无法加载: {exc}"]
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
    sources: dict[Path, str] = {}
    for script in scripts:
        try:
            source = script.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            issues.append(f"{script.name} 不是合法 UTF-8，无法编译: {exc}")
            continue
        sources[script] = source
        try:
            compile(source, str(script), "exec")
        except SyntaxError as exc:
            issues.append(f"{script.name} 语法错误: {exc}")
    referenced = set(SCRIPT_REF.findall(text))
    existing = {p.name for p in scripts}
    for ref in sorted(referenced - existing):
        issues.append(f"SKILL.md 引用了不存在的脚本 scripts/{ref}")
    imported: set[str] = set()
    for source in sources.values():
        for module in re.findall(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)",
                                 source, re.M):
            imported.add(module.split(".")[0])
    for script in scripts:
        if TEST_FILE.match(script.name):
            continue
        stem = script.stem
        if stem in imported or re.search(rf"\b{re.escape(stem)}\b", text):
            continue
        issues.append(f"scripts/{script.name} 既未被 SKILL.md 提到也未被其他脚本 import（疑似死脚本）")
    return issues


def check_readme(root: Path, skill_names: set[str]) -> list[str]:
    """README 技能表须覆盖全部技能目录，且不链接不存在的技能。"""
    readme = root / "README.md"
    if not readme.is_file():
        return ["仓库根缺少 README.md"]
    linked = set(README_LINK.findall(readme.read_text(encoding="utf-8")))
    issues: list[str] = []
    for name in sorted(skill_names - linked):
        issues.append(f"README.md 技能表未列出技能 {name!r}")
    for name in sorted(linked - skill_names):
        issues.append(f"README.md 链接了不存在的技能目录 {name!r}")
    return issues


def run_tests(skill_dir: Path, timeout: int = 600) -> tuple[bool, str]:
    """运行该技能 scripts/ 下的单测；无单测时视为通过。"""
    if not any((skill_dir / "scripts").glob("test_*.py")):
        return True, "无单测"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover",
             "-s", "scripts", "-p", "test_*.py"],
            cwd=skill_dir, capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=env, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, f"超时（>{timeout}s）"
    output = (proc.stderr or "") + (proc.stdout or "")
    match = re.search(r"Ran (\d+) tests?", output)
    ran = int(match.group(1)) if match else 0
    if ran == 0:
        return False, "test_*.py 存在但未收集到任何测试（检查文件命名与导入）"
    count = f"{ran} 个测试"
    if proc.returncode == 0:
        return True, f"{count}通过"
    tail = "\n".join(output.strip().splitlines()[-15:])
    return False, f"{count}失败：\n{tail}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="校验 dsh-skills 仓库结构")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--tests", action="store_true", help="额外运行各技能 scripts/ 下的单测")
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

    readme_issues = check_readme(root, {d.name for d in skills})
    if readme_issues:
        print(f"✘ README: {len(readme_issues)} 项问题")
        for issue in readme_issues:
            print(f"    - {issue}")
        failures += len(readme_issues)
    else:
        print("✔ README")

    if args.tests:
        print()
        for skill_dir in skills:
            if not (skill_dir / "SKILL.md").is_file():
                continue
            ok, detail = run_tests(skill_dir)
            print(f"{'✔' if ok else '✘'} 单测 {skill_dir.name}: {detail}")
            if not ok:
                failures += 1

    print(f"\n结论: {'全部通过' if failures == 0 else f'{failures} 项未通过'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
