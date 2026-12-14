# 故障排查（zotero-meta-calibrate 参考资料）

SKILL.md §7 的完整对照表：先按现象定位，再按处理列操作。

| 现象 | 处理 |
|---|---|
| Zotero 未运行 / 端口被占 | 报「无法连接本地 API」：启动 Zotero，确认 23119 端口未被占用；未开本地 API 时 export 报 HTTP 403，在 Zotero 设置 → 高级勾选「允许此计算机上的其他应用程序与 Zotero 通信」。端口非默认时可用环境变量 `ZOTERO_BASE_URL` / `BBT_RPC_URL` 覆盖 |
| 写回报 401 | 授权 key 失效（Zotero 重启、授权过期）：脚本自动重新授权并重试一次；仍失败则按部分日志回滚。写授权走 `POST http://127.0.0.1:23119/api/local/authorize`；脚本不检查 Zotero 版本（本机为 10.0.10，2026-12-08 实测，本地 API 开关已开启） |
| 写回报 412 | Zotero 重启导致 server-ID 过期：`write_items_chunked` 自动重新 ping + 重授权并重试一次；仍失败则见部分日志回滚 |
| 授权弹窗异常 | 报 HTTP 429：等约一分钟再试；报「弹窗中被拒绝写入授权」：重试并在弹窗中允许（可勾选 Always Allow 免后续弹窗） |
| 读取失败（文件不存在/JSON 损坏） | 检查 `--run`/`--log`/`--proposals` 路径与 JSON 语法；脚本以退出码 1 结束 |
| 预检报「K 条来源未取到数据」「预检异常」或 `✘ 全部 N 条预检失败` | Crossref/OpenAlex 不可达（断网、代理、TLS 被重置）或 DOI 在两源都查不到：看 `✗` 行的错误；`✗ … 预检异常` 是脚本异常（看 `meta.errors`），同样计入未取到结果与「全部失败」判定。网络问题或脚本异常修复后重跑 `precheck`；404 则核对 DOI 是否写错。这些条目**没有做过比对**，不能当作已核对 |
| 提案被跳过 / 写回 0 条 | 按输出里的跳过原因逐条查：`--only`/`--skip`/`--min-confidence`/`--fields` 过滤、`decision=keep`、citekey 不符、或提案没有实际变更；`version` 不符多为导出后条目被改，重新 `export` 再校准 |
| BBT 不可用 | 打开 Zotero 确认 BBT 插件启用（JSON-RPC：`http://127.0.0.1:23119/better-bibtex/json-rpc`）。citekey 保护改用条目自带 `citationKey` 字段兜底（输出注明来源）；BBT 渲染校验被跳过，不可当作已校验 |
| pdftotext 缺失 | 安装 poppler/MiKTeX，或设环境变量 `PDFTOTEXT` 指向可执行文件（脚本自动探测 PATH、MiKTeX 与 `PDFTOTEXT`）；仍不可用时用 Zotero 自带 PDF 阅读器人工核对，并在提案 `notes`/分析中注明「无 PDF 证据」（`pdf_text` 是脚本产物，不要手改） |
| BBT 渲染异常（family/given 切分不一致） | 先修库内姓名切分（如 firstName 含多 token 被拆进 family），再重新导出 `.bib`；必要时 `revert --log` 回滚。若输出「BBT 渲染校验未完成」/日志出现 `render_skipped`，说明写回已成功但该条**未校验**（BBT CSL 导出失败或缺 citekey）；检查 BBT 后重跑校验或回滚，勿当作通过 |
