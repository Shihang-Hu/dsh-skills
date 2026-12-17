# 回滚（zotero-meta-calibrate 参考资料）

SKILL.md §6 的细节：用 `revert` 按 `applied-*.json` 回滚已写入的改动。命令中的 `$zc` 见 SKILL.md §1「命令约定」。

```powershell
python "$zc" revert --log .tmp/.../applied-20261205-091500123.json --dry-run
python "$zc" revert --log .tmp/.../applied-20261205-091500123.json --yes    # 用户确认回滚后；非交互环境需 --yes
```

- 回滚前比对「当前 version」与日志 `versions_after`（写后版本）：不一致说明写回后又被修改，**跳过该条并告警**；版本一致时再把当前值与日志 `new` 逐字段比对（DOI 大小写、页码/卷期的连字符与空白做归一化），有分歧同样跳过；旧日志无 `versions_after` 时退回纯字段比对。日志缺 key 的条目不参与回滚并告警。
- 回滚同样仅写入白名单字段：日志 `old` 中的白名单外字段（如手工修改过的 `extra`、`citationKey`、`accessDate`）会被告警并忽略，不会写回；`old` 中白名单字段值非法（非字符串，或 `creators` 中存在非法作者项时的整个字段）同样会被忽略并告警。回滚也能还原 `--allow-type-change` 造成的 `itemType` 变更。
- 为避免回滚覆盖人工修正，若仍需强制回滚，应先手工核对，再使用日志中的 `old` 处理。
- 产物 `reverted-<时间戳>.json` 默认写入日志所在目录，可用 `--out` 更改；有失败条目，或有条目被跳过而未回滚任何内容时，退出码为 1；日志中没有任何带字符串 `key` 的条目时视为无需回滚，退出码为 0。
