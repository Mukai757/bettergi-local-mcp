# 真实场景的单次试验 · 未通过实机验收

默认 safe.mjs、面板和 demo 无法调用这里的游戏输入动作。下文为独立 CLI 方案，已经部署脚本时请跳过复制。新版 MCP 见 [LOCAL.md](LOCAL.md)。请勿把候选脚本加入日常或自动调度。

## 审核前提

1. 由用户明确同意单个方向、时间和地点，同意部署三份脚本文件、临时检测输入变化、在脚本目录保存两张底部裁切的 PNG 以及时间戳、局部坐标与动作回执。图片可能仍含昵称、聊天和任务内容，留在本地。文件协议不使用网络或凭据，时间戳只做关联，不提供认证。只适合可信的本机目录和单用户环境。
2. 先确认非剧情的提瓦特安全空地、无落差、远离交互点、无人战斗、普通步行状态、默认 W 与中键映射、前台输入后端。用户须手动核实没有冲突的 BGI 触发器、快速传送、自动对话、其他调度器和覆盖操作。无法确认就停止。脚本不会关掉现有触发器。
3. 本工具不能确认 BGI 是否在独占输入，不能可靠判定所有瞄准、炮台、飞行、死亡、误爬或秘密门场景。不能只凭主界面模板放行。对未经审核的游戏环境禁用试验。没有用于从模型直接运行连续操作的入口。
4. 仅在用户批准部署后，核对本机运行的 BGI 版本为 0.68.0，检查 User\JsScript 是否可由现有普通进程访问。不可写时停下，不改 ACL、不提权、不关闭安全功能。若目录已有同名内容，禁止覆盖。

## 将来获准后的受控步骤

在包含 bettergi-mcp.mjs 的目录使用以下 PowerShell。第一段仅供获准后首次部署。

```powershell
$env:BETTERGI_ROOT = 'C:\Program Files\BetterGI'
$dest = Join-Path $env:BETTERGI_ROOT 'User\JsScript\GuardedPulse'
if (Test-Path -LiteralPath $dest) { throw '已存在，停止' }
Copy-Item -LiteralPath .\skydive\GuardedPulse -Destination $dest -Recurse -ErrorAction Stop
```

由用户在 BGI 调度器中单独选新脚本，运行次数仅 1。在其设置里选择一次动作，默认 disabled。只使用不含其他脚本的临时组，不能复用日常组。若界面无法确认目标，停止。当前没有核实本机 GUI 的加载或刷新操作，不自动启动 BGI。

- 先在本地 CLI 执行一次 `py -3.12 -B skydive/client.py smoke right`，随后用户在 11 秒内手动启动已配置同一个方向的脚本并把焦点移回游戏，至少 800 ms 不再操作。迟到时不会补发。一个 CLI 进程只允许一次。可选方向为 left、right、up、down、center、step。step 为一次 keyPress("VK_W")，不能保证游戏能检测到如此短的按键。按键不可盲目延长。中键只能在用户核对绑定后使用。
- 若获准的 stdio 宿主要验收这一路，**独立**进程启动参数为 `node bettergi-mcp.mjs --skydive --reviewed-one=right`。此时多出 bgi_guard_smoke，参数为 {}，只有这一进程的首次请求可用。收到任务号后沿用 bgi_guard_status 和 bgi_guard_cancel。不要永久注册该启动参数，不允许换成完整原版工具表。无 Skydive 原生 MCP 接入时此步骤仍然没有通过。
- 方向与量在进程启动前通过环境变量 GUARD_X_SIGN 和 GUARD_Y_SIGN（±1）、GUARD_UNITS（1～16，默认 8）配置。水平校准先测小脉冲，读取 measurement.yawDelta 和 degreesPerUnit，左右双向分别验证，改变模式、DPI、鼠标灵敏度或分辨率后失效。水平角目标需同时给 GUARD_DEGREES（0.5～10）和实测绝对 GUARD_DEGREES_PER_UNIT（0.05～5）。超过单次上限直接拒绝，不拆分执行。竖向仅给出归一到宽 640 的画面像素位移与比例，不能当成真实俯仰角。默认参数没有经游戏标定。
- 退出用已连客户端的取消工具，或关闭本次 CLI。用户发现异常优先接管并用自己已核实的 BGI 停止方式终止脚本。禁止强行抢回前台。调用之前的输入变化按 user_or_bgi 或 input_interference 停止，不能可靠区分来源。已发出的单个原子按键或相对位移无法撤回。未验证退出或按键释放时停止进一步操作并请用户核对。

## 证据与局限

JS 设置与本地动作同名 → 新鲜 ready → Win32 窗口及空闲检查 → prepare → BGI 地图定位、朝向、截图 → 模板与方向检查 → 再核对前台、进程和最近输入 → 寿命 65 ms 的 grant → 一次宿主方法 → returned → 约 210 ms 后取 after → 校验。脚本端期限 15 秒，控制进程期限 18 秒。实际读取时点无法证明底层是新渲染的游戏帧。before 时间上限 500 ms，调用回执上限约 230 ms。标定和阈值均待实测。

横向需小地图角度和背景方向一致。回正需箭头角度接近镜头角度且发生画面位移。纵向只验证背景方向。step 需地图位移和背景变化，不能推断楼层。没有输入队列或自动重试。JS 方法没有游戏端执行 ACK，executed 保持 null。进行中的输入、焦点检查与实际宿主调用之间有竞态。BGI 的异步事件、硬退出、驱动延迟和系统调度不保证即时中止。若宿主卡住，控制侧停止不代表 BGI 已退出。

撤销部署时先确认本次任务结束，用户把脚本设回 disabled，在 BGI 移除本次临时组。审查并清理仅此次新增的 GuardedPulse 目录及其通信 JSON、PNG、临时文件和锁。若 pulse.lock 残留，确认没有活动进程后再人工清理。没有任何常驻服务或全局快捷键。
