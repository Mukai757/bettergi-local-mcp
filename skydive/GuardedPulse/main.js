// 只在 BGI 内由审核者手动运行一次。通信仅限该脚本目录，时间戳是相关 ID，不是鉴权。
(async function () {
    const action = settings.pulse;
    const version = String(getVersion());
    if (!/^0\.68\.0(?:[.+-]|$)/.test(version)) throw Error("version_mismatch");
    if (!["left","right","up","down","center","step","key_test"].includes(action)) return;
    const id = Date.now();
    const put = (name, data) => {
        if (!file.writeTextSync(name+".json", JSON.stringify({id, action, at:Date.now(), ...data})))
            throw Error("write_failed");
    };
    const get = name => {
        if (!file.isFile(name+".json")) return null;
        try {
            const m = JSON.parse(file.readTextSync(name+".json"));
            return m && m.id===id && m.action===action ? m : null;
        } catch { return null; }
    };
    if (action==="key_test") {
        // 只统计 F13 成对事件。没有按键注入，不保存其他按键。
        let downs=0, ups=0, duplicates=0, held=false, interrupted=false;
        put("key-test",{downs,ups,duplicates,complete:false});
        const passive=new KeyMouseHook();
        try {
            passive.onKeyDown(key=>{
                if (String(key)!=="F13") { interrupted=true; return; }
                if (held) duplicates++;
                held=true;
                downs++;
            });
            passive.onKeyUp(key=>{
                if (String(key)!=="F13") { interrupted=true; return; }
                if (!held) duplicates++;
                held=false;
                ups++;
            });
            for (let n=0;n<750 && Date.now()-id<15000 && !interrupted && ups<10 && downs<100;n++)
                await sleep(20);
        } finally {
            passive.dispose();
        }
        put("key-test",{downs,ups,duplicates,complete:!interrupted && !held && downs===10 && ups===10 && !duplicates});
        return;
    }
    let touched = false;
    const check = () => {
        if (touched || get("stop")) throw Error(touched ? "input_interference" : "cancelled");
        if (Date.now()-id > 15000 || Date.now()<id) throw Error("expired");
    };
    async function receive(name, ttl) {
        for (let i=0; i<1300; i++) {
            check();
            const m = get(name);
            if (m) {
                const age = Date.now()-m.at;
                if (!Number.isFinite(age) || age<0 || age>ttl) throw Error("stale_"+name);
                return m;
            }
            await sleep(10);
        }
        throw Error("timeout");
    }
    function snapshot(name) {
        const p = genshin.getPositionFromMap("Teyvat",0);
        const yaw = genshin.getCameraOrientation();
        if (!p || ![p.x,p.y,yaw].every(Number.isFinite) || yaw<0 || yaw>=360)
            throw Error("no_map");
        const img = captureGameRegion();
        try {
            // 保留主画面，不输出底部 UID 所在条带。
            const crop = img.deriveCrop(0,0,img.width,Math.floor(img.height*0.94));
            try {
                const captured = Date.now();
                if (!file.writeImageSync(name+".png",crop.srcMat)) throw Error("image_write_failed");
                put(name,{captured,yaw,x:p.x,y:p.y,width:img.width,height:img.height,version});
            } finally { crop.dispose(); }
        } finally { img.dispose(); }
    }
    let hook;
    try {
        put("ready",{version});
        const prep=await receive("prepare",200);
        const {dx,dy}=prep;
        if (![dx,dy].every(v=>Number.isInteger(v)&&Math.abs(v)<=16)) throw Error("bounds");
        if (["left","right"].includes(action) ? (!dx || dy) :
            ["up","down"].includes(action) ? (!dy || dx) : (dx || dy)) throw Error("axis");
        hook=new KeyMouseHook();
        const veto=()=>{ touched=true; };
        hook.onKeyDown(veto);
        hook.onKeyUp(veto);
        hook.onMouseDown(veto);
        hook.onMouseUp(veto);
        hook.onMouseWheel(veto);
        hook.onMouseMove(veto,10);
        snapshot("before");
        const go=await receive("grant",65);
        check();
        if (Date.now()-go.at>65) throw Error("grant_expired");
        // 不跨 await 持有按键。仅一次 BGI 成对按键/中键或相对位移，没有重试。
        if (action==="step") keyPress("VK_W");
        else if (action==="center") middleButtonClick();
        else moveMouseBy(dx,dy);
        put("returned",{dx,dy});
        hook.dispose();
        hook=null;
        await sleep(210);
        if (get("stop")) throw Error("cancelled_after_call");
        snapshot("after");
    } catch (err) {
        put("fault",{reason:String(err.message||"unknown").slice(0,80)});
    } finally {
        if (hook) hook.dispose();
    }
})();
