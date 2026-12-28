# AI 开发助手入口

本文件适用于整个仓库。任何接手者都应能在不接触真实游戏、不读取用户工作目录、不依赖原始聊天记录的情况下开展开发。

## 最短接手流程

1. 阅读 [HANDOFF.md](HANDOFF.md) 的进度与验收缺口。执行 `git status --short --branch` 和 `git log -3 --oneline`，保留已有改动。
2. 先跑 `npm run test:offline`。此任务只需 Node，无需安装 JS 包。Windows 再运行 README 中的 Python 测试。记录运行环境、通过数量、跳过原因和失败项。
3. 查 [接口复用表](skydive/AUDIT.md) 和 [本地配置](skydive/LOCAL.md)，优先使用现有 MCP 分发、BGI 公共接口和已有 JS。每次只选一个能验证的缺口，添加最小失败用例后改代码。
4. 变更协议时同步工具描述、参数校验、文档、正反例。提交前执行 `git diff --check`，复核暂存区，更新 HANDOFF 中的证据和下一项任务。

## 必须保留的约束

- 根入口保留 29 个社区工具。safe.mjs 只暴露 4 个检查与回放工具，local.mjs 只暴露 8 个工具。隔离入口不得因解析错误、缺少依赖或多余命令行参数退回社区执行入口。
- 调用链保持单任务、无等待队列、超时、取消及焦点检查。未知结果不补发。保持 issued、executed、observed 三项分离。宿主方法返回不代表游戏已经执行。
- 本地文本模型只能路由到预检、只读和回放操作。不要让用户文本直接变为脚本、路径或授权。无法确认的场景必须停下。不要自动切换到云端或 Skydive。
- 默认只做离线测试。授权必须来自当前操作者和本次场景。不要沿用历史授权。不要自动运行 `bridge`、`register`、`smoke`、`--live` 或上游全量测试。不要尝试抢焦点、绕过反作弊、读写游戏内存、改变安全设置或生成凭据。
- 未经现场协调不得测试真实输入。绝不借测试推进剧情、消耗资源、操作装备或改账号。实机限制和无法消除的竞态见 [SMOKE.md](skydive/SMOKE.md)。
- 不提交本地配置、标定、日志、截图、模型、UID、令牌或用户名路径。只提交可重建的合成画面。不得为通过测试关闭保护逻辑。不要自行向社区上游发布。

## 交接格式

保留可复制的命令、实际返回码、通过与跳过数量、失败原因、风险和下一步。注明证据来自真实客户端、模拟宿主、合成画面还是受控实机。报告终态和释放结果。用相对链接引用仓库内文件。

## English quick start

Check the current branch, read HANDOFF.md, run `npm run test:offline` and reproduce one issue using synthetic data. Preserve input guards, cancellation, profile isolation and privacy. Never infer permission to run a game, provision credentials, install a bridge or publish a change from a previous session. Leave reproducible test results and the next step in HANDOFF.md.
