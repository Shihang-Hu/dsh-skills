# 工具环境与故障（paper-translation 参考资料）

`SKILL.md §2` 与 `§10` 的工具细节。

## PDF 文本抽取

- 工具：MiKTeX 自带的 `pdftotext.exe`/`pdftoppm.exe`（默认在 `%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64`；PATH 中已有该命令时可直接使用命令名，两脚本也可用 `--pdftotext/--pdftoppm` 显式指定）；**显式加 `-enc UTF-8`**（新 poppler 已默认 UTF-8，显式指定保证跨版本一致）。
- 抽取模式：
  - raw（无 `-layout`）：读序参考（按内容流，双栏页栏间交错，顺序不可信，见 §5）；
  - `-layout`：保两维排版，判读双栏、公式骨架；
  - `-layout -f P -l P`：逐页抽取，做页码映射；
  - `-bbox`：词级坐标 XML，用于双栏判列（§5）与图件裁取（§8）。
- `pdftoppm`（同目录）：渲染页面 PNG，用于图件裁取；模型具备图像能力时，也可用于目视核对公式。
- 数学字体（如 STIX）符号常丢失或错位：统计非常规码点（`U+F0xx` 私有区及 `´ ¶ ¢ » ò á ñ` 等），定位**全部出现位置**，按 (a) 上下文物理含义、(b) arXiv/出版社 HTML 版逐处比对复原，并记入译注；无法确定时按原文照录并标记存疑。

## 故障与单测

- 写文件遇 `ReplaceFileW EIO (Win32 1175)`：稍候重试一次；若仍失败，先用 `Copy-Item` 备份，再写入临时文件，然后用 pwsh `Move-Item -Force` 替换。
- 工具路径失效时回退探测：`Get-Command pdftotext`、常见安装位置（MiKTeX bin）。
- Python：系统 `python`（已安装 Pillow/numpy）可直接运行全部脚本；不可用时通过 `load_workspace_dependencies` 获取内置 Python 与依赖路径（随运行时升级而变化，勿硬编码）。`crop_figures.py` 与 `crop_book_figures.py` 均需 Pillow，后者另需 numpy。
- 脚本单元测试：在本技能目录运行 `python -m unittest discover -s scripts -p "test_*.py"`。测试仅在本地运行，不调用 pdftotext/pdftoppm。
- PowerShell 中含反引号或嵌套引号的字符串容易解析出错：复杂文本应交给 Python 处理，即写入临时 `.py` 文件运行，不要内联执行。
- 模型无图像输入能力时，所有「目视核对」改为坐标法或交叉版本法。
