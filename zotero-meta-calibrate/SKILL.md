---
name: zotero-meta-calibrate
description: 用 DSH 的联网/PDF 能力校准 Zotero 文献元数据并安全写回：导出结构化快照（默认最近 24 小时新增，可全库）→ 联网/PDF 取证与提案 → 版本锁写回 + citekey 保护 + BBT 渲染校验。当需要修复 Zotero 中作者、标题、卷期页码、摘要等元数据错误，或核查「通过标识符更新元数据」留下的错漏时使用。
metadata:
  version: "2.4"
  updated: "2026-12-18"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# Zotero 元数据校准（DSH 主导取证 + 确定性 IO）

本技能将「判断」交给 DSH（联网、抓取页面、读取 PDF、分派子代理），将「IO」交给 `scripts/` 下的确定性脚本（stdlib-only，`python` 直接运行）。三步：**导出 → 校准 → 写回**。脚本固定读写个人库（`users/0`，即 Zotero 的 My Library），不处理群组库。

## 0. 硬约束

1. **citekey 永不修改**：写回前后均使用 BBT citationkey 校验（BBT 不可用时退回条目自带 `citationKey` 字段，见 §7）；若发生变化，立即报告并保留 `applied-*.json` 供回滚。BBT 不可用时的「跳过校验」不等同于通过，见 §5。
2. **只写白名单字段**（`zc_patch.ALLOWED_FIELDS`：题名、摘要、期刊、卷期、页码、日期、DOI、语言等，作者列表单独校验），绝不写 `extra`、`tags`、`citationKey`、`relations`、时间戳。默认不清空字段（缺省与空串忽略）；显式清空必须提案写 `null` 且加 `--allow-clear`。`url` 仅在库内已有值时受保护：修改或清空均会被忽略并告警，修改需 `apply --allow-url-change`（清空还需 `--allow-clear`）；库内 url 为空时允许写入。提案 `creators` 必须是完整合法列表（每位有 `lastName` 或单字段 `name`），否则该条提案判为无效并跳过。
3. **版本锁**：写回提案必须带导出时的 `version`；导出后条目被修改过，应重新导出，不得强行覆盖。
4. **证据优先（agent 交付纪律）**：没有可核对来源的改动一律不修改，`decision=keep` 也是合格结论；不得凭记忆补全作者、页码、年份。脚本对缺 `evidence` 的提案仅打印「无来源可追溯」警告、不阻断，质量把关依赖提案阶段。
5. **姓名可以扩写**：有可靠来源（出版方原始串、ORCID 等）时允许将缩写扩写为全名，但不得凭空补全；仅在确属错误（错拼、姓/名颠倒、漏作者、多余 token）时才必须修改。姓名大小写（如 `von`/`van` 前缀）属可写差异；姓名纪律见 §3。
6. **写入前必须让用户看到 diff 并确认**；`--yes` 只在用户明确同意后使用。

## 1. 导出（只读）

**命令约定**：在每个新 shell 中先设置一次 `$zc`——Windows PowerShell：`$zc = "$env:USERPROFILE\.dsh\skills\zotero-meta-calibrate\scripts\zc.py"`；macOS / Linux：`zc="$HOME/.dsh/skills/zotero-meta-calibrate/scripts/zc.py"`。下文命令统一写作 `python "$zc"`。

```powershell
python "$zc" export --out .tmp/zotero-calibrate-20261205-0900          # 默认：最近 24h 新增
# 选项：--all 全库  --limit N  --hours N  --types journalArticle  --citekeys Lu2021a  --keys <itemKey>  --no-pdf  --pdf-pages N  --pdf-chars N（默认值见 export --help）
```

`--types` 与「最近 24h 新增」叠加，按类型全库导出需同时提供 `--all`；提供 `--all`/`--citekeys`/`--keys` 时 `--hours` 失效，`--limit` 在过滤后截断。显式提供 `--citekeys/--keys` 却匹配 0 条时以非零状态退出（多为拼写错误，或 BBT 与 `citationKey` 均不可用）。

产物包括 `snapshot.json`（全字段备份、`version`、`citekey`、`pdf.path`、`pdf_text` 前 2 页、`suspect_reasons`、`collections`）与 `index.md`（总览表）。**导出即写前备份，不得删除**。`suspect_reasons` 仅为启发式线索，不是结论。

## 2. 预检（可选，强烈建议）

`python "$zc" precheck --run <导出目录> --concurrency 4`（`--out DIR` 另存、`--only <key/citekey>`、`--limit N`、`--no-arxiv`；默认写入 run 目录、并发 4、不限条数）产出 `evidence.json`：每条包含三源原始字段、`hints`（确定性差异提示）与 `style_diffs`（风格差异，不强制改写）。`hints`/`style_diffs` 仅为线索，必须用 PDF 或出版方来源复核；OpenAlex 姓名仅使用 `sources.openalex.authors[].raw`，`display` 不能作为证据（缺 `raw` 时整个来源不做姓名比对）。预检异常或来源未取到数据的条目未进行过比对，**不能视为已核对**：查看 `✗` 行与 `meta.source_unavailable`/`meta.errors`/`meta.failed`；重试、计数与退出码见 `references/troubleshooting.md`「evidence.json 与预检失败」。

## 3. 校准（DSH 主导）

1. 从 `snapshot.json` 取当前元数据与 `pdf_text`，从 `evidence.json` 取来源数据与 `hints`。
2. **取证与判定**：优先读取 PDF 首页（`pdf.path`，使用 `pdftotext -enc UTF-8 -f 1 -l 2`；用法见 `paper-translation` 技能），再用 Crossref/OpenAlex/出版社页面/arXiv 交叉核对；`pdf_text` 为空时明确记录「无 PDF 证据」。只修改有证据的错误，优先级：PDF 首页 > 出版社/Crossref > OpenAlex > 其他。
3. **编写提案**：`proposals/<citekey>.json`（最小骨架见 §4，完整规则见 `references/proposal-schema.md`）。默认逐条顺序校准；仅当待处理条目 ≥5 且取证可并行时，才使用 workflow 工具分派子代理，各自仅写自己的 `proposals/<citekey>.json`（不并发写同一文件），并由主代理统一校验和写回。

- **姓名纪律**：OpenAlex 仅使用 `raw_author_name`，缺 `raw` 时整个来源不做姓名比对（§2）；缩写扩写必须有可靠来源确认全名，否则保留原缩写，不得猜测。
- 姓名大小写是可写差异，但修改作者时必须提供完整作者列表；标题大小写风格不在校准范围。
- 写回后查看 `render_issues`/`render_skipped`；BBT 切分异常机理与处置见 `references/troubleshooting.md`「姓名与 BBT 渲染」。

## 4. 提案格式

编写提案前应阅读 `references/proposal-schema.md`（字段表、confidence 筛选、clear/url/type 的 opt-in、非法 creators 跳过条件、`--proposals` 接受的四种形态）。最小骨架如下，全部为占位符：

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

- `version` 必填且须匹配快照与当前库；`citekey` 若提供须与当前 citekey 一致，快照与当前 citekey 不得不同；不一致即跳过（§0.3）。
- 修改 `creators` 时必须提供完整合法列表（每位有 `lastName` 或单字段 `name`），否则整条提案无效并跳过（§0.2）。
- 不确定时填写 `decision=keep` 并说明理由；`keep` 不写回。
- 缺证据时不修改：`evidence[].source` 填写实际 URL 或页码，`quote` 填写原文片段，不得虚构；仅有 `notes` 而无 `evidence` 仍会警告「无来源可追溯」（§0.4）。

## 5. 写回（先 dry-run）

```powershell
python "$zc" apply --proposals .tmp/.../proposals --run .tmp/... --dry-run
python "$zc" apply --proposals .tmp/.../proposals --run .tmp/... --yes   # 仅在用户看过 diff 并明确同意后
# 过滤/限制：--only <key/citekey>  --skip <key/citekey>  --fields title,creators  --min-confidence low|medium|high（默认 low）  --out DIR（默认 run 目录）；高风险 opt-in：--allow-type-change  --allow-clear  --allow-url-change
```

- 强烈建议每次传入 `--run`：省略后仅与 Zotero 当前 version 及当前 citekey 比对，不进行快照批次或快照 citekey 的交叉校验。`--dry-run` 仅打印将提交的 patch，不写入；确认无误后再正式执行。非交互 stdin（DSH 工具环境）会自动遇到 EOF：**用户确认后应加 `--yes`**；脚本会提示并取消，不会挂起。
- 用户确认后、写入前先保存 `status: pending` 日志，成功后覆盖为 `written`；每次写回生成 `applied-<时间戳>.json`（含旧值、写后 version、warnings）与 `apply-report.json`，**不得删除**。写回中断（网络、Zotero 重启、401/412 重试失败）会保存 `status: failed` 并保留旧值，仍可用 `revert --log` 回滚已写入条目（§6）。
- **退出码 0 不等于已校验**：BBT 不可用或写后无可用 citekey 时，`render_skipped` 非空但退出码仍为 0；**退出码为 0 仅表示未检出异常，不表示已校验**；交付说明必须把 `render_skipped` 中的条目列为「未验证」。退出码为 1 的情形及 `render_issues`/`render_skipped`/`status`/401/412 的完整口径见 `references/troubleshooting.md`「写回日志与退出码」。

## 6. 回滚

需要回滚时阅读 `references/rollback.md`：先运行 `revert --log <applied-*.json>` **`--dry-run`**，用户确认后再加 `--yes`（非交互环境必须提供）。版本或字段比对不符的条目会被跳过，以防覆盖人工修正；`reverted-<时间戳>.json` 产物与退出码说明见该文件。

## 7. 故障排查

现象与处置见 `references/troubleshooting.md`（连接/端口、401、412、429、读取失败、提案被跳过、BBT 不可用、pdftotext 缺失、BBT 渲染异常）。**两条硬规则**：401/412 自动重新授权并重试一次，仍失败则按 `applied-*.json` 部分回滚；BBT 不可用时 citekey 保护降级为条目 `citationKey` 字段、渲染校验跳过，**不能视为已校验**。

## 8. 交付前自检

- [ ] 逐条复核 `evidence`/PDF 依据：每条改动均有真实来源，未凭记忆补全；缺证据的条目保持不修改或标记 `keep`。
- [ ] 已向用户展示具体 diff 并获得明确同意（仅非交互环境使用 `--yes`）；`applied-*.json` 已保留。
- [ ] 核对写回结果与日志：成功、跳过、失败的条目数，有无 citekey 变化或 `render_issues`；`render_skipped` 非空的条目在交付说明中列为「未验证」，不得写成已校验。
- [ ] 交付说明须报告成功 / 跳过 / 失败 / 未校验的原因与日志路径；仅在修改脚本后才运行回归测试：`python -m unittest discover -s scripts -p "test_*.py"`，测试不访问网络，也不连接 Zotero/BBT。
