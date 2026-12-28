# 项目进展与下一步

**当前目标**　在不调用云端模型逐帧判断的条件下，先让 MCP 可靠地完成一次可撤销的动作请求，并从画面验证结果。实机稳定性是当前主要缺口。后续再考虑局部导航和任务调度。一次性玩法暂时交给人工，必要时再由操作者选择其他客户端。

## 已有证据

|层级|结果|限制|
|---|---|---|
|真实 Codex 客户端|App Server 临时线程能发现 8 项工具，执行预检、试算、回放与取消。运行中第二个任务得到 busy。|只证明协议与本地进程链路。没有验证 Skydive 原生接入。|
|本地 AI 与视觉|BGE 识别短指令，BGI 世界目标模型完成一次推理，PaddleOCR 读到合成图 123m。|没有真实路线数据集，没有战斗帧率保证。|
|离线回放|63 条时间线覆盖视角、卡墙、输入失败、人工接管、错层、对话、战斗、棋盘和结算。|几何图与场景注释配合。楼层、门、冷却和任务阶段等仍依赖标注。|
|模拟 JS 宿主|六种单次动作、失效授权和 F13 计数经过模拟。|没有收到实机 F13 回执。不能推断游戏按键延迟。|
|真实窗口|上次受控预检遇到非前台窗口、BGI 触发器冲突和低 HUD 得分，工具未发送输入。|具体原因未定位。没有真实角度标定、移动成功或人工抢占的验收记录。|

**切勿混淆**　试算可以传入正负角度。37.5 度的分段结果只依赖假设系数。真实 turn 每次最多 10 度及 16 个相对单位，且需要匹配方向的有效标定。任务偏好中的时间和重试预算不会启动剧情。

## 从哪里改

|职责|文件|对应测试|
|---|---|---|
|协议、工具白名单、任务号与超时|[profile.mjs](skydive/profile.mjs)、[worker.py](skydive/worker.py)|[test-discovery.mjs](skydive/test-discovery.mjs)、[test_guard.py](skydive/test_guard.py)|
|中文意图、客户端与面板|[ask.py](skydive/ask.py)、[client.py](skydive/client.py)、[panel.py](skydive/panel.py)|[test_local.py](skydive/test_local.py)|
|窗口、预检、单次授权|[desktop.py](skydive/desktop.py)、[local_tasks.py](skydive/local_tasks.py)、[smoke.py](skydive/smoke.py)|[test_local.py](skydive/test_local.py)、[mock-bgi.mjs](skydive/mock-bgi.mjs)|
|BGI 脚本与回执|[GuardedPulse/main.js](skydive/GuardedPulse/main.js)|[test-host.mjs](skydive/test-host.mjs)|
|HUD、光流、OCR 与目标检测|[vision.py](skydive/vision.py)、[distance_ocr.py](skydive/distance_ocr.py)、[world.py](skydive/world.py)|[frames](skydive/frames)、[test_local.py](skydive/test_local.py)|
|本地状态机与夹具|[policy.py](skydive/policy.py)、[cases.json](skydive/cases.json)|[build_cases.py](skydive/build_cases.py)、[test_guard.py](skydive/test_guard.py)|

## 可以立即开始的任务

### P0 · 将失焦和取消定位到握手阶段

1. 从 Python 的 `test_synthetic_js_exchange` 与 JS 的 `mock-bgi.mjs` 入手。扩展模拟宿主，分别在 ready、before、grant、returned、after 前后触发失焦、干预和取消。先记录目前缺失的用例。
2. 明确断言授权前中断时宿主调用次数为零。授权后最多一次，若缺少可验证的后续帧或释放证据，应标记不确定。停止后不能自行恢复。保留原有 65 ms 授权有效期和 500 ms 帧龄检查，任何阈值修改都需独立数据。
3. 增加脱敏阶段时间差，分别报告调度、宿主返回与后验观测耗时，验证不记录窗口句柄、按键内容或原图。现有客户端的取消耗时不能充当真实输入延迟。

### P0 · 现场校准，需另行安排

先读 [现场边界](skydive/SMOKE.md)，取得当前操作者的明确许可。核对实际安装包是否提供 JS 公开符号，不能只凭相同版本号推定新版原生宏可用。只在人工能接管的安全空地进行。逐次验证左右小脉冲、定角、上下、回正、W 短步、人工抢占与退出。任一步失败都不得循环重发。现场配置、回执和截图始终留在本机。

### P1 · 局部导航和任务证据

以地面/地下同坐标锚点、柱子遮挡、黄线中断作为反例。距离变化与背景位移需连续一致。层级、道路或高差未知就停。核对官方 AutoPathing、AutoSkip、AutoStoryLoader 的适用范围，再决定扩展。只把任务阶段标为已有证据支持的最高级别。

## 复现命令与基线

```powershell
npm.cmd run test:offline
py -3.12 -B -m unittest discover -s skydive -p 'test_*.py' -v
py -3.12 -B skydive/client.py run camera_right
py -3.12 -B skydive/client.py run pillar
```

从根目录执行，按 [README](README.md) 换成所用虚拟环境解释器。离线基线为 10 个社区检查与 23 个 Node 测试。Python 发现 102 项。没有 BGE 和 BGI 时 94 项通过、8 项跳过，包括中文模型相关 5 项、模板 1 项、OCR 1 项、世界检测 1 项。安装了匹配的可选依赖时应核对全部 102 项。最后一条命令预期以状态码 2 和 `stuck` 停止，三次模拟动作后未观察到进展。不要将这个预期拒绝当成需要绕过的障碍。

真实客户端验证脚本为 [check_codex.py](skydive/check_codex.py)。只在已获准添加配置且已注册服务的本机运行。公开报告只写脱敏结论，不提交原始返回。
