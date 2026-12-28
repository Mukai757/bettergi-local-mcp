"""同一个 stdio 客户端供本地面板、CLI 和集成测试复用。"""
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

HERE=Path(__file__).resolve().parent


class Client:
    def __init__(self,extra=(),guard=True,local=False):
        cmd=["node",str(HERE.parent/"bettergi-mcp.mjs")]
        if local:
            if extra or not guard:
                raise ValueError("local_profile_only")
            cmd=["node",str(HERE/"local.mjs")]
        elif guard and not extra:
            cmd=["node",str(HERE/"safe.mjs")]
        elif guard:
            cmd.append("--skydive")
        python=Path(sys.executable)
        if python.name.lower()=="pythonw.exe":
            python=python.with_name("python.exe")
        self.process=subprocess.Popen(cmd+list(extra),cwd=HERE.parent,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,text=True,encoding="utf-8",env={**os.environ,"GUARD_PYTHON":str(python)},
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        self.lines=queue.Queue()
        self.n=0
        self.records=[]
        self.lock=threading.Lock()
        self.reader=threading.Thread(target=self._drain,daemon=True)
        self.reader.start()
        try:
            self.info=self.rpc("initialize",dict(protocolVersion="2025-06-18" if guard else "2024-11-05",capabilities={},
                                      clientInfo=dict(name="local-panel",version="0.1")))
            self.notify("notifications/initialized",{})
            self.tools={t["name"]:t["inputSchema"] for t in self.rpc("tools/list",{})["tools"]}
        except Exception:
            self.close()
            raise

    def _drain(self):
        try:
            for line in self.process.stdout:
                self.lines.put(json.loads(line))
        finally:
            self.lines.put(None)

    def _write(self,msg):
        self.process.stdin.write(json.dumps(msg,ensure_ascii=False)+"\n")
        self.process.stdin.flush()

    def notify(self,name,args):
        self._write(dict(jsonrpc="2.0",method=name,params=args))

    def rpc(self,name,args):
        with self.lock:
            self.n+=1
            req=dict(jsonrpc="2.0",id=self.n,method=name,params=args)
            self._write(req)
            msg=self.lines.get(timeout=7)
            self.records.append(dict(request=req,response=msg))
            if not msg or msg["id"]!=self.n or "error" in msg:
                raise RuntimeError(str(msg))
            return msg["result"]

    def call(self,name,**kwargs):
        return self.rpc("tools/call",dict(name="bgi_guard_"+name,arguments=kwargs))["structuredContent"]

    def wait(self,job):
        until=time.monotonic()+23
        while job["running"] and time.monotonic()<until:
            time.sleep(.10)
            job=self.call("status",jobId=job["jobId"])
        if job["running"]:
            raise TimeoutError
        return job

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        finally:
            self.reader.join(1)
            self.process.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()


def demo():
    with Client() as c:
        print(json.dumps({"server":c.info,"tools":list(c.tools)},ensure_ascii=False))
        for event in (c.call("probe"),c.wait(c.call("start",scenario="camera_right"))):
            print(json.dumps(event,ensure_ascii=False))
        match=c.call("start",scenario="watch",paceMs=750)
        print(json.dumps(match))
        time.sleep(.8)
        print(json.dumps(c.call("cancel",jobId=match["jobId"]),ensure_ascii=False))


def cli():
    ap=argparse.ArgumentParser()
    ap.add_argument("command",choices=["list","probe","run","demo","smoke"])
    ap.add_argument("scenario",nargs="?")
    args=ap.parse_args()
    if args.command=="demo":
        demo()
        return
    extra=[]
    if args.command=="smoke":
        if args.scenario not in ("left","right","up","down","center","step"):
            ap.error("explicit direction required")
        extra=["--reviewed-one="+args.scenario]
    with Client(extra) as c:
        if args.command=="list":
            print(json.dumps(c.tools,ensure_ascii=False,indent=2))
            return
        if args.command=="run":
            result=c.call("start",scenario=args.scenario)
        elif args.command=="smoke":
            result=c.call("smoke")
        else:
            result=c.call("probe")
        if result["running"]:
            print(json.dumps(result),flush=True)
            result=c.wait(result)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if result["error"]:
            sys.exit(2)


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cli()
