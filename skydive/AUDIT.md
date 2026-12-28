# 复用核查

本表记录版本 0.2.0 的接口依据。部署前先在目标机器核对实际安装包和授权。支持 stdio 的客户端可以选择[本地入口](LOCAL.md)。Skydive 原生注册与调用尚未验证。

## 按优先级核实

|来源及证据|已核实能力|复用决策和缺口|
|---|---|---|
|[社区 670d01f / MIT](https://github.com/gychen-NJU/bettergi-mcp/tree/670d01f198150c1e625f69aff88718b05fb05344)，package.json、bettergi-mcp.mjs|Node ≥18，1.0.0。实调 initialize 2024-11-05，tools/list 共 29 个。bgi_doctor 返回“找不到脚本”且外层无 isError。bgi_status、bgi_run_groups 等依赖外部 bettergi-control 下的 ps1，该目录不包含在本仓库中。|沿用 JSON-RPC 分发、stdio、tools/list、run-gate.mjs。新入口隔离高风险工具，避免用文字成功状态冒充执行证据。默认入口保持原样。|
|同一文件 1306、1370、1410、1614 行附近|bgi_list_pathing、bgi_list_js_scripts、bgi_run_js、bgi_watch。run_js 在 run=false 时仍可能下载、写组。CLI 闸门对已运行 BGI 拒绝发起，失焦只警告。未发现相对转向、逐帧流、人工接管或任务级取消。|保留原有功能，不执行安装、聚焦、改组、启动、强制放行和带 Bypass 的 PowerShell 引导。只读识别窗口，严格限制并发，分开处理抢占与观察。|
|[BGI tag 0.68.0 / be5eb20](https://github.com/babalae/better-genshin-impact/tree/be5eb202189d675de1788210ee805d2552f46275/BetterGenshinImpact)，Core/Script/EngineExtend.cs 127–138、273–296，Dependence/GlobalMethod.cs|moveMouseBy(x,y) 按实际 DPI/脚本 DPI 缩放并发给 InputHub.Foreground，middleButtonClick()、keyPress("VK_W")、captureGameRegion()、sleep()。返回 void 不能证明进游戏。|通过 BGI JS 适配，禁止左键拖动、后台注入、重复补发。移动按键可能经 BGI 重映射。复用脚本时要人工核对绑定。|
|同版 Dependence/Genshin.cs 291–334，GameTask/Common/Map/CameraOrientation.cs、CharacterOrientation.cs|genshin.getCameraOrientation() 是小地图水平角，内部可降级，JS 无置信度。genshin.getPositionFromMap("Teyvat",0) 显式传 0 避免默认 900 ms 缓存，并检查主界面。CharacterOrientation.Compute 是 C#，未核实等价 JS。|不拿水平角当角色朝向或俯仰角。竖向使用独立画面位移证据。怪异跳变、模式、地图、坐标、楼层不明则停。|
|GameTask/AutoPathing/{CameraRotateTask,PathExecutor}.cs、AutoSkip/AutoTrackTask.cs、Common/BgiVision/BvStatus.cs、Core/Script/Dependence/AutoPathingScript.cs|已有水平纠偏、TrapEscaper、飞行/攀爬、任务距离 OCR、pathingScript.runFile、genshin.tp。Bv.IsInMainUi 还排除死亡。|不重写 BGI 路径执行器。仅添加缺少的局部证据和有界决策。已有路线含冲刺、跳跃或技能，未获授权不调度。用已有本机模板只做候选，不能单靠派蒙判断安全。|
|同版 Dispatcher.cs、AutoSkipTrigger、AutoFight，官方脚本库 [AutoStoryLoader 1.6](https://github.com/babalae/bettergi-scripts-list/tree/main/repo/js/AutoStoryLoader) main.js blob 0a2e9f456b9401b24e8e604e599cf2ea849f6c4b|已有 dispatcher.runTask、AutoSkip、AutoFight、chooseTalkOption、pathingScript、moveMouseBy、传送。加载器需要具体任务脚本，存在 AutoEat、清触发器等分支。|不安装运行剧情脚本。补特殊状态、抢占、超时、证据分级和风险提示。未核实存在特定棋盘护送或炮台识别。|
|官方脚本库与本地脚本|JustTp 的 main.js 使用 genshin.tp。索引收录不等于本机已安装。|核对具体脚本、场景与目标层级后再评估复用，禁止凭距离自动传送。|

## 故障复现边界

视角未转、失焦、中键无响应、输入延迟、卡柱和错层可能有多种原因。分别保留窗口状态、触发器状态、回执和画面证据。单次成功节奏不能成为通用延迟参数。章节开启、战斗胜利或子任务结算不足以证明整幕结束。
