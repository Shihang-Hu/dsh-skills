# 提案 schema（zotero-meta-calibrate）

`SKILL.md` §4 的按需参考：编写 `proposals/<citekey>.json` 前阅读；骨架与硬规则见 `SKILL.md` §4。校验实现在 `scripts/zc_patch.py` 与 `scripts/zc.py`（`load_proposals`/`select_proposals`/`cmd_apply`）。

## 提案文件形态（`--proposals` 接受四种）

- 目录：按文件名排序读取其中全部 `*.json`；每文件可为单个提案对象或提案数组（目录内对象不解包 `items`）。
- 单提案对象的 JSON 文件。
- 提案数组的 JSON 文件。
- 含 `items` 数组的 JSON 文件（`{"items": [...]}`；仅单文件形态解包）。

每条以 `key`（Zotero item key，字符串）定位条目；推荐每文件一提案，命名 `proposals/<citekey>.json`。

## 版本锁与匹配字段

| 字段 | 规则 |
|---|---|
| `version` | 必填整数，须等于 Zotero 当前 version；有 `--run` 时还须等于快照同 key 的 `version`，且条目属于该批次快照。缺失/不符跳过，不强行覆盖；导出后改过须重新导出。 |
| `citekey` | 可选。提供时若当前可取得 citekey（BBT 或 `citationKey`），须一致，否则跳过；有 `--run` 时快照与当前 citekey 均存在且不同也跳过。当前无法取得时无法比对，见 `SKILL.md` §5「未验证」。 |
| `key` | 必填字符串，须等于所读条目 key；缺失或非字符串跳过。 |
| `decision` | 默认 `update`；`keep` 表示核对后无需改动，不写回（打印 keep 计数）；不区分大小写与空白；其他值跳过并告警。 |
| `confidence` | `high`/`medium`/`low`（缺省或无法识别为 `low`）；`--min-confidence`（默认 `low`）高于该值时提案不写回。 |

- `--only`/`--skip` 按 key 或 citekey 过滤；`--fields` 为逗号分隔字段名白名单（同时约束 `creators`）；有 `--fields` 时与当前字段无交集的提案在筛选阶段丢弃。

## `fields`：白名单与写值规则

- 白名单（`zc_patch.ALLOWED_FIELDS`，仅可写这些）：`title`、`shortTitle`、`abstractNote`、`publicationTitle`、`journalAbbreviation`、`volume`、`issue`、`pages`、`date`、`DOI`、`url`、`ISSN`、`ISBN`、`conferenceName`、`proceedingsTitle`、`place`、`publisher`、`organization`、`series`、`seriesTitle`、`seriesNumber`、`seriesText`、`language`、`edition`、`number`、`bookTitle`、`university`、`degree`、`thesisType`、`repository`、`archiveID`、`genre`。
- 受保护字段（永不写入，出现即忽略并告警）：`citationKey`、`extra`、`accessDate`、`tags`、`relations`、`collections`、`dateAdded`、`dateModified`、`contentType`、`charset`、`filename`、`linkMode`、`md5`、`mtime`、`note`、`annotations`、`attachments`、`children`；白名单外字段同样处理。
- `fields` 仅含待改字段，值须为字符串（非字符串字段名忽略）。与现值相同不提交，比较前归一化 DOI；有 `--fields` 时未启用字段忽略并告警。
- 空串 `""` 仅忽略（提示改用 `null`），不清空；`null` 为显式清空，须加 `apply --allow-clear`，否则忽略并告警。默认不清空，缺省即保持。
- `url`：库内非空时，修改或清空默认忽略并告警；修改需 `--allow-url-change`，清空另需 `--allow-clear`；原为空时可直接写（清空仍需 `--allow-clear`）。空串始终忽略。
- `itemType`：缺省保持；给不同值须加 `--allow-type-change`，否则忽略并告警；非字符串按提案无效跳过。修改类型可能影响字段与 BBT 渲染，属高风险 opt-in。

## `creators`：修改作者须给完整新列表

- `creators`（省略或 `null` 表示不改）整体替换作者列表；顺序敏感；空数组忽略并告警，不清空作者。
- 每位须为 JSON 对象，至少有非空 `lastName` 或非空单字段 `name`（仅 `firstName` 无效）；`creatorType`/`name`/`firstName`/`lastName` 若提供且非 `null` 须为字符串；`creatorType` 空串回退 `author`。
- 以下使整条提案无效并跳过（不静默丢作者、降级姓名或抛异常）：`creators` 非数组；有元素非对象；上述字段非字符串或 `null`；某位既无非空 `lastName` 也无非空 `name`。`fields` 非对象、`key`/`itemType` 类型不符、`version` 非整数同样跳过。
- 有 `--fields` 但无 `creators` 时忽略作者列表并告警；仅 `--fields creators` 才写作者。`name` 用于中文名、机构名等单字段姓名。
- 比较用 `creators_equal`（NFC + 空白折叠，默认区分大小写、顺序敏感）；仅大小写不同属实际变更。写后 BBT 校验见 troubleshooting「姓名与 BBT 渲染」。

## `evidence` 与 `notes`

- 有实际变更的 `update` 提案若 `evidence` 缺失或为空，`apply` 追加并打印「无来源可追溯」警告、写入日志；**不阻断写入、不改变退出码**；仅有 `notes` 不能替代。无变更的提案不触发。
- `evidence[]` 建议：`{"field": "<字段>", "source": "<实际 URL 或 PDF 页码>", "quote": "<原文片段>"}`；脚本不校验证据质量，“无来源不修改”靠提案阶段的 agent 纪律（`SKILL.md` §0.4）。
- `notes` 写中文理由、冲突或不确定处，可配合 `decision=keep` 说明不改原因。
