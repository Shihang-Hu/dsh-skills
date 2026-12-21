---
name: zotero-meta-calibrate
description: 用 DSH 的联网/PDF 能力校准 Zotero 文献元数据并安全写回：导出结构化快照（默认最近 24 小时新增，可全库）→ 联网/PDF 取证与提案 → 版本锁写回 + citekey 保护 + BBT 渲染校验。当需要修复 Zotero 中作者、标题、卷期页码、摘要等元数据错误，或核查「通过标识符更新元数据」留下的错漏时使用。
metadata:
  version: "2.5"
  updated: "2026-12-21"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# Zotero 元数据校准

DSH 负责判断（联网、抓取、读 PDF、分派子代理）；`scripts/` 下的确定性脚本（仅标准库，`python` 直接运行）负责 IO。流程：**导出 → 校准 → 写回**。仅操作个人库（`users/0`，My Library），不处理群组库。

## 0. 硬约束

1. **citekey 永不修改**：写回前后均以 BBT citationkey 校验（不可用时退回条目 `citationKey`，见 §7）；有变化立即报告并保留 `applied-*.json` 供回滚。BBT 不可用即跳过校验，不等于通过（§5）。
2. **只写白名单字段**（`zc_patch.ALLOWED_FIELDS`：题名、摘要、期刊、卷期、页码、日期、DOI、语言等；作者表单独校验）；不写 `extra`、`tags`、`citationKey`、`relations`、时间戳。默认不清空（缺省与空串忽略）；清空须提案 `null` 并加 `--allow-clear`。库内 `url` 非空时受保护：修改/清空均忽略并告警，修改需 `--allow-url-change`、清空另需 `--allow-clear`；原为空时可写。`creators` 须为完整合法列表（每人有 `lastName` 或单字段 `name`），否则该条无效跳过。
3. **版本锁**：提案须带导出时的 `version`；导出后条目被改须重新导出，不得强行覆盖。
4. **证据优先**：无可核对来源的改动一律不改，`decision=keep` 亦为合格结论；不得凭记忆补全作者、页码、年份。缺 `evidence` 的提案仅打印「无来源可追溯」警告，不阻断；质量把关在提案阶段。
5. **姓名可扩写**：有可靠来源（出版方原始串、ORCID 等）时可将缩写扩为全名，不得凭空补全；仅在确属错误（错拼、姓/名颠倒、漏作者、多余 token）时须改。姓名大小写（如 `von`/`van` 前缀）属可写差异；姓名纪律见 §3。
6. **写入前须让用户看到 diff 并确认**；仅在用户明确同意后使用 `--yes`。

## 1. 导出（只读）

**命令约定**：每个新 shell 先设一次 `$zc`。Windows PowerShell：`$zc = "$env:USERPROFILE\.dsh\skills\zotero-meta-calibrate\scripts\zc.py"`；macOS/Linux：`zc="$HOME/.dsh/skills/zotero-meta-calibrate/scripts/zc.py"`。下文统一写 `python "$zc"`。

```powershell
python "$zc" export --out .tmp/zotero-calibrate-20261205-0900          # 默认：最近 24h 新增
# 选项：--all 全库  --limit N  --hours N  --types journalArticle  --citekeys Lu2021a  --keys <itemKey>  --no-pdf  --pdf-pages N  --pdf-chars N（默认值见 export --help）
```

`--types` 叠加于「最近 24h 新增」，按类型全库导出须同时 `--all`；给 `--all`/`--citekeys`/`--keys` 时 `--hours` 失效；`--limit` 在过滤后截断。显式 `--citekeys/--keys` 匹配 0 条时非零退出（多为拼写错误，或 BBT 与 `citationKey` 均不可用）。

产物：`snapshot.json`（全字段备份、`version`、`citekey`、`pdf.path`、`pdf_text` 前 2 页、`suspect_reasons`、`collections`）与 `index.md`（总览表）。**导出即写前备份，不得删除**。`suspect_reasons` 仅为启发式线索。

## 2. 预检（可选，建议）

`python "$zc" precheck --run <导出目录> --concurrency 4`（`--out DIR` 另存、`--only <key/citekey>`、`--limit N`、`--no-arxiv`；默认写 run 目录、并发 4、不限条数）产出 `evidence.json`：每条含三源原始字段、`hints`（确定性差异提示）与 `style_diffs`（风格差异，不强制改写）。两者仅为线索，须以 PDF 或出版方来源复核；OpenAlex 姓名仅用 `sources.openalex.authors[].raw`，`display` 不作证据（缺 `raw` 时该来源不做姓名比对）。预检异常或未取到数据的条目未比对，**不能视为已核对**：查 `✗` 行与 `meta.source_unavailable`/`meta.errors`/`meta.failed`；重试、计数与退出码见 `references/troubleshooting.md`「evidence.json 与预检失败」。

## 3. 校准（DSH 主导）

1. 由 `snapshot.json` 取当前元数据与 `pdf_text`，由 `evidence.json` 取来源与 `hints`。
2. **取证判定**：先读 PDF 首页（`pdf.path`，`pdftotext -enc UTF-8 -f 1 -l 2`，用法见 `paper-translation`），再以 Crossref/OpenAlex/出版社/arXiv 交叉核对；`pdf_text` 空时记「无 PDF 证据」。只改有证据的错误，优先级：PDF 首页 > 出版社/Crossref > OpenAlex > 其他。
3. **提案**：`proposals/<citekey>.json`（骨架 §4，规则 `references/proposal-schema.md`）。默认逐条顺序；仅待处理 ≥5 且取证可并行时用 workflow 分派子代理，各写自身文件（不并发写同一文件），主代理统一校验与写回。

- OpenAlex 仅用 `raw_author_name`，缺 `raw` 时该来源不做姓名比对（§2）；缩写扩写须有来源确认全名，否则保留原缩写，不猜测。
- 姓名大小写可写，但改作者须给完整列表；标题大小写风格不在校准范围。
- 写回后查 `render_issues`/`render_skipped`；BBT 切分异常见 `references/troubleshooting.md`「姓名与 BBT 渲染」。

## 4. 提案格式

先读 `references/proposal-schema.md`（字段表、confidence 筛选、clear/url/type opt-in、非法 creators 跳过条件、`--proposals` 的四种形态）。最小骨架（占位符）：

```json
{
  "key": "<itemKey>",
  "version": 123,
  "citekey": "<导出时的 citekey>",
  "decision": "update",
  "fields": {"title": "<有来源的新值>"},
  "evidence": [{"field": "title", "source": "<实际 URL 或 PDF 页码>", "quote": "<原文片段>"}]
}
```

- `version` 必填，须匹配快照与当前库；`citekey` 若提供须与当前一致，快照与当前不得不同；不符跳过（§0.3）。
- `creators` 改动须给完整合法列表，否则整条无效跳过（§0.2）。
- 不确定填 `decision=keep` 并说明；`keep` 不写回。
- 缺证据不改：`evidence[].source` 填实际 URL 或页码，`quote` 填原文，不得虚构；仅 `notes` 而无 `evidence` 仍警告「无来源可追溯」（§0.4）。

## 5. 写回（先 dry-run）

```powershell
python "$zc" apply --proposals .tmp/.../proposals --run .tmp/... --dry-run
python "$zc" apply --proposals .tmp/.../proposals --run .tmp/... --yes   # 仅在用户看过 diff 并明确同意后
# 过滤/限制：--only <key/citekey>  --skip <key/citekey>  --fields title,creators  --min-confidence low|medium|high（默认 low）  --out DIR（默认 run 目录）；高风险 opt-in：--allow-type-change  --allow-clear  --allow-url-change
```

- 尽量传 `--run`：省略时仅比对 Zotero 当前 `version` 与当前 citekey，不做快照批次/citekey 交叉校验。`--dry-run` 只打印待提交 patch；确认后正式执行。非交互 stdin（DSH 工具环境）自动 EOF：**用户确认后加 `--yes`**，否则提示并取消，不挂起。
- 确认后、写入前先存 `status: pending` 日志，成功后覆盖 `written`；每次生成 `applied-<时间戳>.json`（旧值、写后 version、warnings）与 `apply-report.json`，**不得删除**。中断（网络、Zotero 重启、401/412 重试失败）存 `status: failed` 并留旧值，可用 `revert --log` 回滚已写条目（§6）。
- **退出码 0 不等于已校验**：BBT 不可用或写后无可用 citekey 时 `render_skipped` 非空而退出码可 0；0 仅表示未检出异常。交付须将 `render_skipped` 条目列为「未验证」。退出码 1 情形及 `render_issues`/`render_skipped`/`status`/401/412 口径见 `references/troubleshooting.md`「写回日志与退出码」。

## 6. 回滚

见 `references/rollback.md`：先 `revert --log <applied-*.json>` 加 `--dry-run`，用户确认后加 `--yes`（非交互必须）。版本或字段不符的条目跳过，防覆盖人工修正；`reverted-<时间戳>.json` 与退出码说明见该文件。

## 7. 故障排查

现象与处置见 `references/troubleshooting.md`（连接/端口、401、412、429、读取失败、提案跳过、BBT 不可用、pdftotext 缺失、BBT 渲染异常）。**两条硬规则**：401/412 自动重新授权并重试一次，仍失败按 `applied-*.json` 部分回滚；BBT 不可用时 citekey 保护降级为条目 `citationKey` 字段、渲染校验跳过，**不能视为已校验**。

## 8. 交付前自检

- [ ] 复核 `evidence`/PDF 依据：改动均有真实来源，未凭记忆补全；缺证据不改或标 `keep`。
- [ ] 已展示具体 diff 并获明确同意（仅非交互用 `--yes`）；保留 `applied-*.json`。
- [ ] 核对写回日志：成功/跳过/失败数，有无 citekey 变化或 `render_issues`；`render_skipped` 非空条目列为「未验证」，不写已校验。
- [ ] 交付报告成功/跳过/失败/未校验原因与日志路径；仅修改脚本后运行回归：`python -m unittest discover -s scripts -p "test_*.py"`，不联网、不连 Zotero/BBT。
