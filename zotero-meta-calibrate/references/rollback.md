# 回滚（zotero-meta-calibrate）

`SKILL.md` §6 的细节：以 `revert` 按 `applied-*.json` 回滚已写入的改动。`$zc` 见 `SKILL.md` §1「命令约定」。

```powershell
python "$zc" revert --log .tmp/.../applied-20261205-091500123.json --dry-run
python "$zc" revert --log .tmp/.../applied-20261205-091500123.json --yes    # 用户确认回滚后；非交互环境需 --yes
```

- 先比对「当前 version」与日志 `versions_after`（写后版本）：不一致说明写回后又被改，**跳过并告警**；一致再逐字段比对当前值与日志 `new`（DOI 大小写、页码/卷期的连字符与空白归一化），有分歧同样跳过；旧日志无 `versions_after` 则退回纯字段比对。日志缺 key 的条目不参与并告警。
- 回滚仅写白名单字段：日志 `old` 中白名单外字段（如手工改的 `extra`、`citationKey`、`accessDate`）告警并忽略；`old` 中白名单字段值非法（非字符串，或 `creators` 含非法作者项时的整个字段）同样忽略并告警。回滚可还原 `--allow-type-change` 造成的 `itemType` 变更。
- 若需强制回滚以免覆盖人工修正，先手工核对，再用日志 `old` 处理。
- 产物 `reverted-<时间戳>.json` 默认写日志所在目录，可用 `--out` 更改；有失败条目，或有条目被跳过而未回滚任何内容时退出码 1；日志中无带字符串 `key` 的条目视为无需回滚，退出码 0。
