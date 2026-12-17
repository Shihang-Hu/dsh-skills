# 故障排查（zotero-meta-calibrate 参考资料）

`SKILL.md` §7 的按需参考：先按现象定位，再按处理操作；`$zc` 命令约定见 `SKILL.md` §1。命令行选项与默认值以各子命令 `--help` 为准。

## 现象与处理

| 现象 | 处理 |
|---|---|
| Zotero 未运行 / 端口被占 | 报「无法连接本地 API」：启动 Zotero，确认 23119 端口未被占用；未开本地 API 时 export 报 HTTP 403，在 Zotero 设置 → 高级勾选「允许此计算机上的其他应用程序与 Zotero 通信」。端口非默认时可用环境变量 `ZOTERO_BASE_URL` / `BBT_RPC_URL` 覆盖 |
| 写回返回 401 | 授权 key 失效（Zotero 重启或授权过期）：脚本自动重新授权并重试一次；仍失败则按部分日志回滚。写授权通过 `POST http://127.0.0.1:23119/api/local/authorize` 完成；脚本不检查 Zotero 版本（本机为 10.0.10，2026-12-08 实测，本地 API 开关已开启） |
| 写回返回 412 | Zotero 重启导致 server-ID 过期：`write_items_chunked` 自动重新 ping + 重授权并重试一次；仍失败时按部分日志回滚 |
| 授权弹窗异常 | 返回 HTTP 429：等待约一分钟再试；报告「弹窗中被拒绝写入授权」：重试并在弹窗中选择允许（可勾选 Always Allow，以免后续重复弹窗） |
| 读取失败（文件不存在/JSON 损坏） | 检查 `--run`/`--log`/`--proposals` 路径与 JSON 语法；脚本以退出码 1 结束 |
| 预检报「K 条来源未取到数据」「预检异常」或「全部 N 条预检失败」 | 查看 `✗` 行的错误与下方「evidence.json 与预检失败」；这些条目**未进行比对**，不能视为已核对 |
| 提案被跳过 / 写回 0 条 | 按输出中的跳过原因逐条排查：`--only`/`--skip`/`--min-confidence`/`--fields` 过滤、`decision=keep`、citekey 不符、或提案没有实际变更；`version` 不符多因导出后条目被修改，应重新 `export` 后再校准。字段级规则见 `references/proposal-schema.md` |
| BBT 不可用 | 打开 Zotero 确认 BBT 插件已启用（JSON-RPC：`http://127.0.0.1:23119/better-bibtex/json-rpc`）。citekey 保护回退为条目自身的 `citationKey` 字段，输出中注明来源；BBT 渲染校验会被跳过，不能视为已校验。写回仍可能以退出码 0 结束，见「写回日志与退出码」 |
| pdftotext 缺失 | 安装 poppler/MiKTeX，或将环境变量 `PDFTOTEXT` 设置为指向可执行文件（脚本自动探测 PATH、MiKTeX 与 `PDFTOTEXT`）；仍不可用时，使用 Zotero 自带的 PDF 阅读器人工核对，并在提案 `notes` 或分析中注明「无 PDF 证据」；`pdf_text` 是脚本产物，不得手动修改 |
| BBT 渲染异常（family/given 切分不一致） | 先修正库内姓名切分（如 firstName 含多 token 被拆入 family），再重新导出 `.bib`；必要时 `revert --log` 回滚。若输出「BBT 渲染校验未完成」或日志出现 `render_skipped`，说明写回已成功但该条**未校验**（可能因 BBT CSL 导出失败或缺 citekey）；检查 BBT 后重新运行校验或回滚，不能视为通过。机理见「姓名与 BBT 渲染」 |

## evidence.json 与预检失败

- 来源请求会自动重试（`zc_sources.py`）：Crossref/OpenAlex 对 HTTP 429/500/502/503/504 与网络错误（`URLError`、超时、`OSError`）共尝试 3 次，间隔 1.5s、3s；404 视为无此 DOI，不重试；其他 HTTP 错误或响应不是 JSON 时不重试，直接记为来源错误。arXiv 请求失败时共尝试 2 次，间隔 2s，错误包括网络失败、HTTP 错误或 XML 解析失败。
- 有 DOI 却未从 Crossref/OpenAlex 取到数据（网络失败或两个来源均返回 404）的条目，会记录一条 `field=sources` 的告警级提示；摘要单列「K 条来源未取到数据」并逐条打印 `✗`，不计入「有告警级差异」条数，`meta.source_unavailable` 同步计数。
- `precheck_item` 抛出的顶层异常会逐条打印 `✗ … 预检异常`，计入 `meta.errors` 与 `meta.source_unavailable`，并与非 404 的取证失败合并为 `meta.failed`。404 按来源逐个判定：一个来源返回 404、另一个来源网络失败，仍计为取证失败；两个来源均返回 404 则不计。`meta.count` 为本批条目数，`meta.flagged` 为存在任意 `hints` 的条数，`meta.warn` 为存在告警级字段差异的条数（不含 info 与 `field=sources`）。
- 退出码：未命中任何条目（快照为空，或 `--only`/`--limit` 未命中）时为 1；`meta.failed` 覆盖全部条目时为 1，即每条要么预检异常，要么为非 404 的取证失败；两个来源均返回 404 不算失败，仅提示；部分条目失败或未取到数据时整批仍以 0 退出。因此**退出码 0 不代表每条都核对过**。
- `evidence.json` 中带 `error` 的条目、打印了 `✗` 的条目，以及 `meta.source_unavailable`/`meta.errors`/`meta.failed` 计数的条目都**未进行比对**，不能视为已核对；修复网络或脚本、核对 DOI 后重新运行 `precheck`，或人工取证后再写入提案。

## 写回日志与退出码

- 写入前先保存 `status: pending` 的 `applied-<时间戳>.json` 与 `apply-report.json`（用户已确认、尚未写入 Zotero）；写成功后覆盖为 `status: written`；任何中断（网络、Zotero 重启、401/412 重试失败）都会写入 `status: failed` 与 `error`，保留已记录的旧值与本次写回范围，仍可用 `revert --log` 回滚已写入的条目。
- 写回后进行三重校验：①重读条目并逐字段比对（`field_issues`）；②比对写回前后的 citekey（`citekey_changed`）；③进行 Better CSL JSON 渲染，按 author/editor 角色比对姓名切分（`render_issues`）。`von`/`van`/`de` 等前缀按 CSL `non-dropping-particle` 拼回 family 后比较，正常的粒子姓名不会产生误报。CSL 无法取得的条目按 key 与原因记入 `render_skipped` 并告警（可能因 BBT 不可用、写后重读未返回该条目、写后无可用 citekey、CSL 导出失败或漏掉 citekey）。
- 若 BBT 探活成功，但 CSL 导出失败或漏掉已修改 `creators` 的 citekey，日志仍为 `status: written`，但该条未校验且退出码为 1；无作者变更的未校验条目仅告警（`render_skipped` 不进 `bad`）。BBT 不可用或写后无可用 citekey 时同样仅告警，退出码可能为 0；脚本末尾会额外打印「退出码 0 … 不得视为已校验」。
- 退出码：有失败条目、`field_issues`、`citekey_changed`、`render_issues`，或 BBT 可用但已改 creators 的条目未校验（`render_blocking`）→ 1；正常 0；读取失败/Zotero 访问失败 → 1；参数错误 → 2；用户中断（Ctrl-C）→ 130。**`render_skipped` 本身不进 `bad`；退出 0 只表示未检出异常，不表示已校验。**
- 有失败条目时会提示「写回已部分完成」；重试时只需为失败条目重新生成提案。`--dry-run` 仅作只读预览，不写入，也不生成写回日志。
- 401/412 的自动重新授权或重新 ping 仅重试一次；仍失败则抛出异常，并按上文「中断」情形写入 `failed`，可依据 `applied-*.json` 使用 `revert --log` 部分回滚（见 `references/rollback.md`）。

## 姓名与 BBT 渲染

- OpenAlex 的 `display_name` 可能混入消歧别名（如 `Ning Kang` → `Ning bo Kang`），只能使用 `raw_author_name`；多一个 token 未必是「全名」。只要有一位作者缺 `raw`，该条目整个来源不做姓名比对，不回退到 `display`。`hints` 也不比较姓名内部顺序，姓 / 名颠倒需人工核对。
- `hints` 仅为差异线索，必须用 PDF 首页、出版社页面等来源复核，不是最终结论。
- 缩写扩写（如 `P. L.` → `Philip L.`）必须有可靠来源确认全名；无法确认时保留原缩写，不得猜测。姓名大小写（如 `Von Stechow` → `von Stechow`）是可写差异：`creators_equal` 默认区分大小写（仅 NFC + 空白折叠），提案须提供完整作者列表。不得修改 `title` 的大小写风格；句首大写或标题式大写由引用样式决定。
- BBT 姓/名切分：库内 `firstName` 多 token（如 `Ning bo`）时，BBT 可能将 family 切分为 `bo Kang`，导致 `.bib` 作者字段错误。`apply` 写后校验会报告 `render_issues`/`render_skipped`；先修正库内姓名切分，再重新导出 `.bib`；必要时 `revert --log` 回滚。写后未校验的条目不得视为通过。
