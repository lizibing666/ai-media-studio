# P-01 真实云端生成验收准备

日期：2026-12-22。本轮只做配置核查和文档。未调用真实模型，未改 `.env`，未改业务代码，未做数据库迁移，未提交，未推送。

密钥原文未写入本文。本机配置只记录是否齐全。

## 1. 支持的 provider

当前适配层没有内置供应商名单，也没有 DeepSeek、DashScope 或 OpenAI 的专用 SDK。

`AI_PROVIDER` 只是状态标签。真正决定能否调用的是：基址、密钥、模型名，以及对方是否接受 OpenAI 兼容的 Chat Completions。

因此：

- 任何提供 `POST {基址}/chat/completions`、使用 `Authorization: Bearer <key>`、并在 `choices[0].message.content` 返回文本的国内云端服务，都可以接到现有适配层。
- DeepSeek 官方 OpenAI 兼容接口符合这一协议，所以现有代码可以接 DeepSeek。适配层不会读取 `DEEPSEEK_API_KEY`，也不会自动把供应商名映射成 DeepSeek 基址。
- 阿里云百炼 / DashScope 的 OpenAI 兼容模式同样可以接，前提是把兼容模式基址写入 `AI_API_BASE_URL`。
- `AI_PROVIDER=deepseek` 本身不会启用 DeepSeek。填错基址或模型名时，状态仍可能显示已配置，真正调用才会失败。

适配层不使用 OpenAI、DeepSeek 或 DashScope SDK。它用 Python 标准库 `urllib.request` 发送 `POST {AI_API_BASE_URL}/chat/completions`，请求头是 `Authorization: Bearer <key>`、`Content-Type: application/json`。公共请求体是 `model`、`temperature=0.4` 和 system/user 两条 messages。超时 60 秒，失败不自动重试。

当且仅当 `AI_PROVIDER=deepseek`（大小写不敏感）时，请求体额外包含官方参数 `thinking: {"type": "disabled"}` 或 `{"type": "enabled"}`。取值来自 `AI_DEEPSEEK_THINKING`，默认 `disabled`。其他 provider 不会收到 `thinking` 或 `reasoning_effort`。最终文本仍只读取 `choices[0].message.content`。

基址规则：

- HTTPS 可用。
- HTTP 只允许 `127.0.0.1` 或 `localhost`，供隔离测试桩使用。
- 基址不得带用户名、密码、query 或 fragment。
- 实际请求 URL 是基址去掉末尾 `/` 后再拼接 `/chat/completions`。

DeepSeek 官方 OpenAI 基址是 `https://api.deepseek.com`，完整路径是 `https://api.deepseek.com/chat/completions`。因此项目里应填写 `https://api.deepseek.com`，不要再追加 `/chat/completions`。是否接受带 `/v1` 的基址，官方首页未把它列为推荐值，标为未验证。

## 2. 每个 provider 的配置变量名称

所有可接入的 OpenAI 兼容供应商都读同一组项目变量。变量由 `apps/api/app/core/config.py` 从仓库根目录 `.env` 加载：

| 变量 | 作用 |
| --- | --- |
| `AI_PROVIDER` | 状态标签，例如 `deepseek`。不参与 URL 拼接。 |
| `AI_API_BASE_URL` | OpenAI 兼容基址。适配层在其后追加 `/chat/completions`。 |
| `AI_API_KEY` | Bearer 密钥。只留在本机 `.env`。 |
| `AI_MODEL` | 发给供应商的模型名。 |
| `AI_DEEPSEEK_THINKING` | 仅 DeepSeek 使用。默认 `disabled`。允许 `disabled`、`enabled`。其他值视为未配置。 |

代码不读取这些名字：`DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`DASHSCOPE_API_KEY`、Codex 或其他工具自己的配置文件。不能把那些文件直接复制成项目 `.env`。

`.env.example` 已包含上述四个变量，占位值分别是 `placeholder`、`https://example.invalid/v1`、`replace-with-local-secret`、`replace-with-model-name`。这与适配层把这些值判为未配置的逻辑一致。示例文件没有写出推荐的真实基址和低成本模型名。`.env` 已被 Git 忽略。

`GET /api/v1/ai/status` 的 `configured` 在以下任一条件成立时为 `false`：

- provider、key 或 model 为空，或属于占位集合：`placeholder`、`replace-with-local-secret`、`replace-with-model-name`、`change-me`
- 基址为空，或包含 `example.invalid`
- 基址不是 HTTPS，且不是本机 HTTP
- 基址带用户信息、query 或 fragment

该接口不探测供应商是否可达，也不验证密钥是否有效。响应只有 `configured`、`provider`、`model`，不含密钥和基址。未配置时 `provider` 和 `model` 返回空字符串。

## 3. 当前本机配置完整性

本节记录准备轮次当时的状态。2026-12-22 真实生成验收时的配置结果见第 8 节和 `docs/architecture/P-01_REAL_GENERATION_ACCEPTANCE.md`。

检查对象是项目根目录 `.env`，以及当前已启动的 API。进程环境中没有覆盖这四个变量。

| 项 | 结果 |
| --- | --- |
| provider 是否配置 | 否。当前值是占位符。 |
| API key 是否存在 | `false`。字段非空，但仍是占位符，不能当作可用密钥。 |
| model 是否配置 | 否。当前值是占位符。 |
| endpoint 是否配置 | 否。当前基址是示例占位主机。 |
| 当前状态是否可调用 | 否。`GET /api/v1/ai/status` 返回 `configured: false`。 |

四个变量的当前值都与 `.env.example` 占位值相同。本机尚不具备真实生成条件。

另外，当前工作室库项目数为 0。即使稍后配好模型，也还需要一条真实项目和选题，才能走页面验收。本轮没有写入这些数据。

## 4. 推荐的低成本验证配置

优先使用现有适配层已经能发出的协议，不新增付费服务。单次验证建议 DeepSeek 官方接口和当前文档中的低成本模型 `deepseek-flash`。`deepseek-chat` 已在 2026-07-24 停用，不要再填这个旧名字。

产品负责人确认后，只在本机 `.env` 填写，不要提交：

```text
AI_PROVIDER=deepseek
AI_API_BASE_URL=https://api.deepseek.com
AI_API_KEY=仅保存在本机，不要写入文档或 Git
AI_MODEL=deepseek-flash
AI_DEEPSEEK_THINKING=disabled
```

备选是阿里云百炼北京区 OpenAI 兼容模式，基址填 `https://dashscope.aliyuncs.com/compatible-mode/v1`，模型名以产品负责人账号控制台当前可用的低成本文本模型为准。`qwen-turbo` 已有公开记录称在 2026-10 下线，不作为推荐默认值。DashScope 请求不会带 `thinking`。

不要从 Codex 配置复制变量名或密钥文件。Codex 若使用 `DEEPSEEK_API_KEY`，项目适配层读不到。

`.env.example` 继续保留占位的 provider、基址、密钥和模型名，并增加 `AI_DEEPSEEK_THINKING=disabled`。真实密钥只由产品负责人写入本机 `.env`。

## 5. 单次生成费用估算方法

本轮没有调用模型，因此没有实测 token 数，也没有账单。

估算公式：

```text
单次费用 = 输入 token × 输入单价 + 输出 token × 输出单价
```

DeepSeek 官方价格页在 2026-12-22 列出的 `deepseek-flash` 单价如下，单位为美元 / 百万 token。价格以供应商当时页面为准。

| 计费项 | 空闲时段 | 高峰时段 |
| --- | --- | --- |
| 输入，缓存未命中 | 0.15 | 0.30 |
| 输入，缓存命中 | 0.003 | 0.006 |
| 输出 | 0.60 | 1.20 |

高峰时段是周一至周五 UTC 01:00–04:00 和 06:00–10:00，即北京时间 09:00–12:00 和 14:00–18:00。其他时间、周末和中国法定节假日按空闲价。

会计入费用的因素：

- 系统提示词 `prompts/writer/script.md`
- 选题标题、简介和可选补充说明
- 模型输出的脚本正文
- 若把 `AI_DEEPSEEK_THINKING` 设为 `enabled`，思考过程 token 按输出计费。默认 `disabled` 时不应产生思考 token
- 调用发生的时段
- 是否命中供应商缓存。本系统每次生成都是新请求，首次验收应按缓存未命中估算
- 失败重试会再次计费
- 若正文超过 20000 字，接口返回失败且不落库，但供应商侧调用可能已经发生

无法在调用前确定的项：实际输入/输出 token、思考 token 长度、是否触发内容过滤、人民币结算汇率。这些标为未确定。验收后应以供应商控制台用量为准，不以估算代替账单。

## 6. 真实生成验收步骤

以下步骤要等产品负责人提供或确认本机配置后才能执行。本轮不执行第 4 步之后的真实调用。

1. 产品负责人确认使用 DeepSeek 官方接口，或书面指定另一家 OpenAI 兼容国内云端。
2. 产品负责人只在本机 `.env` 填写第 4 节的变量，并保持 `AI_PROVIDER=deepseek`、`AI_DEEPSEEK_THINKING=disabled`。执行人复查时只报告 true/false，不回显密钥。
3. 确认 API 已重新读到配置：`GET /api/v1/ai/status` 的 `configured` 为 `true`，且 `provider`、`model` 与 `.env` 中的非密钥字段一致。`Settings` 每次请求重新读取 `.env`，通常不必为改 `.env` 而改代码。
4. 在工作台创建一条真实项目，在选题中心创建一条真实选题。不要用脚本伪造模型返回。
5. 先看费用时段。能避开北京时间工作日 09:00–12:00、14:00–18:00 更好。
6. 只发起一次生成：页面点击「生成脚本草稿」，或 `POST /api/v1/content-ideas/{idea_id}/scripts/generate`，请求体可为 `{}` 或 `{"instruction":"..."}`。客户端不能传 provider、基址、密钥或模型。
7. 成功标准：HTTP 201；成果 `artifact_type=script`、`artifact_key=generated-script`、`status=draft`；正文来自本次模型返回；内容成果页能打开该草稿。
8. 再走既有提交和人工审核。生成接口不得自动把成果标成已通过。
9. 记录供应商控制台中的本次 token 与费用。日志和报告中不得出现密钥。
10. 若失败：未配置应是 503 `ai_not_configured`；供应商或空正文应是 502；选题或项目归档应是 422。失败时该选题不应新增成果。超时上限是适配层 60 秒。

生成接口错误处理：适配层不把供应商响应正文回传给客户端。供应商 HTTP 错误只保留状态码类别。适配层源码没有日志语句。Uvicorn 默认访问日志记录方法和路径。本轮未做一次真实失败调用的日志抽检。

## 7. 当前阻塞项

准备阶段结束时的阻塞项如下，已被后续验收轮次覆盖：

- 本机四个 `AI_*` 变量仍是占位值，API key 判定为不存在，当前不可调用。
- 产品负责人尚未提供或确认可用的国内云端密钥和最终模型名。
- 工作室库还没有项目和选题，页面验收缺少真实输入。
- 真实云端调用会产生费用，必须等产品负责人明确同意后再做。
- DeepSeek 思考模式默认已关闭，但本机 `.env` 尚未改成真实配置，因此还没有发出过真实 DeepSeek 请求。

## 8. 真实生成验收结果

2026-12-22 产品负责人授权后，已完成本节第 6 步所述验收。密钥未写入本文。完整记录见 `docs/architecture/P-01_REAL_GENERATION_ACCEPTANCE.md`。

- `.env` 五个 AI 变量齐全，API key 存在，文件被 Git 忽略。
- 后端重启后 `GET /api/v1/ai/status` 为 `configured: true`，`provider=deepseek`，`model=deepseek-flash`。
- 只发起一次真实生成，HTTP 201，耗时 2.183 秒。
- 成果正文落库，生成时状态 `draft`。随后提交为 `submitted`。
- 人工通过或退回未自动执行。
- 系统响应未提供供应商用量。实际费用以 DeepSeek 控制台为准。
- 仍待产品负责人决定：审核结论、临时数据去留。
