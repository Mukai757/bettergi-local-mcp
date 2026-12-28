# BetterGI Local MCP

面向 Windows 的本地 MCP 工具集。用中文检查游戏窗口和输入冲突，试算镜头角度，从测试图读取任务距离，或离线复现卡墙、失焦与取消。社区版 MCP 负责协议分发，视觉分析优先复用本机 BetterGI 的模型。

**当前状态**　0.2.0 已验证 stdio 调用、取消和离线回放。真实游戏中的转镜、移动和人工接管仍需现场验收。没有开放无人值守剧情执行。

[AI 接手说明](AGENTS.md) · [进展与下一步](HANDOFF.md) · [安装与 8 个工具](skydive/LOCAL.md) · [BGI 接口依据](skydive/AUDIT.md) · [English overview](#english)

## 先跑离线测试

只需 Node.js 18+ 和 npm，建议 Node 24。无需 npm install、游戏、账号、模型或 API 密钥。

```sh
git clone https://github.com/Mukai757/bettergi-local-mcp.git
cd bettergi-local-mcp
npm run test:offline
```

预期看到 10 项社区条件检查通过，以及 23 项 Node 测试通过。测试通过真实 stdio 发现工具，使用模拟 BGI 宿主验证单次请求和中止逻辑。没有桌面输入。

## Windows 开发环境

使用带 Tk 的 Python 3.12。以下 PowerShell 命令建立隔离环境并运行本地测试。未提供 BGI 或中文模型时，依赖它们的测试会明确跳过。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -m unittest discover -s skydive -p 'test_*.py' -v
.\.venv\Scripts\python.exe -B skydive/client.py run camera_right
```

最后一条命令只回放合成图。右转成功应看到 `simulated=true`、`observed=1` 和 `outcome=effect_observed`。若要添加本地中文指令，可选下载固定版本的 BGE 编码器与词表。下载后可离线运行。

```powershell
.\.venv\Scripts\python.exe -B skydive/setup_local.py model
.\.venv\Scripts\python.exe -B skydive/ask.py "试算向左转37.5度" "测试取消离线回放"
.\.venv\Scripts\pythonw.exe -B skydive/GuardPanel.pyw --local
```

## 选对入口

|入口|工具数|用途|
|---|---:|---|
|`node skydive/safe.mjs`|4|窗口诊断、离线回放、自备图像、状态和取消。适合首次接入。|
|`node skydive/local.mjs`|8|增加观察、角度、任务预检和 F13 回执。实机试验另需 BGI 同方向单次授权。|
|`node bettergi-mcp.mjs`|29|保留社区入口，含实际执行与写配置操作。与上述入口分开，见[原版说明](UPSTREAM.md)。|

MCP 宿主使用绝对路径，按需设置 `GUARD_PYTHON` 指向虚拟环境解释器。不要将默认的 `npm start` 用作隔离入口。服务保持同一连接，先取任务号，再读取终态。运行时出现不明输入、失焦或冲突就停，取消后检查释放证据。配置和撤销命令见 [LOCAL.md](skydive/LOCAL.md)。

## 交给另一个 AI

将仓库链接和下面这段要求一起交给开发助手即可。

> 先读 AGENTS.md、HANDOFF.md 和 skydive/LOCAL.md，再运行 npm run test:offline。核对当前分支和实际测试结果，从 HANDOFF.md 中第一个未解决的 P0 项开始，先用失败用例复现。仅做本地离线工作，未经本次明确授权不启动游戏、不发送输入、不修改用户配置。交付时更新 HANDOFF.md，区分实测、模拟和未验证项。

## 来源与发布范围

基于 [gychen-NJU/bettergi-mcp](https://github.com/gychen-NJU/bettergi-mcp/tree/670d01f198150c1e625f69aff88718b05fb05344) 1.0.0，保留 [MIT 许可证](LICENSE) 和原作者声明。依赖的 [BetterGI](https://github.com/babalae/better-genshin-impact) 和 [BGE 模型](https://huggingface.co/Xenova/bge-small-zh-v1.5) 各自适用原项目许可。仓库不含游戏截图、模型权重、账号数据或本机连接配置。提交前请检查暂存区。

## English

Local MCP tools for BetterGI on Windows. Read [AGENTS.md](AGENTS.md) and [HANDOFF.md](HANDOFF.md) before making changes. Run `npm run test:offline` on Node 18+ without a game, Python or credentials. For a read-only client use `node skydive/safe.mjs`. The eight-tool local profile adds diagnostics and experimental single-action checks. Live camera control and movement have not been validated. Automated story execution is disabled.
