# 提案 schema（zotero-meta-calibrate 参考资料）

`SKILL.md` §4 的按需参考：编写 `proposals/<citekey>.json` 前应阅读本文件；最小骨架与四条硬规则见 `SKILL.md` §4。校验实现见 `scripts/zc_patch.py` 与 `scripts/zc.py`（`load_proposals`/`select_proposals`/`cmd_apply`）。

## 提案文件形态（`--proposals` 接受四种）

- 目录：按文件名排序读取其中所有 `*.json`；每个文件可以是单个提案对象，也可以是提案数组（目录内的对象不会解包 `items`）。
- 单个提案对象的 JSON 文件。
- 提案数组的 JSON 文件。
- 含 `items` 数组的 JSON 文件（`{"items": [...]}`；仅单文件形态会解包）。

每条提案通过 `key`（Zotero item key，字符串）定位条目；推荐每个文件一个提案，命名为 `proposals/<citekey>.json`。

## 版本锁与匹配字段

| 字段 | 规则 |
|---|---|
| `version` | 必填整数，必须等于 Zotero 当前 version；提供 `--run` 时还必须等于快照同 key 的 `version`，且条目属于该批次快照。缺失/不符会跳过该提案（不会强行覆盖）。导出后条目被修改过的，应重新导出。 |
| `citekey` | 可选。提供时，若当前能取得 citekey（BBT 或条目 `citationKey` 字段），必须一致，否则跳过；提供 `--run` 时，快照 citekey 与当前 citekey 均存在且不同也跳过（导出后变化）。当前无法取得 citekey 时无法比对，见 `SKILL.md` §5「未验证」。 |
| `key` | 必填字符串，且必须等于所读条目的 key；非字符串/缺失的提案被跳过。 |
| `decision` | 默认 `update`；`keep` 表示核对后无需改动，不写回（打印 keep 计数）；不区分大小写与空白；其他取值跳过并告警。 |
| `confidence` | `high`/`medium`/`low`（缺省或无法识别按 `low`）；`--min-confidence`（默认 `low`）高于该值时提案不写回。 |

- `--only`/`--skip` 按 key 或 citekey 过滤；`--fields` 为逗号分隔的字段名白名单（同时约束 `creators`，见下）；提供 `--fields` 时，与本批字段无交集的提案在筛选阶段被丢弃。

## `fields`：白名单与写值规则

- 白名单（`zc_patch.ALLOWED_FIELDS`，仅这些可写）：`title`、`shortTitle`、`abstractNote`、`publicationTitle`、`journalAbbreviation`、`volume`、`issue`、`pages`、`date`、`DOI`、`url`、`ISSN`、`ISBN`、`conferenceName`、`proceedingsTitle`、`place`、`publisher`、`organization`、`series`、`seriesTitle`、`seriesNumber`、`seriesText`、`language`、`edition`、`number`、`bookTitle`、`university`、`degree`、`thesisType`、`repository`、`archiveID`、`genre`。
- 受保护字段：永不写入，即使出现在提案中也会被忽略并告警。包括 `citationKey`、`extra`、`accessDate`、`tags`、`relations`、`collections`、`dateAdded`、`dateModified`、`contentType`、`charset`、`filename`、`linkMode`、`md5`、`mtime`、`note`、`annotations`、`attachments`、`children`。白名单外字段同样忽略并告警。
- `fields` 仅包含要修改的字段，值必须为字符串（非字符串字段名会被忽略）。与现值相同的字段不提交，比较前先归一化 DOI；提供 `--fields` 时，未启用的字段会被忽略并告警。
- 空串 `""` 始终仅被忽略（提示改用 `null`），不会清空字段。`null` 表示显式清空，必须加 `apply --allow-clear`；否则会被忽略并告警。**默认不清空字段**，缺省字段即保持不变。
- `url` 保护：库内 `url` 非空时，修改或清空默认都会被忽略并告警；修改需 `--allow-url-change`，清空还需同时提供 `--allow-clear`。库内 `url` 为空时允许直接写入（清空仍需 `--allow-clear`）。空串始终忽略。
- `itemType`：缺省保持当前类型；给出不同值时须加 `--allow-type-change` 才会修改（否则忽略并告警）；非字符串按提案无效跳过。修改类型可能影响字段与 BBT 渲染，属于高风险 opt-in 操作。

## `creators`：修改作者必须提供完整新列表

- `creators` 数组（省略或 `null` 表示不改）整体替换库内作者列表；顺序敏感；空数组会被忽略并告警（不会清空作者）。
- 每位作者必须是 JSON 对象，且至少有非空 `lastName` 或非空单字段 `name`（仅 `firstName` 无效）；`creatorType`/`name`/`firstName`/`lastName` 若提供且不为 `null`，必须为字符串；`creatorType` 为空串时回退为 `author`。
- 以下情形会使整条提案无效并跳过，不会静默丢失作者、降级姓名或抛出异常：`creators` 不是数组；有元素不是对象；上述任一字段不是字符串或 `null`；某位既无非空 `lastName` 也无非空 `name`。`fields` 不是对象、`key`/`itemType` 类型不符、`version` 非整数同样跳过。
- 提供 `--fields` 但其中没有 `creators` 时，作者列表会被忽略并告警；只有 `--fields creators` 才会写入作者。`name` 用于中文名、机构名等单字段姓名。
- 比较使用 `creators_equal`（NFC + 空白折叠，默认区分大小写、顺序敏感）；仅大小写不同的修正是实际变更。写后 BBT 渲染校验见 troubleshooting「姓名与 BBT 渲染」。

## `evidence` 与 `notes`

- 有实际变更的 `update` 提案若 `evidence` 为空或缺失，`apply` 会追加并打印「无来源可追溯」警告、写入日志；**不阻断写入、不改变退出码**，且仅有 `notes` 不能替代 `evidence`。无变更的提案不触发该警告。
- `evidence[]` 建议填写 `{"field": "<字段>", "source": "<实际 URL 或 PDF 页码>", "quote": "<原文片段>"}`；脚本不校验证据质量，“无来源不修改”这一要求依靠提案阶段的 agent 纪律落实（`SKILL.md` §0.4）。
- `notes` 填写中文理由、冲突或不确定之处，可配合 `decision=keep` 说明不修改的原因。
