# 本地 AI 与 MCP · 0.2.0

本入口面向 Windows。先看[社区服务与 BGI 源码核查](AUDIT.md)。本地中文检索模型将短句映射到只读工具或合成回放，适合低成本诊断。Codex 等支持 stdio 的客户端可直接调用工具。Skydive 仅供另行协调的人工接管。没有启动游戏、继续剧情、使用资源或全自动战斗的入口。

## 安装与启动

在含 bettergi-mcp.mjs 的目录中使用 PowerShell。需要 Node 18 以上、Python 3.12。测试使用 Node 24.15.0、Python 3.12.3、numpy 2.5.4、OpenCV 5.0.0、onnxruntime 1.31.0 CPU、Pillow 13、PyYAML 6.0.3。Tk 来自 Windows Python。使用当前解释器中现有的包，缺失时先确认安装位置。默认 BGI 路径为 C:\Program Files\BetterGI，其他位置先设置 BETTERGI_ROOT。路径均应位于受信任的单用户目录。

```powershell
py -3.12 -B -c "import numpy,cv2,onnxruntime,PIL,yaml,tkinter"
py -3.12 -B skydive/setup_local.py model
py -3.12 -B skydive/ask.py "检查原神窗口和焦点" "试算向左转37.5度" "测试任务距离识别"
.\skydive\LocalAI.cmd
```

model 仅在文件缺失时联网下载 [BGE 中文模型的量化 ONNX 和词表](https://huggingface.co/Xenova/bge-small-zh-v1.5/tree/75c43b069aac4d136ba6bc1122f995fedcfd2781)，固定版本和 SHA-256，不下载可执行代码。离线时可先把 model_quantized.onnx 和 vocab.txt 放进 skydive/models 再核验。权重未打入源代码包。工具服务本身无需 BGE。推理不联网。检索模型只处理短句和意图，分数是余弦相似度。单次意图分数低于 .60 或前两项差距小于 .025 时拒绝。严格数值解析和工具白名单在模型之后独立执行。示例指令还包括「检查按键宏接收结果」「实机转镜前检查」「识别示例图」「离线模拟卡墙」「测试取消离线回放」「准备世界任务」。明确要求「查看当前游戏画面」才尝试抓取指定游戏窗口的图像。面板的 Esc 取消自己会话中的任务。

### Codex 注册与验证

在稳定路径选择执行以下命令。已注册的机器只需 get 和 check。register 通过 codex.exe mcp add 写入用户级 bgi_local，检查已有配置语义未改变，拒绝覆盖同名项。不会编辑客户端其他条目。MCP 管理参考 [Codex MCP](https://developers.openai.com/codex/mcp/) 与 [App Server](https://developers.openai.com/codex/app-server/)。

```powershell
py -3.12 -B skydive/setup_local.py register
codex.exe mcp get bgi_local
py -3.12 -B skydive/check_codex.py
```

check_codex.py 使用 codex.exe app-server --listen stdio://，初始化临时线程，通过 mcpServerStatus/list 检索 bgi_local，再通过 mcpServer/tool/call 执行检查和离线回放。没有 turn/start。需要客户端支持对应 API。此脚本只输出该服务证据。若现有模型会话看不到工具，先新开会话并核对发现结果。示例口令为「请用 bgi_local 做实机转镜前检查，轮询至 running=false，只报告阻断原因」。Codex/Skydive 的模型对话可能消耗额度。

其他 stdio 宿主启动 node.exe，唯一参数为 skydive/local.mjs 的绝对路径，环境 GUARD_PYTHON 为 python.exe 绝对路径，BETTERGI_ROOT 为 BGI 安装目录。使用同一进程逐行交互。先 initialize，再通知 notifications/initialized，再 tools/list，最后 tools/call。不要注册裸的 bettergi-mcp.mjs。后者保留社区原有 29 项工具，部分会安装、写配置或运行任务。

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"local-check","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized","params":{}}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"bgi_guard_camera","arguments":{"mode":"preview","degrees":-37.5,"previewScale":0.25}}}
```

## 工具表

|工具|参数和用途|
|---|---|
|bgi_guard_probe|空对象。同步采样进程、客户区、焦点、监视器、DPI、输入空闲时长。没有激活窗口。|
|bgi_guard_observe|source 可为 fixture、distance、inbox 或 game。依次为合成场景、123 米测试图、自备 inbox/001.png、单次游戏窗口。回传局部数值，无原始图片或任意 OCR 文本。|
|bgi_guard_camera|mode 为 preflight 时只读核对脚本、触发器和焦点。preview 带 degrees 正右负左，非零且绝对值不超过 180。previewScale 可填假设的度/相对单位，默认 1。只供试算。其他模式见下。|
|bgi_guard_mission|kind 为 archon、story 或 world，可选 minutes 1 至 180。读取 preferences.json 与安装信息，返回 story_execution_disabled，不分派任务。|
|bgi_guard_keycheck|空对象。检查安装包的公开功能名、配置和 F13 计数。查不到符号不能证明功能绝对不存在。|
|bgi_guard_start|scenario 取自 tools/list。watch 用于取消演练，camera_right、pillar 为带注释的离线场景。默认最多 6 次模拟动作，配置上限 8，最多 1 次模拟恢复，timeoutMs 上限 15000。|
|bgi_guard_status|传 jobId 取本进程最近任务，省略时返回当前状态。旧 ID 拒绝。|
|bgi_guard_cancel|必传 jobId。需回读 running、cancellation.confirmed、forced、held 与 releaseVerified。任务已结束或强杀不能当作确认取消。|

异步工具先返回 jobId。必须查终态。每次最多一个任务，无等待队列，忙时 busy，不自动重试。控制进程退出即通知停止。每个 stdio 进程独立，实机脉冲还共用文件锁。执行情况看 issued、executed、observed 和 evidence。实机 JS 的 void 返回只能证明宿主方法返回，executed 保持 null。没有可靠证据时禁止补发。模拟持键、视角、导航限制和低置信度停机规则见[回放说明](README.md)。

```python
# 在 skydive 目录中运行
from client import Client
import time
with Client(local=True) as c:
    print(sorted(c.tools))
    print(c.wait(c.call("camera", mode="preflight")))
    j=c.call("start", scenario="watch", paceMs=850, timeoutMs=15000)
    time.sleep(1)
    print(c.call("status", jobId=j["jobId"]))
    print(c.call("cancel", jobId=j["jobId"]))
```

### 视觉与导航能力

复用本机 BGI 的 6 张界面模板和 Assets/Model 下 World、PaddleOCR v4 的检测与识别权重，按 SHA-256 校验模型，不搬运 BGI 文件。左上区域参考 [AutoTrackTask](https://github.com/babalae/better-genshin-impact/blob/be5eb202189d675de1788210ee805d2552f46275/BetterGenshinImpact/GameTask/AutoSkip/AutoTrackTask.cs#L315)，1080p 归一化后加边距，非精确复现。只取唯一的完整米数字符串且最弱字符分数至少 .90，不返回其他识别文本。世界模型候选包括血条、敌标、掉落、矿物和宝箱。适用于单张诊断，未按战斗帧率优化。实际画面可能遮挡、缓存、缺 HUD 或处于特殊状态，不据此断言可控。

黄色路径、箭头、场景位移、血条等几何候选需真实录像校验。回放里的楼层、门、战斗、冷却和结算等依赖夹具注释。工具不会据此开门、爬墙、飞行、吃药、选对话或传送，也不把任务距离当可走路线。没有经实机验证的离线任务执行器。

## BGI 单次校验

本地 BGI 已有同名目录时跳过部署。仅获准在对应版本首次部署时运行 `py -3.12 -B skydive/setup_local.py bridge`，只新建 User/JsScript/GuardedPulse 内三份文件，默认 disabled，不加入组或开机启动。人工核对 [现场条件、竞态和善后](SMOKE.md)。文件握手依赖本机目录可信，时间戳不能认证身份。BGI 二进制或界面未验证兼容时不得据此开放无人值守。

- key_test 由 BGI 手动单次启动，15 秒内只统计 F13。外部设备需已确认 F13 未绑定其他操作，另行提供十对按下与释放。其他键中断，未记录键名。用 keycheck 读回，超过 10 分钟无效。只证明 JS 监听器报出的计数，不能推断游戏收键或延迟。没有自动向系统发送快捷键。
- 先做 preflight。即使返回 manual_checks_still_required，仍需人工核实安全空地、普通模式、无其他调度器和触发器。BGI 自动跳过、快速传送、自动吃药、自动拾取任一开启或未知均拒绝。测试须分次，禁止加入日常调度。
- 单次 MCP 实验按顺序进行。先调用 camera，再在 11 秒内手动在 BGI 执行同方向单次脚本、切回游戏并保持至少 800 ms 无输入。未匹配就超时。mode=calibrate 搭配 direction=left 或 right，各方向先测 8 个相对单位。仅双端证据通过后保存 PID、窗口、尺寸、DPI 及方向绑定的标定，600 秒失效。改灵敏度或模式后删除 state 中的标定重新测。mode=turn 搭配带符号 degrees，单次 1 至 10 度且最多 16 单位，不自动分段。mode=pulse 搭配 direction=up、down、center 或 step，分别只看俯仰相对位移、回正效果或一次 W 键位移。无法按角度指定俯仰。不以按住左键替代转镜。
- 取消时立即让出操作，最新一次已授予的动作存在竞态。没有保证驱动层中止或强制释放人工持键的手段。确认 BGI 已停止后再触碰锁文件。现场动作会在脚本目录生成前后两张底边裁切的图片和 JSON。其他信息仍可能可见，限本机保管。

## 测试和回滚

```powershell
node test-gate.mjs
node --test skydive/test-host.mjs
py -3.12 -B -m unittest discover -s skydive -p 'test_*.py' -v
```

关闭本工具进程后，用 `codex.exe mcp remove bgi_local` 移除注册。重启相应客户端。确认 BGI 无活动任务，撤销为测试新建的临时组，如有需要先保留回执，只移除本次新增的 GuardedPulse 目录。移除本包前检查 inbox、state 与 models 是否需要保留。不修改既有 BGI 配置、系统策略或其他 MCP 项。
