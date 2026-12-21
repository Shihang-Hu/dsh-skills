# 故障排查（zotero-meta-calibrate）

`SKILL.md` §7 的按需参考：按现象定位并处理；`$zc` 命令约定见 `SKILL.md` §1。命令行选项与默认值以各子命令 `--help` 为准。

## 现象与处理

| 现象 | 处理 |
|---|---|
| Zotero 未运行 / 端口被占 | 「无法连接本地 API」：启动 Zotero，确认 23119 端口空闲；未开本地 API 时 export 报 HTTP 403，在 Zotero 设置 → 高级勾选「允许此计算机上的其他应用程序与 Zotero 通信」。非默认端口用环境变量 `ZOTERO_BASE_URL` / `BBT_RPC_URL` 覆盖 |
| 写回返回 401 | 授权 key 失效（Zotero 重启或授权过期）：脚本自动重新授权并重试一次；仍失败按部分日志回滚。写授权经 `POST http://127.0.0.1:23119/api/local/authorize`；脚本不查 Zotero 版本（本机 10.0.10，2026-12-08 实测，本地 API 已开启） |
| 写回返回 412 | Zotero 重启致 server-ID 过期：`write_items_chunked` 自动重新 ping + 重授权并重试一次；仍失败按部分日志回滚 |
| 授权弹窗异常 | HTTP 429：等约一分钟再试；「弹窗中被拒绝写入授权」：重试并在弹窗选允许（可勾 Always Allow 免后续重复弹窗） |
| 读取失败（文件不存在/JSON 损坏） | 查 `--run`/`--log`/`--proposals` 路径与 JSON 语法；脚本以退出码 1 结束 |
| 预检报「K 条来源未取到数据」「预检异常」或「全部 N 条预检失败」 | 查 `✗` 行错误与「evidence.json 与预检失败」；这些条目**未比对**，不能视为已核对 |
| 提案被跳过 / 写回 0 条 | 按输出中的跳过原因查：`--only`/`--skip`/`--min-confidence`/`--fields` 过滤、`decision=keep`、citekey 不符或提案无实际变更；`version` 不符多因导出后条目被改，应重新 `export` 再校准。字段规则见 `references/proposal-schema.md` |
| BBT 不可用 | 在 Zotero 确认 BBT 已启用（JSON-RPC：`http://127.0.0.1:23119/better-bibtex/json-rpc`）。citekey 保护回退为条目 `citationKey`，输出注明来源；渲染校验跳过，不能视为已校验。写回仍可能退出码 0，见「写回日志与退出码」 |
| pdftotext 缺失 | 装 poppler/MiKTeX，或设环境变量 `PDFTOTEXT` 指向可执行文件（脚本自动探测 PATH、MiKTeX、`PDFTOTEXT`）；仍不可用时用 Zotero 自带 PDF 阅读器人工核对，并在提案 `notes` 或分析中注明「无 PDF 证据」；`pdf_text` 是脚本产物，不得手改 |
| BBT 渲染异常（family/given 切分不一致） | 先修正库内姓名切分（如 firstName 含多 token 被拆入 family），重新导出 `.bib`；必要时 `revert --log` 回滚。出现「BBT 渲染校验未完成」或 `render_skipped` 表示写回成功但该条**未校验**（可能因 BBT CSL 导出失败或缺 citekey）；查 BBT 后重跑校验或回滚，不能视为通过。机理见「姓名与 BBT 渲染」 |

## evidence.json 与预检失败

- 来源请求重试（`zc_sources.py`）：Crossref/OpenAlex 对 HTTP 429/500/502/503/504 与网络错误（`URLError`、超时、`OSError`）共 3 次，间隔 1.5s、3s；404 视为无此 DOI，不重试；其他 HTTP 错误或响应非 JSON 不重试，记来源错误。arXiv 共 2 次，间隔 2s，含网络失败、HTTP 错误或 XML 解析失败。
- 有 DOI 却未从 Crossref/OpenAlex 取到数据（网络失败或两源均 404）的条目，记 `field=sources` 告警级提示；摘要单列「K 条来源未取到数据」并逐条打印 `✗`，不计入「有告警级差异」条数，`meta.source_unavailable` 同步计数。
- `precheck_item` 顶层异常逐条打印 `✗ … 预检异常`，计入 `meta.errors` 与 `meta.source_unavailable`，并与非 404 取证失败合并为 `meta.failed`。404 按来源逐个判定：一源 404、另一源网络失败仍计取证失败；两源均 404 不计。`meta.count` 为本批条目数，`meta.flagged` 为有任意 `hints` 的条数，`meta.warn` 为有告警级字段差异的条数（不含 info 与 `field=sources`）。
- 退出码：未命中任何条目（快照为空，或 `--only`/`--limit` 未命中）为 1；`meta.failed` 覆盖全部条目为 1（每条为预检异常或非 404 取证失败）；两源均 404 不算失败，仅提示；部分失败或未取到数据时整批仍为 0。**退出码 0 不代表每条都核对过**。
- 带 `error`、打印 `✗`、或计入 `meta.source_unavailable`/`meta.errors`/`meta.failed` 的条目均**未比对**，不能视为已核对；修复网络或脚本、核对 DOI 后重跑 `precheck`，或人工取证后再写提案。

## 写回日志与退出码

- 写入前先存 `status: pending` 的 `applied-<时间戳>.json` 与 `apply-report.json`（用户已确认、尚未写入）；成功后覆盖 `status: written`；中断（网络、Zotero 重启、401/412 重试失败）写 `status: failed` 与 `error`，保留旧值与本次写回范围，可用 `revert --log` 回滚已写入条目。
- 写后三重校验：①重读条目逐字段比对（`field_issues`）；②比对写回前后 citekey（`citekey_changed`）；③Better CSL JSON 渲染，按 author/editor 角色比对姓名切分（`render_issues`）。`von`/`van`/`de` 等前缀按 CSL `non-dropping-particle` 拼回 family 后比较，正常粒子姓名不误报。CSL 无法取得的条目按 key 与原因记入 `render_skipped` 并告警（BBT 不可用、写后重读未返回该条目、写后无可用 citekey、CSL 导出失败或漏 citekey）。
- BBT 探活成功但 CSL 导出失败或漏掉已改 `creators` 的 citekey：日志仍 `status: written`，但该条未校验且退出码 1；无作者变更的未校验条目仅告警（`render_skipped` 不进 `bad`）。BBT 不可用或写后无可用 citekey 时同样仅告警，退出码可为 0；脚本末尾额外打印「退出码 0 … 不得视为已校验」。
- 退出码：有失败条目、`field_issues`、`citekey_changed`、`render_issues`，或 BBT 可用但已改 creators 的条目未校验（`render_blocking`）→ 1；正常 0；读取失败/Zotero 访问失败 → 1；参数错误 → 2；用户中断（Ctrl-C）→ 130。**`render_skipped` 本身不进 `bad`；退出 0 仅表示未检出异常，不表示已校验。**
- 有失败条目时提示「写回已部分完成」；重试只为失败条目重新生成提案。`--dry-run` 仅只读预览，不写入、不生成写回日志。
- 401/412 的自动重新授权或重新 ping 仅重试一次；仍失败则抛异常，按「中断」写 `failed`，可依 `applied-*.json` 用 `revert --log` 部分回滚（`references/rollback.md`）。

## 姓名与 BBT 渲染

- OpenAlex 的 `display_name` 可能混入消歧别名（如 `Ning Kang` → `Ning bo Kang`），仅用 `raw_author_name`；多一 token 未必是「全名」。有一位作者缺 `raw`，该条整个来源不做姓名比对，不回退 `display`。`hints` 也不比较姓名内部顺序，姓/名颠倒须人工核对。
- `hints` 仅为差异线索，须以 PDF 首页、出版社页面等来源复核，非最终结论。
- 缩写扩写（如 `P. L.` → `Philip L.`）须有可靠来源确认全名；不能确认保留原缩写，不猜测。姓名大小写（如 `Von Stechow` → `von Stechow`）属可写差异：`creators_equal` 默认区分大小写（仅 NFC + 空白折叠），提案须给完整作者列表。不得改 `title` 的大小写风格；句首大写或标题式大写由引用样式决定。
- BBT 姓/名切分：库内 `firstName` 多 token（如 `Ning bo`）时，BBT 可能将 family 切为 `bo Kang`，致 `.bib` 作者字段错误。`apply` 写后校验报告 `render_issues`/`render_skipped`；先修正库内姓名切分，重导 `.bib`；必要时 `revert --log` 回滚。写后未校验的条目不得视为通过。
