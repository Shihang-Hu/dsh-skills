---
name: zotero-meta-calibrate
description: 用 DSH 的联网/PDF 能力校准 Zotero 文献元数据并安全写回：导出结构化快照（默认最近 24 小时新增，可全库）→ 联网/PDF 取证与提案 → 版本锁写回 + citekey 保护 + BBT 渲染校验。当需要修复 Zotero 中作者、标题、卷期页码、摘要等元数据错误，或核查「通过标识符更新元数据」留下的错漏时使用。
metadata:
  version: "1.7"
  updated: "2026-12-04"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# Zotero 元数据校准（DSH 主导取证 + 确定性 IO）

本技能把「判断」交给 DSH（联网、抓页面、读 PDF、派子代理），「IO」交给 `scripts/` 下的确定性脚本（stdlib-only，`python` 直接运行）。三步：**导出 → 校准 → 写回**。

## 0. 硬约束（不可商量）

1. **citekey 永不修改**：写回前后都用 BBT citationkey 校验（BBT 不可用时退回条目自带 `citationKey` 字段）；若变化，立即报告并保留 `applied-*.json` 供回滚。
2. **只写白名单字段**：作者、标题、摘要、期刊、卷期、页码、日期、DOI、语言等（见 `zc_patch.ALLOWED_FIELDS`），绝不写 `extra`、`tags`、`citationKey`、`relations`、时间戳。默认不清空字段（缺省/空串忽略）；仅当提案写 `null` **且** `apply` 加 `--allow-clear` 时才允许清空（写前确认；日志保留旧值，可回滚）。`url` 默认保留用户现值（改值/清空都被忽略并告警），确需修改需 `apply --allow-url-change`（清空还需 `--allow-clear`）。提案 `creators` 必须是完整列表，每位作者须有 `lastName` 或单字段 `name`，只给 `firstName` 的条目会被拒绝。
3. **版本锁**：写回提案必须带导出时的 `version`；导出后条目被改过就重新导出，不得强行覆盖。
4. **证据优先**：没有可核对来源（PDF、Crossref、OpenAlex、出版社页面）的改动一律不改；`decision=keep` 也是合格结论。不得凭记忆补全作者、页码、年份。
5. **姓名可以扩写**：有可靠来源（出版方原始串、ORCID 等）时允许缩写扩写为全名；不得凭空补全，只有「确有错误」才必须改（错拼、姓/名颠倒、漏作者、多余 token）。姓名大小写（如德文 `von`/`van` 前缀小写）属可写差异：提案给出完整 creators 时，仅大小写不同也会写回。
6. 写入前必须让用户看到 diff 并确认；`--yes` 只在用户明确同意后使用。

## 1. 导出（只读）

```powershell
$zc = "$env:USERPROFILE\.dsh\skills\zotero-meta-calibrate\scripts\zc.py"
python $zc export --out .tmp/zotero-calibrate-20261130-2300          # 默认：最近 24h 新增
# 全库：--all   限定条数：--limit 20   时间窗：--hours 48   按类型：--types journalArticle
# 只导某条：--citekeys Lu2021a（需 BBT；BBT 不可用时退回条目 citationKey 字段，可能不全）或 --keys <itemKey>
# 不含 PDF：--no-pdf   PDF 页数：--pdf-pages 2   每篇文本上限：--pdf-chars 6000
```

`--types` 与「最近 24h 新增」叠加；全库按类型导出需同时给 `--all`。显式给了 `--citekeys/--keys` 却匹配 0 条时以非零退出（多为拼写或 BBT 不可用）。

产物：`snapshot.json`（全字段、`citekey`、`pdf.path`、`pdf_text` 前 2 页、`suspect_reasons`、`collections`）与 `index.md`（总览表）。**导出即写前备份**，不要删除。

## 2. 预检（可选，强烈建议）

```powershell
python "...\zc.py" precheck --run .tmp/zotero-calibrate-20261130-2300 --concurrency 4
# 只预检某条：--only Lu2021a    另存目录：--out DIR    不查 arXiv：--no-arxiv
```

产出 `evidence.json`：每条含 Crossref/OpenAlex/arXiv 的作者、题名、卷期页、日期，以及 `hints`（确定性差异提示）和 `style_diffs`（仅缩写/全名差异，**不强制改写**）。`hints` 只是线索；OpenAlex 姓名只看 `sources.openalex.authors[].raw`（出版方原始串），`display` 是消歧产物，不可当证据。hints **不比较姓名内部顺序**（姓/名颠倒需人工核对）。

## 3. 校准（DSH 主导）

对每条待校准条目：

1. 从 `snapshot.json` 取当前元数据、`pdf_text`，从 `evidence.json` 取来源数据与 hints。
2. **取证**：优先读 PDF 首页（`pdf.path`，用 `pdftotext -enc UTF-8 -f 1 -l 2`；用法见 `paper-translation` 技能），再用 Crossref/OpenAlex/出版社页面/arXiv 交叉核对。`pdf_text` 为空时明确记录「无 PDF 证据」。
3. **判定**：逐字段给出结论；只改有证据的错误。判定优先级：PDF 首页 > 出版社/Crossref > OpenAlex > 其他。
4. **写提案**：`proposals/<citekey>.json`（格式见 §4）。多条时用 workflow 工具按条目并行分派，子代理各写自己的文件，不要并发写同一文件。

姓名纪律（务必遵守）：

- OpenAlex `display_name` 可能混入消歧别名（例：`Ning Kang` → `Ning bo Kang`），只能用 `raw_author_name`；多一个 token 未必是「全名」。
- 缩写扩写可以接受：`P. L.` → `Philip L.` 之类，只要有可靠来源能确认全名就允许；确认不了就保留原缩写，不要猜。
- 改作者前评估 BBT 渲染：库内 `firstName` 多 token（如 `Ning bo`）时，BBT 可能把 family 切成 `bo Kang`，导致 `.bib` 作者字段错误；`apply` 写后校验并报告。
- 大小写修正（如 `Von Stechow` → `von Stechow`）可写回：`creators_equal` 默认区分大小写（仅 NFC + 空白折叠），提案须给完整作者列表；写后仍做 citekey 与 BBT 渲染校验。
- 不要改 `title` 的大小写风格（句首大写 vs 标题式大写由 linter 管）。

## 4. 提案格式

`proposals/<citekey>.json`（或一个 JSON 数组文件）：

```json
{
  "key": "4UUB4NZD",
  "version": 1153,
  "citekey": "Lu2021a",
  "confidence": "high",
  "decision": "update",
  "fields": {"abstractNote": "全文摘要……", "pages": "e2021JA029550"},
  "creators": [{"creatorType": "author", "firstName": "San", "lastName": "Lu"}],
  "itemType": "journalArticle",
  "evidence": [
    {"field": "creators", "source": "https://doi.org/10.1029/2021JA029550", "quote": "and Ning Kang"}
  ],
  "notes": "中文理由：PDF 署名与 Crossref 均为 Ning Kang；库内 given 多出 'bo'，已删除。"
}
```

- `fields` 只放要改的字段；`creators` 只放**完整的新作者列表**（改作者时）；`decision=keep` 可不给 fields/creators。
- `creators` 与库内仅大小写不同时也会生效（比较区分大小写），不会被当作「无变化」静默忽略。
- 清空字段：`"fields": {"shortTitle": null}` 表示显式清空，必须配合 `apply --allow-clear`；缺该开关时忽略并告警。空串 `""` 始终只忽略（并提示改用 null），不会误清空。
- `url` 默认保留用户现值：提案改值或清空都会被忽略并告警；确需修改需 `apply --allow-url-change`（清空还需 `--allow-clear`）。
- `creators` 只接受完整合法列表：数组中有非对象条目、或某位既无 `lastName` 也无单字段 `name`（仅 `firstName`）时抛 `ProposalError`，该条提案被跳过（不会静默丢作者或把姓名降级）。
- `decision`：`update`（缺省）表示要写回，`keep` 表示核对后确认无需改动。`apply` 只写 `update`，跳过 `keep` 并打印计数；`decision` 其它取值会被跳过并告警。
- `version` **必填**且必须来自导出快照（`snapshot.json` 同 key 的 `version`）：缺 version、与快照不符、或与 Zotero 当前版本不符的提案都会被跳过（版本锁）；给了 `--run` 时还校验条目属于该批次快照。
- `evidence[].source` 写实际抓取的 URL；`quote` 写原文片段。不得虚构来源。缺 `evidence` 且缺 `notes` 的提案，`apply` 会打印「无来源可追溯」警告（§0.4），并记入日志。
- `confidence`：`high`（有权威来源直接支持）/`medium`（来源冲突或需人工确认）/`low`（存疑，建议 keep）。
- `--fields` 同时约束 `creators`：只有 `--fields` 里写了 `creators` 才会写作者列表。

## 5. 写回（先 dry-run）

```powershell
python "...\zc.py" apply --proposals .tmp/.../proposals --run .tmp/... --dry-run
python "...\zc.py" apply --proposals .tmp/.../proposals --run .tmp/... `
  --min-confidence high --only Lu2021a --fields creators
# 其它：--skip <key/citekey> 跳过指定条目；--out DIR 另存日志；--allow-type-change 才允许改条目类型；
#       --allow-clear 才允许清空字段（提案里写 null 的字段）；--allow-url-change 才允许改/清空 url
```

- `--dry-run` 只打印将提交的 patch；确认无误后再真正执行（会弹 Zotero 授权窗，勾选 Always Allow 后免弹）。BBT 不可用时，dry-run 会提示 citekey 保护已改用 Zotero `citationKey` 字段兜底、渲染校验已跳过。
- 非交互 stdin（DSH 工具环境）里 `input()` 会立即 EOF：**用户确认后加 `--yes`**；脚本检测到非交互 stdin 会打印提示并取消，不会挂起或抛 traceback。
- 写后做三重校验：重读条目、citekey 比对、Better CSL JSON 渲染（按 author/editor 角色比对姓名切分）；异常打印并写入日志。`von`/`van`/`de` 等前缀按 CSL `non-dropping-particle` 拼回 family 后比较，不会误报粒子姓名；仅真实切分/编码错误才报告。
- 有失败条目、写后校验异常、citekey 变化或渲染异常时退出码为 1（正常 0）。部分失败提示「写回已部分完成」，重试只需为失败条目重新生成提案。
- 用户确认后、实际写 Zotero 前先落盘一次 `status: pending` 日志（写成功后覆盖为 `written`），确保任何中断都留得下本次写回的范围与旧值。
- 任何写回中断（网络、Zotero 重启、412/401 重试失败）都会先落盘部分日志（`status: failed` + 已记录旧值），仍可用 `revert --log` 回滚已写入的条目（回滚会做版本与逐字段比对，分歧则跳过，见 §6）。
- 每次写回生成 `applied-<时间戳>.json`（含旧值、写后 version、warnings）与 `apply-report.json`，**不要删除**。

## 6. 回滚

```powershell
$zc = "$env:USERPROFILE\.dsh\skills\zotero-meta-calibrate\scripts\zc.py"
python $zc revert --log .tmp/.../applied-20261130-231500.json --dry-run
python $zc revert --log .tmp/.../applied-20261130-231500.json
```

- 回滚前比对「当前 version」与日志 `versions_after`（写后版本）：不一致说明写回后又被改过，**跳过该条并告警**；版本一致时仍会把当前值与日志 `new` 逐字段比对（DOI/页码等归一化），有分歧同样跳过；旧日志无 `versions_after` 时退回纯字段比对（容忍 Zotero 侧归一化差异）。
- 回滚也只写白名单字段：日志 `old` 里的白名单外字段（如手工改过的 `extra`、`citationKey`、`accessDate`）会告警忽略，不会写回；`old` 中白名单字段值非法（非字符串等）同样忽略。
- 避免回滚覆盖人工修正；仍要强制回滚需先手工核对，再用日志里的 `old` 处理。
- 回滚也能还原 `--allow-type-change` 造成的 `itemType` 变更。
- 产物 `reverted-<时间戳>.json`；有失败条目、或有条目被跳过而没回滚任何内容时，退出码为 1。

## 7. 故障排查

| 现象 | 处理 |
|---|---|
| Zotero 未运行 / 端口被占 | 报「无法连接本地 API」：启动 Zotero，确认 23119 端口；未开本地 API 时 export 报 HTTP 403（设置 → 高级 → 允许其他应用通信） |
| 写回报 401 | 授权 key 失效：重新运行并允许弹窗；本地 API 与写授权需 Zotero 10+ |
| 写回报 412 | Zotero 重启导致 server-ID 过期：`write_items_chunked` 会自动重新 ping + 重授权并重试一次；仍失败则见部分日志回滚 |
| `version` 不符被跳过 | 条目在导出后变化：重新 `export`，再校准该条 |
| BBT 不可用 | 打开 Zotero 确认 BBT 插件启用（JSON-RPC 端口 23119）。citekey 保护改用条目自带 `citationKey` 字段兜底（输出注明来源）；BBT 渲染校验会被跳过，不可当作已校验 |
| pdftotext 缺失 | 用 Zotero 自带 PDF 阅读器人工核对，并在提案 `notes`/分析中注明「无 PDF 证据」（`pdf_text` 是脚本产物，不要手改） |
| BBT 渲染异常（family/given 切分不一致） | 先修库内姓名切分（如 firstName 含多 token 被拆进 family），再重新导出 `.bib`；必要时 `revert --log` 回滚 |

## 8. 自检清单（交付前）

- [ ] 每条改动都有 `evidence`（真实 URL + 原文片段）或明确的 PDF 依据
- [ ] 姓名扩写均有可靠来源（或保留原缩写）；OpenAlex 只用了 `raw_author_name`
- [ ] 若修正姓名大小写，提案给出完整 creators，且写后 citekey/BBT 渲染校验均通过
- [ ] 提案 `version` 来自快照且与写回前当前版本一致（`apply` 未报 version 不符）
- [ ] 显式清空的字段使用 `null` + `--allow-clear`，dry-run 已确认，`applied-*.json` 保留旧值（可回滚）
- [ ] 只写了 `decision=update` 的提案；`keep` 的提案未被写回（`apply` 输出计数）
- [ ] `citekey` 写回前后未变（输出「citekey 校验：未变化 ✓」并注明来源；若为「跳过」则确认原因并人工核对）
- [ ] 无 BBT 渲染异常（若有，按 §7 修库内姓名切分）
- [ ] `applied-*.json` 已保留；用户已看 diff 并确认
- [ ] 修改过脚本后已运行回归测试（在本技能目录）：`python -m unittest discover -s scripts -p "test_*.py"`（`scripts/test_zc_patch.py` 覆盖作者大小写比较与 `von`/`van` 粒子姓名的渲染校验）
- [ ] 输出用中文，路径给出相对工作区的可点击位置
