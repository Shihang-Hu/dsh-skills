# 工具环境与故障（paper-translation 参考资料）

SKILL.md §11 的环境/工具类细节。

- 写文件遇 `ReplaceFileW EIO (Win32 1175)`：稍候重试一次；仍失败先 `Copy-Item` 备份，再写临时文件后 pwsh `Move-Item -Force` 替换。
- 工具路径失效时回退探测：`Get-Command pdftotext`、常见安装位置（MiKTeX bin）。
- Python：系统 `python`（已装 Pillow/numpy）可直接运行全部脚本；不可用时用 `load_workspace_dependencies` 取 bundled Python 与依赖路径（随运行时升级而变，勿硬编码）。`crop_figures.py` 与 `crop_book_figures.py` 均需 Pillow，后者另需 numpy。
- 脚本单测：在本技能目录运行 `python -m unittest discover -s scripts -p "test_*.py"`（纯本地，不调用 pdftotext/pdftoppm）。
- PowerShell 字符串含反引号/嵌套引号易解析出错：复杂文本交 Python（写临时 .py 运行，勿内联）。
- 模型无图像输入能力时，一切「目视核对」改为坐标法或交叉版本法。
