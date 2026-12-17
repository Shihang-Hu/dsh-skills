#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""仓库自检：校验每个技能的 DSH 格式、脚本可编译性、脚本引用与 README 覆盖。

用法:
  python tools/check_skills.py            # 校验仓库根（自动定位到本文件上一级）
  python tools/check_skills.py --root DIR
  python tools/check_skills.py --tests    # 额外运行各技能 scripts/ 下的单测
  python tools/check_skills.py --tests --skip-tests NAME   # 跳过指定技能单测（可重复）

DSH 依据（原按 0.2.2-rc.5 源码核对；当前安装版 0.3.0-rc.3（2026-12-17 门禁通过），未重新逐项核对）:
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
  4. 已知字段为 name/description/whenToUse/metadata/disable-model-invocation/user-invocable；
     旧字段 disableModelInvocation/modelInvocable/userInvocable 会导致技能被整体忽略，按错误上报；
     其它未知顶层字段 DSH 会忽略，只给 warning（不计失败），用于提示排除笔误；
  5. frontmatter 只覆盖本仓库可校验的 YAML 子集：顶层单行标量 + metadata 下两空格缩进的一级
     映射。块标量（|、>）与其它嵌套写法自检无法核对，故按问题上报（DSH 能解析，但自检会漏）。
     metadata 为仓库约定：须含 version（数字点分，建议加引号以免 YAML 解析成数字）与
     updated（YYYY-MM-DD）；
  6. scripts/*.py 语法可编译，且不越出 README 声明的最低版本 Python 3.11 语法；
  7. SKILL.md 写到的 `scripts/<文件>`（任意扩展名）必须真实存在；
  8. scripts/ 下的 .py 应在 SKILL.md 里被提到，或被同目录其他脚本 import（否则疑似死脚本；
     test_*.py 是单测，豁免）；有非 test_*.py 脚本的技能必须有覆盖它的 test_*.py 且至少
     1 个非跳过测试通过，纯文档技能免测（见 --tests）；
  9. README.md 的技能表须覆盖全部技能，且不链接不存在的技能；
 10. 文档-脚本契约：正文 §N 引用须有对应 ##/### 编号章节（§0.N 指 §0 第 N 条，仓库约定）；
     每个脚本的 --选项须在 SKILL.md 出现（argparse.SUPPRESS 隐藏的除外）；代码块里针对
     某脚本的命令行不得使用该脚本未定义的 --选项（`--` 之后的内容不检查）；references/
     下被引用的文件必须存在，存在的文件必须被引用（防止死资源）；
 11. 被检查的文本文件（SKILL.md、scripts/*.py）必须是合法 UTF-8 且不带 BOM
     （SKILL.md 带 BOM 会让 DSH 无法解析 frontmatter）。
  .md 文件按 LF/CRLF 均可解析（与 DSH 一致）。
  --tests 时额外运行各技能 scripts/ 下的 unittest discover（纯本地；需该技能依赖已安装）：
  有脚本的技能必须有覆盖它的 test_*.py 且至少 1 个非跳过测试通过（未收集到测试、全部被
  跳过都算失败）；纯文档技能（无脚本、无测试）免测。
  --skip-tests NAME（可重复）显式跳过该技能的单测，只用于依赖本机外部仓库、CI runner 上
  无法运行的契约测试（如 smilei-reconnection-postprocess 需要本机 Files/Python 仓库）；
  只跳过单测，结构校验照常。本地 --tests 不要加它。

退出码: 全部通过 0，否则 1；warning 不算失败。仅用标准库；frontmatter 只解析上述 YAML 子集。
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
MIN_PYTHON = (3, 11)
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
# 文档-脚本契约：§章节引用、CLI 选项、references/ 资源
SECTION_REF = re.compile(r"§\s*(\d+(?:\.\d+)?)")
HEADING_NUM = re.compile(r"^#{2,3}\s+(\d+(?:\.\d+)?)", re.M)
FLAG = re.compile(r"(?<![\w-])(--[a-z][\w-]*)")
# 赋值既可单独成行（代码块里的 PowerShell/Bash 写法），也可位于行内代码/正文
# （例如 zotero-meta-calibrate 的 `$zc = ".../scripts/zc.py"`）。不加行首
# 锚点，但变量名左侧不能紧贴单词字符，右值仍限制为 .py 路径。
VAR_ASSIGN = re.compile(r'(?<![\w$])(?:\$(\w+)|(\w+))\s*=\s*"([^"]*?([\w./-]+\.py))"')
REFERENCE_REF = re.compile(r"(?<![\w/])references[/\\]([\w./-]+)")
FENCE = re.compile(r"```.*?```", re.S)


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


def argparse_options(source: str) -> tuple[set[str], set[str]]:
    """从脚本源码取 argparse 的 --选项，以及 help=argparse.SUPPRESS 隐藏的选项。"""
    options: set[str] = set()
    suppressed: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return options, suppressed
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument"):
            continue
        names = {a.value for a in node.args
                 if isinstance(a, ast.Constant) and isinstance(a.value, str)
                 and a.value.startswith("--")}
        options |= names
        for kw in node.keywords:
            if (kw.arg == "help" and isinstance(kw.value, ast.Attribute)
                    and kw.value.attr == "SUPPRESS"):
                suppressed |= names
    return options, suppressed


def fenced_blocks(text: str) -> list[str]:
    """取 ``` 围栏内的代码块（去掉首行语言标记）。"""
    blocks = []
    inside, buf = False, []
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            if inside:
                blocks.append("\n".join(buf))
                inside, buf = False, []
            else:
                inside = True
            continue
        if inside:
            buf.append(line)
    return blocks


def joined_commands(block: str) -> list[str]:
    """把 PowerShell 反引号 / POSIX 反斜杠续行拼成一条命令。"""
    commands: list[str] = []
    buf = ""
    for line in block.splitlines():
        stripped = line.rstrip()
        continued = stripped.endswith(("`", "\\"))
        buf += " " + (stripped[:-1] if continued else stripped)
        if not continued:
            commands.append(buf.strip())
            buf = ""
    if buf:
        commands.append(buf.strip())
    return commands


def doc_contract_issues(skill_dir: Path, body: str, sources: dict[Path, str]) -> list[str]:
    """SKILL.md 与 scripts 的契约：§章节引用、CLI 选项、references/ 资源。

    这些是「文档说了、实现没有」或反向漂移的常见来源，单测只能覆盖一部分，
    因此在结构自检里统一校验。只认可机械核对的写法，避免误报。
    """
    issues: list[str] = []
    ref_files = (sorted((skill_dir / "references").rglob("*.md"))
                 if (skill_dir / "references").is_dir() else [])
    extra = "\n\n".join(path.read_text(encoding="utf-8", errors="replace")
                        for path in ref_files)
    doc_all = body + "\n\n" + extra
    plain = FENCE.sub("", doc_all)  # 章节/§引用只看正文，不看示例代码

    # 1. § 章节引用必须指向存在的 ##/### 编号章节（§0.N 指 §0 的第 N 条，仓库约定）
    section_ids = set(HEADING_NUM.findall(plain))
    for ref in sorted(set(SECTION_REF.findall(plain))):
        if ref in section_ids:
            continue
        if ref.startswith("0.") and "0" in section_ids:
            continue
        issues.append(f"正文 §{ref} 引用不存在的章节（现有: {', '.join(sorted(section_ids)) or '无'}）")

    # 2. 脚本选项必须在 SKILL.md 里说明（argparse.SUPPRESS 的隐藏选项除外）
    options_by_script = {}
    for script, source in sources.items():
        if TEST_FILE.match(script.name):
            continue
        options_by_script[script.name] = argparse_options(source)
    documented = set(FLAG.findall(doc_all))
    for name, (options, suppressed) in sorted(options_by_script.items()):
        missing = sorted(options - documented - suppressed)
        if missing:
            issues.append(f"scripts/{name} 的选项未在 SKILL.md 说明: {', '.join(missing)}")

    # 3. 代码块里针对某个脚本的命令行，其 --选项必须属于该脚本
    var_scripts: dict[str, str] = {}
    for match in VAR_ASSIGN.finditer(body):
        var = "$" + (match.group(1) or match.group(2))
        var_scripts[var] = Path(match.group(4)).name
    for block in fenced_blocks(doc_all):
        for command in joined_commands(block):
            local = command.split(" -- ", 1)[0]  # `--` 之后是远端/被调命令，不属于脚本
            for name, (options, suppressed) in options_by_script.items():
                needles = [name] + [var for var, target in var_scripts.items()
                                    if target == name]
                if not any(needle in local for needle in needles):
                    continue
                unknown = sorted(set(FLAG.findall(local)) - options - suppressed)
                if unknown:
                    issues.append(
                        f"命令示例里 scripts/{name} 未定义的选项: {', '.join(unknown)}"
                        f"（该行: {local.strip()[:100]}）")
                break

    # 4. references/ 资源：被引用的必须存在，存在的必须被引用
    ref_dir = skill_dir / "references"
    referenced = sorted(set(REFERENCE_REF.findall(body)))
    for rel in referenced:
        if not (ref_dir / rel).is_file():
            issues.append(f"SKILL.md 引用了不存在的 references/{rel}")
    if ref_dir.is_dir():
        for path in sorted(ref_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(ref_dir).as_posix()
            if rel not in referenced:
                issues.append(f"references/{rel} 未被 SKILL.md 引用（疑似死资源）")
    return issues


def check_skill(skill_dir: Path) -> tuple[list[str], list[str]]:
    """校验单个技能，返回 (issues, warnings)；warnings 仅提示，不计入失败。"""
    issues: list[str] = []
    warnings: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    try:
        text = skill_md.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [f"SKILL.md 不是合法 UTF-8，DSH 无法加载: {exc}"], warnings
    if text.startswith("\ufeff"):
        issues.append("SKILL.md 以 UTF-8 BOM 开头：DSH 会把它当作首行内容，frontmatter 解析失败"
                      "（该技能不会出现在目录中）；请另存为无 BOM 的 UTF-8")
        text = text[1:]
    text = normalize_newlines(text)
    parsed = split_frontmatter(text)
    if parsed is None:
        issues.append("SKILL.md 缺少 --- 包裹的 YAML frontmatter（该技能不会出现在目录中）")
        return issues, warnings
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
            warnings.append(f"未知 frontmatter 字段 {key!r}（DSH 会忽略；如非笔误可保留）")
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
    issues.extend(doc_contract_issues(skill_dir, body, sources))
    return issues, warnings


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
    """运行该技能 scripts/ 下的单测。

    纯文档技能（无脚本、无测试）免测；有脚本（scripts/ 下非 test_*.py 的 .py）必须有
    test_*.py，且至少 1 个非跳过测试通过。仅有 test_*.py 的技能照常运行。
    """
    scripts_dir = skill_dir / "scripts"
    py_files = sorted(scripts_dir.glob("*.py")) if scripts_dir.is_dir() else []
    test_files = [p for p in py_files if TEST_FILE.match(p.name)]
    has_scripts = any(not TEST_FILE.match(p.name) for p in py_files)
    has_tests = bool(test_files)
    if not has_scripts and not has_tests:
        return True, "免测（无脚本）"
    if has_scripts and not has_tests:
        return False, "缺少 test_*.py 单测文件"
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
    skipped_match = re.search(r"skipped=(\d+)", output)
    skipped = int(skipped_match.group(1)) if skipped_match else 0
    if ran - skipped < 1:
        return False, f"所有测试被跳过（skipped={skipped}），无有效覆盖"
    count = f"{ran} 个测试"
    if skipped:
        count += f"（跳过 {skipped} 个）"
    if proc.returncode == 0:
        return True, f"{count}通过"
    tail = "\n".join(output.strip().splitlines()[-15:])
    return False, f"{count}失败：\n{tail}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--tests", action="store_true",
                    help="额外运行各技能 scripts/ 下的单测（纯文档技能免测）")
    ap.add_argument("--skip-tests", action="append", default=[], metavar="SKILL",
                    help="跳过指定技能的单测（可重复）；用于依赖本机外部仓库、CI 无法运行的契约测试")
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
        issues, warnings = check_skill(skill_dir)
        if issues:
            print(f"✘ {skill_dir.name}: {len(issues)} 项问题")
            for issue in issues:
                print(f"    - {issue}")
            failures += len(issues)
        elif warnings:
            print(f"✔ {skill_dir.name}（{len(warnings)} 项警告）")
        else:
            print(f"✔ {skill_dir.name}")
        for warning in warnings:
            print(f"    ⚠ {warning}")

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
        skip_tests = set(args.skip_tests)
        unknown = sorted(skip_tests - {d.name for d in skills})
        if unknown:
            print(f"✘ --skip-tests 指定的技能不存在: {', '.join(unknown)}")
            failures += len(unknown)
        for skill_dir in skills:
            if not (skill_dir / "SKILL.md").is_file():
                continue
            if skill_dir.name in skip_tests:
                print(f"- 单测 {skill_dir.name}: 已跳过（--skip-tests）")
                continue
            ok, detail = run_tests(skill_dir)
            print(f"{'✔' if ok else '✘'} 单测 {skill_dir.name}: {detail}")
            if not ok:
                failures += 1

    print(f"\n结论: {'全部通过' if failures == 0 else f'{failures} 项未通过'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
