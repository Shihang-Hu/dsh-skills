---
name: zotero-meta-calibrate
description: 用 DSH 的联网/PDF 能力校准 Zotero 文献元数据并安全写回：导出结构化快照（默认最近 24 小时新增，可全库）→ 联网/PDF 取证与提案 → 版本锁写回 + citekey 保护 + BBT 渲染校验。当需要修复 Zotero 中作者、标题、卷期页码、摘要等元数据错误，或核查「通过标识符更新元数据」留下的错漏时使用。
metadata:
  version: "1.8"
  updated: "2026-12-05"
  location: "user-level (~/.dsh/skills)，全机器可用"
---

# Zotero 元数据校准（DSH 主导取证 + 确定性 IO）

本技能把「判断」交给 DSH（联网、抓页面、读 PDF、派子代理），「IO」交给 `scripts/` 下的确定性脚本（stdlib-only，`python` 直接运行）。三步：**导出 → 校准 → 写回**。脚本固定读写个人库（`users/0`，即 Zotero 中的 My Library），群组库不在此技能范围。

## 0. 硬约束（不可商量）

1. **citekey 永不修改**：写回前后都用 BBT citationkey 校验（BBT 不可用时退回条目自带 `citationKey` 字段，见 §7）；若变化，立即报告并保留 `applied-*.json` 供回滚。
2. **只写白名单字段**（`zc_patch.ALLOWED_FIELDS`：题名、摘要、期刊、卷期、页码、日期、DOI、语言等，作者列表单独校验），绝不写 `extra`、`tags`、`citationKey`、`relations`、时间戳。默认不清空字段（缺省与空串忽略）；显式清空必须提案写 `null` 且加 `--allow-clear`。`url` 仅在库内已有值时受保护：改值/清空都被忽略并告警，需 `apply --allow-url-change`（清空还需 `--allow-clear`）；库内 url 为空时允许写入。提案 `creators` 必须是完整合法列表（每位有 `lastName` 或单字段 `name`），否则该条提案被判无效并跳过。
3. **版本锁**：写回提案必须带导出时的 `version`；导出后条目被改过就重新导出，不得强行覆盖。
4. **证据优先**：没有可核对来源（PDF、Crossref、OpenAlex、出版社页面）的改动一律不改；`decision=keep` 也是合格结论。不得凭记忆补全作者、页码、年份。
5. **姓名可以扩写**：有可靠来源（出版方原始串、ORCID 等）时允许缩写扩写为全名，但不得凭空补全；确属错误（错拼、姓/名颠倒、漏作者、多余 token）才必须改。姓名大小写（如德文 `von`/`van` 前缀小写）属可写差异。
6. 写入前必须让用户看到 diff 并确认；`--yes` 只在用户明确同意后使用。

## 1. 导出（只读）

```powershell
$zc = "$env:USERPROFILE\.dsh\skills\zotero-meta-calibrate\scripts\zc.py"
python $zc export --out .tmp/zotero-calibrate-20261205-0900          # 默认：最近 24h 新增
# 全库：--all   限定条数：--limit 20   时间窗：--hours 48   按类型：--types journalArticle
# 只导某条：--citekeys Lu2021a（需 BBT；不可用时退回条目 citationKey 字段，可能不全）或 --keys <itemKey>
# 不含 PDF：--no-pdf   PDF 页数：--pdf-pages 2   每篇文本上限：--pdf-chars 6000
```

`--types` 与「最近 24h 新增」叠加；按类型全库导出需同时给 `--all`。给了 `--all`/`--citekeys`/`--keys` 时 `--hours` 失效；`--limit` 在过滤后截断。显式给了 `--citekeys/--keys` 却匹配 0 条时以非零退出（多为拼写错，或 BBT/citationKey 都不可用）。

产物：`snapshot.json`（全字段备份、`version`、`citekey`、`pdf.path`、`pdf_text` 前 2 页、`suspect_reasons`、`collections`）与 `index.md`（总览表）。**导出即写前备份，不要删除**。`suspect_reasons` 只是启发式线索（缺作者/DOI/日期/页码、标题全大写、姓名疑似颠倒等），不是结论。

## 2. 预检（可选，强烈建议）

```powershell
python "...\zc.py" precheck --run .tmp/zotero-calibrate-20261205-0900 --concurrency 4
# 只预检某条：--only Lu2021a    最多 N 条：--limit 20    另存目录：--out DIR    不查 arXiv：--no-arxiv
```

产出 `evidence.json`：每条含 Crossref/OpenAlex/arXiv 的原始字段（作者、题名、卷期页、日期等）、`hints`（确定性差异提示）与 `style_diffs`（仅缩写/全名差异，**不强制改写**）。`hints` 只是线索；OpenAlex 姓名只看 `sources.openalex.authors[].raw`（出版方原始串），`display` 是消歧产物，不可当证据；hints 不比较姓名内部顺序（姓/名颠倒需人工核对）。来源请求失败会自动重试（429/5xx/网络错误最多 3 次，404 视为无此 DOI）；没有命中条目、或所有条目预检失败时退出码为 1。

## 3. 校准（DSH 主导）

对每条待校准条目：

1. 从 `snapshot.json` 取当前元数据与 `pdf_text`，从 `evidence.json` 取来源数据与 `hints`。
2. **取证与判定**：优先读 PDF 首页（`pdf.path`，用 `pdftotext -enc UTF-8 -f 1 -l 2`；用法见 `paper-translation` 技能），再用 Crossref/OpenAlex/出版社页面/arXiv 交叉核对。`pdf_text` 为空时明确记录「无 PDF 证据」。逐字段结论只改有证据的错误，判定优先级：PDF 首页 > 出版社/Crossref > OpenAlex > 其他。
3. **写提案**：`proposals/<citekey>.json`（格式见 §4）。多条时用 workflow 工具按条目并行分派，子代理各写自己的文件，不要并发写同一文件。

姓名纪律（务必遵守）：

- OpenAlex `display_name` 可能混入消歧别名（例：`Ning Kang` → `Ning bo Kang`），只能用 `raw_author_name`；多一个 token 未必是「全名」。
- 缩写扩写可以接受（`P. L.` → `Philip L.`），但必须有可靠来源能确认全名；确认不了就保留原缩写，不要猜。
- 改作者前评估 BBT 渲染：库内 `firstName` 多 token（如 `Ning bo`）时，BBT 可能把 family 切成 `bo Kang`，导致 `.bib` 作者字段错误；`apply` 写后校验会报告，处理见 §7。
- 大小写修正（如 `Von Stechow` → `von Stechow`）可写回：`creators_equal` 默认区分大小写（仅 NFC + 空白折叠），提案须给完整作者列表。
- 不要改 `title` 的大小写风格（句首大写/标题式大写由引用样式决定，不在元数据校准范围）。

## 4. 提案格式

`proposals/<citekey>.json`（`--proposals` 也可指向一个 JSON 数组文件或含 `items` 的文件）：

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

- `fields` 只放要改的字段，字段名须在白名单内（白名单外/受保护字段忽略并告警）；`creators` 只放**完整的新作者列表**（改作者时）；`decision=keep` 可不给 `fields`/`creators`。
- `decision`：`update`（缺省）表示要写回，`keep` 表示核对后确认无需改动，大小写不敏感。`apply` 只写 `update`，跳过 `keep` 并打印计数；其它取值会被跳过并告警。
- `version` **必填**且必须等于 Zotero 当前版本；给了 `--run` 时还要求等于 `snapshot.json` 同 key 的 `version`、且条目属于该批次快照。任一不符的提案被跳过（版本锁）。
- `citekey` 可选，但若给出，须与库内当前 citekey、快照 citekey 一致，否则跳过（防止提案套错条目）。
- 清空字段：`"fields": {"shortTitle": null}` 表示显式清空，必须配合 `apply --allow-clear`；缺该开关时忽略并告警。空串 `""` 始终只忽略（并提示改用 null），不会误清空。
- `creators` 只接受完整合法列表：非对象条目、或仅给 `firstName` 的条目都会判该提案无效并跳过（不会静默丢作者或降级姓名）；`key`/`itemType` 类型不符同样按提案无效跳过。
- `evidence[].source` 写实际抓取的 URL；`quote` 写原文片段，不得虚构来源。有变更但缺 `evidence` 且缺 `notes` 时，`apply` 打印「无来源可追溯」警告（§0.4）并记入日志。
- `confidence`：`high`（有权威来源直接支持）/`medium`（来源冲突或需人工确认）/`low`（存疑，建议 keep）；缺省按 `low` 处理，`--min-confidence` 高于该值的提案不写回。
- `--fields` 同时约束 `creators`：只有 `--fields` 里写了 `creators` 才会写作者列表。

## 5. 写回（先 dry-run）

```powershell
python "...\zc.py" apply --proposals .tmp/.../proposals --run .tmp/... --dry-run
python "...\zc.py" apply --proposals .tmp/.../proposals --run .tmp/... `
  --min-confidence high --only Lu2021a --fields creators
# 其它：--skip <key/citekey> 跳过指定条目；--out DIR 另存日志；--allow-type-change 才允许改条目类型；
#       --allow-clear 才允许清空字段（提案里写 null 的字段）；--allow-url-change 才允许改/清空 url
```

- 强烈建议每次都给 `--run`：省略后只与 Zotero 当前 version 比对，不做快照批次/citekey 交叉校验。`--out` 缺省为 run 目录（无 `--run` 时为当前目录）。
- `--dry-run` 只打印将提交的 patch；确认无误后再真正执行（会弹 Zotero 授权窗，勾选 Always Allow 后免弹）。BBT 不可用时，dry-run 会提示 citekey 保护已改用 Zotero `citationKey` 字段兜底、渲染校验已跳过。
- 非交互 stdin（DSH 工具环境）里 `input()` 会立即 EOF：**用户确认后加 `--yes`**；脚本检测到非交互 stdin 会打印提示并取消，不会挂起或抛 traceback。
- 写后做三重校验：重读条目、citekey 比对、Better CSL JSON 渲染（按 author/editor 角色比对姓名切分）；异常打印并写入日志。`von`/`van`/`de` 等前缀按 CSL `non-dropping-particle` 拼回 family 后比较，不会误报粒子姓名；仅真实切分/编码错误才报告。
- 有失败条目、写后校验异常、citekey 变化或渲染异常时退出码为 1（正常 0）。部分失败提示「写回已部分完成」，重试只需为失败条目重新生成提案。
- 用户确认后、实际写 Zotero 前先落盘一次 `status: pending` 日志（写成功后覆盖为 `written`）；任何写回中断（网络、Zotero 重启、401/412 重试失败）都会落盘 `status: failed` + 已记录旧值与本次写回范围，仍可用 `revert --log` 回滚已写入的条目（§6）。
- 每次写回生成 `applied-<时间戳>.json`（含旧值、写后 version、warnings）与 `apply-report.json`，**不要删除**。

## 6. 回滚

```powershell
python "...\zc.py" revert --log .tmp/.../applied-20261205-091500.json --dry-run
python "...\zc.py" revert --log .tmp/.../applied-20261205-091500.json --yes    # 用户确认回滚后；非交互环境需 --yes
```

- 回滚前比对「当前 version」与日志 `versions_after`（写后版本）：不一致说明写回后又被改过，**跳过该条并告警**；版本一致时再把当前值与日志 `new` 逐字段比对（DOI 大小写、页码/卷期的连字符与空白做归一化），有分歧同样跳过；旧日志无 `versions_after` 时退回纯字段比对。日志缺 key 的条目不参与回滚并告警。
- 回滚也只写白名单字段：日志 `old` 里的白名单外字段（如手工改过的 `extra`、`citationKey`、`accessDate`）会告警忽略，不会写回；`old` 中白名单字段值非法（非字符串等）同样忽略。回滚也能还原 `--allow-type-change` 造成的 `itemType` 变更。
- 避免回滚覆盖人工修正；仍要强制回滚需先手工核对，再用日志里的 `old` 处理。
- 产物 `reverted-<时间戳>.json`（默认写日志所在目录，`--out` 可改）；有失败条目、或有条目被跳过而没回滚任何内容时，退出码为 1。

## 7. 故障排查

| 现象 | 处理 |
|---|---|
| Zotero 未运行 / 端口被占 | 报「无法连接本地 API」：启动 Zotero，确认 23119 端口未被占用；未开本地 API 时 export 报 HTTP 403，在 Zotero 设置 → 高级勾选「允许此计算机上的其他应用程序与 Zotero 通信」。端口非默认时可用环境变量 `ZOTERO_BASE_URL` / `BBT_RPC_URL` 覆盖 |
| 写回报 401 | 授权 key 失效（Zotero 重启、授权过期）：脚本自动重新授权并重试一次；仍失败则按部分日志回滚。写授权走 `POST http://127.0.0.1:23119/api/local/authorize`；脚本不检查 Zotero 版本（本机为 10.0.8，本地 API 开关已开启） |
| 写回报 412 | Zotero 重启导致 server-ID 过期：`write_items_chunked` 自动重新 ping + 重授权并重试一次；仍失败则见部分日志回滚 |
| 授权弹窗异常 | 报 HTTP 429：等约一分钟再试；报「弹窗中被拒绝写入授权」：重试并在弹窗中允许（可勾选 Always Allow 免后续弹窗） |
| 读取失败（文件不存在/JSON 损坏） | 检查 `--run`/`--log`/`--proposals` 路径与 JSON 语法；脚本以退出码 1 结束 |
| 提案被跳过 / 写回 0 条 | 按输出里的跳过原因逐条查：`--only`/`--skip`/`--min-confidence`/`--fields` 过滤、`decision=keep`、citekey 不符、或提案没有实际变更；`version` 不符多为导出后条目被改，重新 `export` 再校准 |
| BBT 不可用 | 打开 Zotero 确认 BBT 插件启用（JSON-RPC：`http://127.0.0.1:23119/better-bibtex/json-rpc`）。citekey 保护改用条目自带 `citationKey` 字段兜底（输出注明来源）；BBT 渲染校验被跳过，不可当作已校验 |
| pdftotext 缺失 | 安装 poppler/MiKTeX，或设环境变量 `PDFTOTEXT` 指向可执行文件（脚本自动探测 PATH、MiKTeX 与 `PDFTOTEXT`）；仍不可用时用 Zotero 自带 PDF 阅读器人工核对，并在提案 `notes`/分析中注明「无 PDF 证据」（`pdf_text` 是脚本产物，不要手改） |
| BBT 渲染异常（family/given 切分不一致） | 先修库内姓名切分（如 firstName 含多 token 被拆进 family），再重新导出 `.bib`；必要时 `revert --log` 回滚 |

## 8. 自检清单（交付前）

- [ ] 每条改动都有 `evidence`（真实 URL + 原文片段）或明确的 PDF 依据
- [ ] 姓名扩写均有可靠来源（或保留原缩写）；OpenAlex 只用了 raw_author_name
- [ ] 姓名大小写修正给出完整 creators；写后 citekey 与 BBT 渲染校验均通过（`render_issues` 为空，否则按 §7 处理）
- [ ] 提案 `version` 来自快照且与写回前当前版本一致（`apply` 未报 version 不符）
- [ ] 显式清空字段用 `null` + `--allow-clear`，dry-run 已确认，`applied-*.json` 保留旧值
- [ ] 只写回 `decision=update` 的提案（`keep` 未写回，输出有计数）
- [ ] `applied-*.json` 已保留；用户已看 diff 并确认
- [ ] 改过脚本后已在本技能目录跑回归测试：`python -m unittest discover -s scripts -p "test_*.py"`（不联网、不连 Zotero/BBT）
