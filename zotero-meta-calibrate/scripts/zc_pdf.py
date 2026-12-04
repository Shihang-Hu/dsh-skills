"""PDF 首页文本抽取（stdlib-only，调用外部 pdftotext）。"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

# MiKTeX 候选路径用环境变量模板，不写死用户名（技能目录可能同步到其他机器/账户）；
# 每次调用时展开，PDFTOTEXT 环境变量在导入后修改也能生效。
_TEMPLATES = [
    r"%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64\pdftotext.exe",
    r"%ProgramFiles%\MiKTeX\miktex\bin\x64\pdftotext.exe",
]


def _candidates() -> list[str]:
    return [
        os.environ.get("PDFTOTEXT", ""),
        "pdftotext",
        *(os.path.expandvars(t) for t in _TEMPLATES),
        "/usr/bin/pdftotext",
        "/usr/local/bin/pdftotext",
    ]


def find_pdftotext() -> str | None:
    for cand in _candidates():
        if not cand:
            continue
        exe = shutil.which(cand) if not cand.lower().endswith(".exe") else (cand if Path(cand).exists() else None)
        if exe:
            return exe
    return None


def first_pages_text(path: str | Path, n_pages: int = 2, max_chars: int = 6000) -> str:
    """抽取前 n 页文本；失败抛异常，由调用方降级。"""
    exe = find_pdftotext()
    if not exe:
        raise RuntimeError("未找到 pdftotext（可安装 poppler/MiKTeX，或设环境变量 PDFTOTEXT 指明路径）")
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    cmd = [exe, "-enc", "UTF-8", "-f", "1", "-l", str(max(1, n_pages)), str(p), "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("pdftotext 超时（120s）") from e
    if proc.returncode != 0:
        raise RuntimeError(f"pdftotext 失败: {proc.stderr.decode('utf-8', 'replace')[:200]}")
    text = proc.stdout.decode("utf-8", "replace")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:max_chars]
