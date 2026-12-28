# Skydive 与 BGI 的本地验证工具

下文记录旧版四工具隔离入口。新版八工具入口、客户端注册、本地 AI 和操作边界见 [LOCAL.md](LOCAL.md)。

当前可在 Windows 启动桌面面板或用本地 MCP 客户端进行诊断、分析图片、模拟动作和取消。**未验证 Skydive 原生 MCP，也未验证真实游戏输入。** 没有自动安装、联网、提权、账号操作或持续游戏控制。请先看 [核查与复用清单](AUDIT.md)。

## 启动、发现和调用

在包含 bettergi-mcp.mjs 的目录内打开 PowerShell，使用已装 Node 和 Python。无需 npm install。社区原版支持 Node ≥18，本扩展只在 Node 24.15、Python 3.12.3、NumPy 2.5.4、OpenCV 5.0.0、Tk 8.6 上测试。图像分析用本机 BGI 0.68.0 的可选模板。用 py -3.12，避免命中 Windows 的 python 商店别名。以下命令分别独立运行。

```powershell
py -3.12 -B skydive/panel.py
py -3.12 -B skydive/client.py list
py -3.12 -B skydive/client.py probe
py -3.12 -B skydive/client.py run camera_right
py -3.12 -B skydive/client.py demo
```

- 也可双击 skydive/GuardPanel.pyw（需要本机 .pyw 文件关联），或用 `pyw -3.12 skydive/GuardPanel.pyw`。面板关闭即结束会话。这个窗口只连接本地 stdio。
- 桌面操作验收口令可用“只操作名为 Skydive · BGI 离线控制台 的窗口。点只读诊断，报告游戏前台状态。选 camera_right 并开始回放，看已发出、模拟执行、观察到效果。再点取消演练，运行中点取消任务，核对是否已取消。不要点击游戏或 BGI。”窗口不存在时停止。不能从该口令推定 Skydive 有 MCP 或命令行权限。
- 只接受预置场景名。选 inbox 可分析自己提供的 PNG。按顺序拷入 skydive/inbox/001.png、002.png 等，最多 16 张，每张最大 12 MiB，16:9，宽 320～3840，尺寸一致，遇缺号即结束。请先遮住个人信息。拒绝路径参数、目录链接、单文件软链接、多硬链接和其他文件格式。服务不向外上传图像。输出的窗口元数据、候选信号与错误会交给调用方。使用后自行移走放入的 PNG。
- `py -3.12 -B skydive/vision.py skydive/frames/idle.png skydive/frames/right.png` 可从本机 CLI 单独检查两张图。文件由调用者明确指定，远端 MCP 无此路径能力。没有读取实时游戏画面。
- demo 依次做握手、发现、只读窗口诊断、一次模拟右转、等待场景和真正的任务取消。CLI 的 run 在终态有 error 时返回退出码 2，包括预期的安全停止。demo 是交互示例，自动断言请用测试套件。

## 接入支持 stdio 的宿主

启动命令为 `node skydive/safe.mjs`。此进程等待读取标准输入，一行一个 JSON-RPC 消息。保持同一进程，不能在每次调用后断开再用旧 jobId。标准输出只写协议，诊断到标准错误。不裸启上游入口，它默认有全部 29 个工具。safe.mjs 固定隔离选项，丢弃额外命令行参数。

对于支持 mcpServers 的宿主，可在仓库根目录用以下 PowerShell 生成当前路径的配置对象并打印。它不修改配置。交付目录另附本机的配置示例。宿主需允许启动本机子进程和保持双向管道。若缺少此能力，需要客户端增加本地 stdio 工具注册与会话发现，或让桌面用户打开面板。找不到 Skydive 的已核实注册文件或热加载接口，禁止把此片段当作 Skydive 的专用设置。未修改 Codex 或 Skydive。

```powershell
$entry = (Resolve-Path .\skydive\safe.mjs).Path
$exe = (Get-Command node.exe).Source
$py = py -3.12 -c "import sys; print(sys.executable)"
@{mcpServers=@{bgi_guard=@{command=$exe; args=@($entry); env=@{GUARD_PYTHON=$py; BETTERGI_ROOT='C:\Program Files\BetterGI'}}}} | ConvertTo-Json -Depth 8
```

客户端先发 initialize（实测 2025-06-18），再发 notifications/initialized 和 tools/list。必须只见下面四个工具。若发现 29 个原版工具，关闭该连接。以下消息每行一条。收到第 4 条请求的返回后，把后两条里的 JOB 替换为本次 jobId，无需猜测 ID。

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"review","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"bgi_guard_probe","arguments":{}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"bgi_guard_start","arguments":{"scenario":"watch","paceMs":850,"timeoutMs":15000}}}
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"bgi_guard_status","arguments":{"jobId":"JOB"}}}
{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"bgi_guard_cancel","arguments":{"jobId":"JOB"}}}
```

|工具|语义|
|---|---|
|bgi_guard_probe|读取进程名、窗口句柄、响应状态、前台、客户区、DPI、虚拟桌面、最近输入的时间差，复用社区闸门。canRun 仅指原版 CLI 前置条件。无截图、聚焦或按键。找不到脚本不会伪装成功。|
|bgi_guard_start|立即返回任务号。scenario 在 tools/list 枚举。paceMs 为 5～1000，timeoutMs 为 100～15000，maxActions 为 0～8，retries 为 0～1。回放默认分别为 60、8000、6、1。时间预算包含进程启动。|
|bgi_guard_status|不带 ID 时给当前或最近一次任务。只保留本会话一个任务及最近 28 条证据。其他 ID 返回 unknown_job。|
|bgi_guard_cancel|只接受匹配 ID。已结束的任务不会被改写成成功取消。先停止工作，再等退出，1200 ms 宽限后若不得不终止，报告未确认。只有 cancellation.confirmed 为真且 running 为假才算通过。|

按 [MCP 工具规范](https://modelcontextprotocol.io/specification/2025-06-18/server/tools) 同时返回 structuredContent 与文本 JSON。notifications/cancelled 只适用[尚未返回的请求](https://modelcontextprotocol.io/specification/2025-06-18/basic/utilities/cancellation)。异步启动请求返回后必须按 jobId 调取消工具。关闭 stdin 也触发停止，不能把断开当作收到释放回执。

## 证据和保守决策

- 原社区 JSON-RPC 分发 → profile.mjs 的工具白名单、预算、单工作进程 → worker.py 的父管道检测 → policy.py 或 inbox_reader.py。只有人工协调的独立试验入口可能调用 smoke.py 与 BGI。面板不提供试验入口。
- status、error、timestamp、running、source、jobId、interruptedBy、evidence、cancellation 分别表示阶段、错误、UTC、运行状态、来源、任务、停止原因、证据和取消确认。issued 只表示发出，executed 是模拟执行数，真实 BGI 无可靠回执时为 null，hostReturned 只表示 JS 调用返回。observed 是通过具体后验校验的次数。held、releaseVerified 表示己方持有键和清理证据。不可验证的释放不得推定成功。
- confidence 表示证据质量。诊断成功的 1 只说明采样成功，图像位移采用四块背景相位相关的一致性评分，0 表示无有效评分。它不是游戏操作成功概率。没有确认游戏帧产生时间的 API，图像写入时间只能估算处理延迟。
- 输入队列长度为 0，忙时拒绝。模拟每次持键最多 180 ms，包围在 finally 内。失焦、人工或 BGI 介入、异常、迟到回执、取消后不自行恢复。模拟回执超过 220 ms、帧龄超过 300 ms 时停止，均为测试策略阈值。真实延迟、捕获和独占权须实测。
- 回放先验证校准标记、角色方向、道路、标记、黄线覆盖和层级。单帧断线等待，连续断线停。移动后须同时有画面位移和目标距离进展，三次双无进展停。只有标注安全、同层、路径明确且还有预算时，最多模拟一次侧移。爬墙、掉落、飞行、隐门、错层和地图不确定一律交人。不会根据直线距离自动传送。
- 对话只等待，特殊对话标注时间达到 5 秒、过场达到 30 秒升级。选项、QTE、交互、菜单、瞄准和隐藏 HUD 不点。战斗仅模拟基本动作，需已知目标、血量高于 35%、冷却完成、延迟可接受，间隔至少 300 ms。棋盘只评估候选血条、临近威胁和进度，不直接指挥。炮台只报告风险。以上数值不用于推断真实战斗节奏。
- 食物、复活、技能、飞行、跳跃、物品、抽卡、充值、原石、树脂、分解、改动账号、推进剧情均无执行入口。没有授权模型，不能通过参数开启。未做真实战斗、资源消耗或长时自动运行。

## 验证与回滚

```powershell
node --check bettergi-mcp.mjs
node --check skydive/profile.mjs
node --check skydive/GuardedPulse/main.js
node test-gate.mjs
node --test skydive/test-host.mjs
py -3.12 -B skydive/test_guard.py
```

可选 `py -3.12 -B skydive/build_cases.py` 会重建本工具的合成 PNG 和 cases.json。没有游戏素材。自动测试不需要启动 BGI。模板测试只在内存中使用本机 BGI 的参考图，缺失时跳过。请勿运行原版带 --live 的客户端或全量 gate-check。

退出面板或停止自己的 stdio 会话即可停止本工具。若将来人工添加了客户端条目，只移除自己新添的 bgi_guard，再重启该宿主。没有系统服务、注册表、开机任务或凭据需要回滚。本地 Git 改动可在干净副本上使用补丁的反向检查。另见 [单次试验边界](SMOKE.md)。
