# 工具环境与故障（paper-translation）

`SKILL.md` §2、§10 的工具细节。

## PDF 文本抽取

- 工具：MiKTeX 自带 `pdftotext.exe`/`pdftoppm.exe`（默认 `%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64`；PATH 已有可直接用命令名；脚本可用 `--pdftotext`/`--pdftoppm` 指定）；**显式加 `-enc UTF-8`**（新 poppler 已默认 UTF-8，显式指定保证跨版本一致）。
- 模式：
  - raw（无 `-layout`）：内容流读序，双栏页栏间交错，顺序不可信（§5）；
  - `-layout`：保留二维排版，判双栏、公式骨架；
  - `-layout -f P -l P`：逐页抽取，做页码映射；
  - `-bbox`：词级坐标 XML，用于双栏判列（§5）与裁图（§8）。
- `pdftoppm`（同目录）：渲染页面 PNG 供裁图；有图像能力时可目视核对公式。
- 数学字体（如 STIX）符号常丢失或错位：统计非常规码点（`U+F0xx` 私有区及 `´ ¶ ¢ » ò á ñ` 等），定位**全部出现位置**，按 (a) 上下文物理含义、(b) arXiv/出版社 HTML 版逐处比对复原并记译注；不能确定则照录并标存疑。

## 故障与单测

- 写文件遇 `ReplaceFileW EIO (Win32 1175)`：稍候重试一次；仍失败则 `Copy-Item` 备份，写临时文件，再用 pwsh `Move-Item -Force` 替换。
- 工具路径失效：回退探测 `Get-Command pdftotext`、常见安装位置（MiKTeX bin）。
- Python：系统 `python`（已装 Pillow/numpy）可运行全部脚本；不可用时经 `load_workspace_dependencies` 获取内置 Python 与依赖路径（随运行时升级变化，勿硬编码）。`crop_figures.py`、`crop_book_figures.py` 需 Pillow，后者另需 numpy。
- 脚本单测：在本技能目录运行 `python -m unittest discover -s scripts -p "test_*.py"`；仅本地运行，不调用 `pdftotext`/`pdftoppm`。
- PowerShell 中反引号或嵌套引号易解析出错：复杂文本写入临时 `.py` 文件运行，不内联。
- 模型无图像能力时，所有「目视核对」改为坐标法或交叉版本法。
