# 工具环境与故障（paper-translation 参考资料）

`SKILL.md §2` 与 `§10` 的工具细节。

## PDF 文本抽取

- 工具：MiKTeX 自带的 `pdftotext.exe`/`pdftoppm.exe`（默认在 `%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64`；PATH 里有则直接用命令名，两脚本也可用 `--pdftotext/--pdftoppm` 显式指定）；**显式加 `-enc UTF-8`**（新 poppler 已默认 UTF-8，显式指定保证跨版本一致）。
- 抽取模式（按需选用）：
  - raw（无 `-layout`）：读序参考（按内容流，双栏页栏间交错，顺序不可信，见 §5）；
  - `-layout`：保两维排版，判读双栏、公式骨架；
  - `-layout -f P -l P`：逐页抽取，做页码映射；
  - `-bbox`：词级坐标 XML，用于双栏判列（§5）与图件裁取（§8）。
- `pdftoppm`（同目录）：渲染页面 PNG，用于图件裁取与（模型有图像能力时）目视核对公式。
- 数学字体（如 STIX）符号常丢失或错位：统计非常规码点（`U+F0xx` 私有区及 `´ ¶ ¢ » ò á ñ` 等），定位**全部出现处**，按 (a) 上下文物理含义、(b) arXiv/出版社 HTML 版逐处比对复原，并记入译注；无法确定的照录存疑。

## 故障与单测

- 写文件遇 `ReplaceFileW EIO (Win32 1175)`：稍候重试一次；仍失败先 `Copy-Item` 备份，再写临时文件后 pwsh `Move-Item -Force` 替换。
- 工具路径失效时回退探测：`Get-Command pdftotext`、常见安装位置（MiKTeX bin）。
- Python：系统 `python`（已装 Pillow/numpy）可直接运行全部脚本；不可用时用 `load_workspace_dependencies` 取 bundled Python 与依赖路径（随运行时升级而变，勿硬编码）。`crop_figures.py` 与 `crop_book_figures.py` 均需 Pillow，后者另需 numpy。
- 脚本单测：在本技能目录运行 `python -m unittest discover -s scripts -p "test_*.py"`（纯本地，不调用 pdftotext/pdftoppm）。
- PowerShell 字符串含反引号/嵌套引号易解析出错：复杂文本交 Python（写临时 .py 运行，勿内联）。
- 模型无图像输入能力时，一切「目视核对」改为坐标法或交叉版本法。
