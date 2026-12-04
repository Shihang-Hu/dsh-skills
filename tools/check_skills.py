#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""仓库自检：校验每个技能的 DSH 格式、脚本可编译性、脚本引用与 README 覆盖。

用法:
  python tools/check_skills.py            # 校验仓库根（自动定位到本文件上一级）
  python tools/check_skills.py --root DIR
  python tools/check_skills.py --tests    # 额外运行各技能 scripts/ 下的单测

DSH 依据（按本机 0.2.2-rc.5 源码核对，0.2.x 通用）:
  - @deepseek-ai/dsh-skill-filesystem：技能根下每个子目录取其 SKILL.md、根下平铺的 *.md 也算
    技能候选；frontmatter 用真 YAML 解析；必填 name（kebab-case）与非空 description；
    旧驼峰调用字段会让技能被整体忽略；会话目录只渲染 name + description
    （whenToUse/metadata 不参与模型路由）。
  - @deepseek-ai/dsh-tool-skill：description 先折叠空白，再按 catalogDescriptionMaxLength
    （默认 500）截断——超长描述在会话目录里会被截断。

校验项:
  1. 每个技能目录（不含 tools/ 与点开头目录）必须有 SKILL.md；
  2. frontmatter 以 --- 起止，含 name、description；name 为 kebab-case 且等于目录名；
  3. description 非空且长度 <= 500（超长会被会话目录截断）；
  4. 只允许 name/description/whenToUse/metadata/disable-model-invocation/user-invocable；
     旧字段 disableModelInvocation/modelInvocable/userInvocable 会导致技能被整体忽略；
     其它未知字段 DSH 会忽略，这里提示以排除笔误；
  5. frontmatter 只覆盖本仓库可校验的 YAML 子集：顶层单行标量 + metadata 下两空格缩进的一级
     映射。块标量（|、>）与其它嵌套写法自检无法核对，故按问题上报（DSH 能解析，但自检会漏）。
     metadata 为仓库约定：须含 version（数字点分，建议加引号以免 YAML 解析成数字）与
     updated（YYYY-MM-DD）；
  6. scripts/*.py 语法可编译，且不越出 README 声明的最低版本 Python 3.9 语法；
  7. SKILL.md 写到的 `scripts/<文件>`（任意扩展名）必须真实存在；
  8. scripts/ 下的 .py 应在 SKILL.md 里被提到，或被同目录其他脚本 import（否则疑似死脚本；
     test_*.py 是单测，豁免）；
  9. README.md 的技能表须覆盖全部技能，且不链接不存在的技能；
 10. 被检查的文本文件（SKILL.md、scripts/*.py）必须是合法 UTF-8 且不带 BOM
     （SKILL.md 带 BOM 会让 DSH 无法解析 frontmatter）。
  .md 文件按 LF/CRLF 均可解析（与 DSH 一致）。
  --tests 时额外运行各技能 scripts/ 下的 unittest discover（纯本地；需该技能依赖已安装），
  且每个技能的 test_*.py 必须至少收集到 1 个测试（防止测试写坏后静默通过）。

退出码: 全部通过 0，否则 1。仅用标准库；frontmatter 只解析上述 YAML 子集。
"""
from __future__ import annotations

import argparse
import ast
import os
import re
import subprocess
import sys
from pathlib import Path

MAX_DESCRIPTION = 500
MIN_PYTHON = (3, 9)
ALLOWED_KEYS = {"name", "description", "whenToUse", "metadata",
                "disable-model-invocation", "user-invocable"}
LEGACY_KEYS = {"disableModelInvocation", "modelInvocable", "userInvocable"}
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.S)
TOP_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):[ \t]*(.*)$")
NESTED_KEY = re.compile(r"^ {2}([A-Za-z][A-Za-z0-9_-]*):[ \t]*(.*)$")
BLOCK_SCALAR = re.compile(r"^[|>][+-]?\d*$")
SCRIPT_REF = re.compile(r"scripts[/\\]([\w.-]+\.[A-Za-z0-9]+)")
README_LINK = re.compile(r"\]\((?:\./)?([\w.-]+)/SKILL\.md\)")
TEST_FILE = re.compile(r"^test_.*\.py$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VERSION = re.compile(r"^\d+(?:\.\d+)*$")


def normalize_newlines(text: str) -> str:
    """统一 CRLF 为 LF；DSH 逐行去掉行尾 \\r，两种换行都能解析。"""
    return text.replace("\r\n", "\n")


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def split_frontmatter(
    text: str,
) -> tuple[dict[str, str], dict[str, str], str, list[str]] | None:
    """拆出顶层字段、metadata 子字段、正文与结构问题；返回 None 表示没有合法 frontmatter。

    只支持本仓库使用的 YAML 子集（顶层单行标量 + metadata 下两空格缩进一级映射）。
    DSH 用真 YAML 解析，超出该子集的写法自检无法核对，故上报问题而不静默放过。
    """
    match = FRONTMATTER.match(text)
    if not match:
        return None
    fields: dict[str, str] = {}
    nested: dict[str, str] = {}
    issues: list[str] = []
    current = ""
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line[0] in " \t":
            if current != "metadata":
                issues.append(
                    f"frontmatter 缩进行只允许出现在 metadata: 下（无法校验的 YAML 结构）: {line!r}")
                continue
            key_match = NESTED_KEY.match(line)
            if not key_match:
                issues.append(
                    f"metadata 只支持两空格缩进的一级 key: value（无法校验的写法）: {line!r}")
                continue
            key = key_match.group(1)
            if key in nested:
                issues.append(f"metadata 重复字段 {key!r}（YAML 后者覆盖前者）")
            nested[key] = unquote(key_match.group(2))
            continue
        key_match = TOP_KEY.match(line)
        if not key_match:
            issues.append(f"frontmatter 行无法解析为 key: value: {line!r}")
            continue
        key = key_match.group(1)
        value = unquote(key_match.group(2))
        if BLOCK_SCALAR.match(value):
            issues.append(
                f"frontmatter 字段 {key!r} 使用了块标量 {value!r}，自检无法校验（请改为单行字符串）")
        if key in fields:
            issues.append(f"frontmatter 重复字段 {key!r}（YAML 后者覆盖前者）")
        fields[key] = value
        current = key
    return fields, nested, text[match.end():], issues


def parse_frontmatter(text: str) -> dict[str, str] | None:
    """只取顶层 key: value；返回 None 表示没有合法 frontmatter。"""
    parsed = split_frontmatter(normalize_newlines(text))
    return None if parsed is None else parsed[0]


def metadata_issues(fields: dict[str, str], nested: dict[str, str]) -> list[str]:
    """metadata 是仓库约定：version 与 updated 必填，供技能版本追踪。"""
    if "metadata" not in fields:
        return ["frontmatter 缺少 metadata（仓库约定：含 metadata.version 与 metadata.updated）"]
    if fields["metadata"]:
        return ["metadata 只支持块映射（metadata: 另起一行、子字段两空格缩进）；当前写法无法校验"]
    if not nested:
        return ["metadata 为空（仓库约定：至少含 version 与 updated）"]
    issues: list[str] = []
    version = nested.get("version")
    updated = nested.get("updated")
    if version is None:
        issues.append('metadata 缺少 version（仓库约定，形如 "1.0"）')
    elif not VERSION.match(version):
        issues.append(f"metadata.version 不是数字点分版本: {version!r}")
    if updated is None:
        issues.append("metadata 缺少 updated（仓库约定，YYYY-MM-DD）")
    elif not ISO_DATE.match(updated):
        issues.append(f"metadata.updated 不是 YYYY-MM-DD: {updated!r}")
    return issues


def check_skill(skill_dir: Path) -> list[str]:
    issues: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    try:
        text = skill_md.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [f"SKILL.md 不是合法 UTF-8，DSH 无法加载: {exc}"]
    if text.startswith("\ufeff"):
        issues.append("SKILL.md 以 UTF-8 BOM 开头：DSH 会把它当作首行内容，frontmatter 解析失败"
                      "（该技能不会出现在目录中）；请另存为无 BOM 的 UTF-8")
        text = text[1:]
    text = normalize_newlines(text)
    parsed = split_frontmatter(text)
    if parsed is None:
        issues.append("SKILL.md 缺少 --- 包裹的 YAML frontmatter（该技能不会出现在目录中）")
        return issues
    fields, nested, body, structure_issues = parsed
    issues.extend(structure_issues)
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
    issues.extend(metadata_issues(fields, nested))
    if not body.strip():
        issues.append("SKILL.md 正文为空（加载后没有可执行指令）")

    scripts_dir = skill_dir / "scripts"
    scripts = sorted(scripts_dir.glob("*.py")) if scripts_dir.is_dir() else []
    sources: dict[Path, str] = {}
    for script in scripts:
        try:
            source = script.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            issues.append(f"{script.name} 不是合法 UTF-8，无法校验: {exc}")
            continue
        if source.startswith("\ufeff"):
            issues.append(f"{script.name} 以 UTF-8 BOM 开头：Python 会报语法错误，请去掉 BOM")
            source = source[1:]
        sources[script] = source
        try:
            ast.parse(source, filename=str(script), feature_version=MIN_PYTHON)
        except SyntaxError as exc:
            issues.append(
                f"{script.name} 语法错误（按 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} 校验）: {exc}")
        except ValueError as exc:
            issues.append(f"{script.name} 无法解析: {exc}")
    for ref in sorted(set(SCRIPT_REF.findall(text))):
        if not (scripts_dir / ref).is_file():
            issues.append(f"SKILL.md 引用了不存在的脚本 scripts/{ref}")
    imported: set[str] = set()
    for source in sources.values():
        for module in re.findall(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)",
                                 source, re.M):
            imported.add(module.split(".")[0])
    for script in sources:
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
    linked = set(README_LINK.findall(normalize_newlines(readme.read_text(encoding="utf-8"))))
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
