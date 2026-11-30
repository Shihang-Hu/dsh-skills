# dsh-skills

个人 [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) 技能集合。每个子目录是一个可独立加载的 skill。

## 技能

| 技能 | 说明 |
| --- | --- |
| [paper-translation](paper-translation/SKILL.md) | 把论文、书籍章节等文档（多为 PDF）翻译为中文 Markdown：文本抽取、页码映射、公式/图注复原、图件裁切、译注规范与独立校验。 |
| [zotero-meta-calibrate](zotero-meta-calibrate/SKILL.md) | 校准 Zotero 文献元数据：导出结构化快照 → 联网/PDF 取证与提案 → 版本锁写回，并做 citekey 保护与 Better BibTeX 渲染校验。 |

## 使用

仓库根目录可直接作为 DSH 的 `~/.dsh/skills` 使用：

```powershell
git clone git@github.com:Shihang-Hu/dsh-skills.git "$env:USERPROFILE\.dsh\skills"
```

若该目录已有其他技能，把需要的子目录复制进去即可。各技能的详细用法、约束与故障排查见其 `SKILL.md`。

## 自检

改动技能后跑一次仓库自检（只读，仅用标准库）：

```powershell
python tools/check_skills.py
```

校验：每个技能目录有 `SKILL.md`、frontmatter 必填字段齐全、`name` 为 kebab-case 且与目录名一致、
`description` ≤ 500 字符（超出会被会话目录截断）、无 DSH 会整体忽略的旧字段、`scripts/*.py` 语法可编译、
`SKILL.md` 引用的脚本存在且无死脚本。

DSH 的会话目录只渲染 `name` + `description`（`description` 上限 500 字符，超出截断），
`whenToUse`/`metadata` 不参与模型路由——触发条件请写进 `description`。

## 环境

- Python 3.9+（`zotero-meta-calibrate` 仅标准库；`paper-translation` 裁图脚本另需 Pillow，`crop_book_figures.py` 还需 numpy）
- `paper-translation`：可选 `pdftotext` / `pdftoppm`（poppler 或 MiKTeX）与 LaTeX 环境
- `zotero-meta-calibrate`：Zotero 10+（本地 API 与写入授权）；使用 BBT 校验时需安装 Better BibTeX
