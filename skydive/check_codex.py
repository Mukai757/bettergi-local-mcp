"""用真正的 Codex app-server 连接已注册的 bgi_local。只读检查与离线任务。"""
import json
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time


def check():
    exe=shutil.which("codex.exe")
    if not exe:
        raise RuntimeError("codex.exe not found")
    log={"client":subprocess.check_output([exe,"--version"],encoding="utf-8").strip(),"calls":[]}
    cp=subprocess.Popen([exe,"app-server","--listen","stdio://"],stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf-8",
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    messages=queue.Queue()
    def drain():
        try:
            for line in cp.stdout:
                msg=json.loads(line)
                if "id" in msg:
                    messages.put(msg)
        finally:
            messages.put(None)
    reader=threading.Thread(target=drain,daemon=True)
    reader.start()
    n=0
    def rpc(method,params,notification=False):
        nonlocal n
        n+=1
        request=dict(id=n,method=method,params=params)
        if notification:
            del request["id"]
        cp.stdin.write(json.dumps(request)+"\n")
        cp.stdin.flush()
        if notification:
            return
        res=messages.get(timeout=30)
        if not res:
            raise RuntimeError("client closed during "+method)
        if res.get("method"):
            raise RuntimeError("server requested interaction: "+res["method"])
        if "error" in res:
            raise RuntimeError(method+" "+str(res["error"].get("message",""))[:200])
        if res.get("id")!=n:
            raise RuntimeError("unexpected id")
        return res["result"]
    try:
        rpc("initialize",dict(clientInfo=dict(name="bgi_local_validation",version="0.2.0",title="Local BGI validation"),
                              capabilities=dict(experimentalApi=True)))
        rpc("initialized",{},True)
        tid=rpc("thread/start",dict(ephemeral=True,cwd=str(Path.cwd())))["thread"]["id"]
        name="bgi_local"
        for _ in range(12):
            ss=rpc("mcpServerStatus/list",dict(threadId=tid,serverName=name))
            service=next((s for s in ss["data"] if s["name"]==name),{})
            if service.get("tools"):
                break
            time.sleep(.35)
        tools=sorted(service.get("tools",{}))
        if len(tools)!=8 or any(not t.startswith("bgi_guard_") for t in tools):
            raise RuntimeError("inventory mismatch "+str(len(tools))+" "+str(service.get("runtimeStatus")))
        log.update(server=name,tools=tools,serverInfo=service.get("serverInfo"),runtimeStatus=service.get("runtimeStatus"))
        def call(key,record=True,**args):
            start=time.perf_counter()
            tool="bgi_guard_"+key
            res=rpc("mcpServer/tool/call",dict(threadId=tid,server=name,tool=tool,arguments=args))
            duration=round((time.perf_counter()-start)*1000,2)
            obj=res.get("structuredContent") or json.loads(res["content"][0]["text"])
            if record or not obj["running"]:
                log["calls"].append(dict(tool=tool,arguments=args,rpcMs=duration,isError=res.get("isError"),result=obj))
            return obj

        def run(key,simulation=False,**a):
            j=call(key,**a)
            until=time.monotonic()+20
            while j["running"] and time.monotonic()<until:
                time.sleep(.12)
                j=call("status",False,jobId=j["jobId"])
            if j["running"] or (simulation and not j.get("simulated")) or (not simulation and j.get("issued")!=0):
                raise RuntimeError("unexpected readonly result")
            return j
        if run("probe")["status"]!="sampled":
            raise RuntimeError("probe failed")
        run("camera",mode="preflight")
        if run("camera",mode="preview",degrees=-37.5,previewScale=.25)["outcome"]!="preview_only":
            raise RuntimeError("preview failed")
        run("observe",source="fixture")
        run("observe",source="distance")
        run("keycheck")
        run("mission",kind="archon")
        if run("start",True,scenario="camera_right")["observed"]!=1:
            raise RuntimeError("fixture camera observation failed")
        if run("start",True,scenario="pillar")["outcome"]!="stuck":
            raise RuntimeError("fixture wall stop failed")
        j=call("start",scenario="watch",paceMs=850,timeoutMs=15000)
        time.sleep(1)
        if not call("status",jobId=j["jobId"])["running"]:
            raise RuntimeError("watch not running")
        if call("start",scenario="normal")["error"]!="busy":
            raise RuntimeError("queue not bounded")
        c=call("cancel",jobId=j["jobId"])
        if c["running"] or not c["cancellation"]["confirmed"] or c["held"]!=[]:
            raise RuntimeError("cancel not confirmed")
        if call("status",jobId=j["jobId"])!=c:
            raise RuntimeError("unstable terminal state")
        return log
    finally:
        cp.stdin.close()
        try:
            cp.wait(6)
        except subprocess.TimeoutExpired:
            cp.kill()
            cp.wait()
        reader.join(2)
        cp.stdout.close()


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(check(),ensure_ascii=False,indent=2))
