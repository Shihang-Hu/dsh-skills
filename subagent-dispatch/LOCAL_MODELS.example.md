# 本机子智能体模型清单

模板：复制为 `LOCAL_MODELS.md`（不入库，`.gitignore` 已忽略）后按实测填写；实测日期：YYYY-MM-DD。effort / 上下文 / 输出上限以 `list_subagent_models` 与 profile 为准，本表不记；输入模态不设独立列，只按 profile 声明写进「派遣约定」并在备注记实测表现（`list_subagent_models` 不返回模态）。

## 派遣约定

- 默认 `<默认路由>`：`<计费方式>`、`<网络限制>`、`<速率或配额>`，`<实测表现>`；同类操作合并、减少试探性小请求；同一时刻 ≤ `<并行上限>` 个并行（经验判断）。
- 重试仍失败 → `<常规回退路由>`（常规任务）或 `<复杂回退路由>`（复杂任务，经验判断）；`<订阅与限额>`，避免长时间大扇出。
- 付费 `<付费 provider>` 先征得同意：选 `<付费路由>`（`<模型说明>`），不用 `<不推荐路由>`。
- effort：默认取最高档 `<最高档>`（带 `(default)` 标记时可省略）；仅当用户明确说任务无质量要求或要省配额时才降档——简单 → `<低档>`，常规 → `<中间档>`，难 → `<高档>`（经验判断）；默认档只认 `list_subagent_models` 输出里的 `(default)` 标记，档位描述文字（即使写着 default / 默认）不是默认值。
- 看图：`<支持 image 的路由>` 均支持 image 输入，`<模态未声明的 provider>` 模态未在 profile 声明、不默认假设；总并发 ≤ `list_agents` 的 limit（默认 8）。

| 路由 | 计费·配额·网络 | 适用 / 不适用 | 备注（实测日期） |
|---|---|---|---|
| `provider/model` | 免费 / 订阅（限额）/ 按量付费；配额；校园网 / 公网 | 适用：…；不适用：… | 默认路由；实测记录（YYYY-MM-DD） |

## 白名单

profile `subagent-model-selection-settings` 的 `allowedModels`（profile 的 `cordis.patch.yml`）当前 `<N>` 条：`<允许的路由>`；改 profile 需重启，以 `list_subagent_models` 为准。

## 维护

- 格式同本模板，一行一路由，顺序即优先级；改完跑 `python scripts/models.py check`。
- 不写 API key / 账号 / 内网地址。
