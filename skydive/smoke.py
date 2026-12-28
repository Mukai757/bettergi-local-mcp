"""人工双端授权的单脉冲路径。仅 BGI 脚本可发输入，此进程不注入。"""
import ctypes as c
from ctypes import wintypes as w
import json
import math
import os
from pathlib import Path
import time

import numpy as np
from desktop import ROOT, probe, windows, last_input
from policy import BASE, Report, Stop, pulse, verify
from vision import read, inspect, displacement


def ms():
    return time.time_ns()//1000000


def trigger_state():
    try:
        cfg=json.loads((ROOT/"User/config.json").read_text(encoding="utf-8-sig"))
        return {k:cfg.get(k,{}).get("enabled") for k in
                ("autoSkipConfig","quickTeleportConfig","autoEatConfig","autoPickConfig")}
    except (OSError,ValueError,AttributeError):
        return {"config":"unavailable"}


def eligible(p):
    g=p["gameWindow"]
    return bool(g and len(p["pids"]["bgi"])==1 and g["foreground"] and g["responsive"]
                and not g["minimized"] and g["is169"] and g["insideDesktop"]
                and g["atLeast1080p"] and g["dpi"] and p["inputAgeMs"]>=800)


def measured_command(action):
    sign_x=int(os.environ.get("GUARD_X_SIGN","1"))
    sign_y=int(os.environ.get("GUARD_Y_SIGN","1"))
    units=int(os.environ.get("GUARD_UNITS","8"))
    target=None
    # 不为俯仰轴假设角度。校准系数只在同设备、同灵敏度、同模式才有意义。
    if "GUARD_DEGREES" in os.environ:
        target=float(os.environ["GUARD_DEGREES"])
        scale=float(os.environ.get("GUARD_DEGREES_PER_UNIT","0"))
        if action not in ("left","right") or not .5<=target<=10 or not .05<=scale<=5:
            raise Stop("calibration_needed")
        units=round(target/scale)
    return pulse(action,units,sign_x,sign_y),target


class Smoke(Report):
    folder=ROOT/"User/JsScript/GuardedPulse"
    ident=None
    game=None
    granted=False

    def ensure(self):
        if any(d.is_symlink() or d.is_junction() for d in [self.folder,self.folder.parent,self.folder.parent.parent]):
            raise Stop("linked_folder")
        for name in ("manifest.json","main.js","settings.json"):
            path=self.folder/name
            if not path.is_file() or path.is_symlink() or path.stat().st_nlink!=1:
                raise Stop("bridge_missing")
            if path.read_bytes()!=(BASE/"GuardedPulse"/name).read_bytes():
                raise Stop("script_mismatch")
        for name in ("ready","prepare","grant","returned","before","after","stop","fault","key-test"):
            for suffix in (".json",".png"):
                p=self.folder/(name+suffix)
                if p.is_symlink() or p.is_junction() or (p.exists() and (not p.is_file() or p.stat().st_nlink!=1)):
                    raise Stop("linked_message")

    def load(self,name):
        path=self.folder/(name+".json")
        try:
            if path.stat().st_size>4096:
                raise Stop("oversize_message")
            d=json.loads(path.read_text(encoding="utf-8-sig"))
        except (FileNotFoundError,json.JSONDecodeError):
            return None
        if not isinstance(d,dict) or d.get("action")!=self.action:
            return None
        if self.ident is not None and d.get("id")!=self.ident:
            return None
        return d

    def send(self,name,**fields):
        if name=="grant" and any(v is not False for v in trigger_state().values()):
            raise Stop("bgi_conflict")
        out=self.folder/(name+".json")
        tmp=self.folder/(name+"."+str(os.getpid())+".tmp")
        with tmp.open("x",encoding="utf-8") as stream:
            json.dump(dict(id=self.ident,action=self.action,at=ms(),**fields),stream)
        if name!="stop":
            try:
                self.guard()
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
        os.replace(tmp,out)

    def guard(self):
        self.check()
        h=w.HWND(self.game["hwnd"])
        pid=w.DWORD()
        self.u.GetWindowThreadProcessId(h,c.byref(pid))
        if self.u.GetForegroundWindow()!=h.value or pid.value!=self.pid or self.u.IsIconic(h):
            raise Stop("focus_lost")
        if self.u.GetDpiForWindow(h)!=self.game["dpi"]:
            raise Stop("dpi_changed")
        if not self.granted:
            if last_input()!=self.tick or self.keys_down():
                raise Stop("user_or_bgi")

    def keys_down(self):
        return any(self.u.GetAsyncKeyState(k)&0x8000 for k in (1,2,4,5,6,*range(8,255)))

    def receive(self,name,limit):
        deadline=time.monotonic()+limit/1000
        while time.monotonic()<deadline:
            self.guard()
            if fault:=self.load("fault"):
                self.note("host_fault",reason=str(fault.get("reason"))[:80])
                raise Stop("host_fault")
            if d:=self.load(name):
                if not 0<=ms()-d["at"]<350:
                    raise Stop("late_ack")
                return d
            self.wait(8)
        raise Stop(name+"_timeout")

    def image(self,name,d):
        width,height=d["width"],d["height"]
        if (width,height)!=(self.game["clientWidth"],self.game["clientHeight"]):
            raise Stop("size_mismatch")
        img=read(self.folder/(name+".png"))
        if img.shape[:2]!=(int(height*.94),width):
            raise Stop("bad_crop")
        img=np.pad(img,((0,height-len(img)),(0,0),(0,0)))
        stats=inspect(img)
        self.note(name,yaw=d["yaw"],heading=stats["heading"],modeCandidate=stats["modeCandidate"],
                  frameAgeMs=ms()-d["captured"],scores=stats["templateScores"])
        if stats["modeCandidate"]!="hud" or stats["missing"] or stats["black"] or stats["heading"] is None:
            raise Stop("hud_uncertain")
        if not 0<=ms()-d["captured"]<=500:
            raise Stop("stale_frame")
        return img,stats["heading"]

    def operate(self):
        command,target=self.command()
        self.u=windows()
        min_ready=ms()
        self.note("await_manual_bgi",action=self.action,waitMs=11000)
        self.publish(self.data)
        while ms()-min_ready<11000:
            self.check()
            r=self.load("ready")
            if r and min_ready<=r["id"]<=ms() and ms()-r["id"]<9000:
                p=probe()
                if eligible(p):
                    self.ident=r["id"]
                    self.game=p["gameWindow"]
                    self.pid=p["pids"]["game"][0]
                    self.tick=last_input()
                    break
            self.wait(55)
        if not self.game:
            raise Stop("manual_ready_timeout")
        self.send("prepare",dx=command[0],dy=command[1])
        before=self.receive("before",3800)
        img,h=self.image("before",before)
        if self.action=="center" and abs((before["yaw"]-h+180)%360-180)<8:
            raise Stop("already_aligned")
        # 临发前再次核对窗口、进程和输入变化。不启动 BGI，不尝试抢焦点。
        q=probe()
        if not eligible(q) or q["gameWindow"]!=self.game or q["pids"]!=p["pids"]:
            raise Stop("ownership_changed")
        if not 0<=ms()-before["captured"]<=500:
            raise Stop("stale_frame")
        self.send("grant")
        self.granted=True
        self.data.update(issued=1,executed=None,releaseVerified=False,held=None)
        self.note("grant_issued",ttlMs=65,command=command)
        self.publish(self.data)
        returned=self.receive("returned",230)
        self.note("bgi_void_return",at=returned["at"])
        self.data["hostReturned"]=True
        if [returned["dx"],returned["dy"]]!=list(command):
            raise Stop("wrong_receipt")
        post_tick=last_input()
        after=self.receive("after",2200)
        if last_input()!=post_tick:
            raise Stop("input_origin_unknown")
        other,h2=self.image("after",after)
        self.guard()
        if last_input()!=post_tick:
            raise Stop("input_origin_unknown")
        flow=displacement(img,other)
        self.data["confidence"]=flow["confidence"]
        self.note("screen_motion",**flow)
        if self.action=="step":
            delta=math.hypot(after["x"]-before["x"],after["y"]-before["y"])
            self.note("map_delta",distance=delta)
            if not .15<delta<4 or flow["confidence"]<.60 or math.hypot(flow["dx"],flow["dy"])<1.3:
                raise Stop("movement_unverified")
        else:
            outcome,cal=verify(self.action,before["yaw"],after["yaw"],flow,h2,command,target)
            if outcome!="effect_observed":
                raise Stop(outcome)
            self.data["measurement"]=cal
        self.data["observed"]=1
        return "effect_observed"

    def command(self):
        return measured_command(self.action)

    def run(self,action):
        self.action=action
        self.data.update(simulated=False,hostReturned=False)
        lock=self.folder/"pulse.lock"
        owned=False
        result="error"
        try:
            self.ensure()
            if any(v is not False for v in trigger_state().values()):
                raise Stop("bgi_conflict")
            with lock.open("x") as f:
                owned=True
                f.write(str(os.getpid()))
            result=self.operate()
        except Stop as e:
            result=str(e)
        except FileExistsError:
            result="busy_or_stale_lock"
        except PermissionError:
            result="folder_not_writable"
        except Exception as e:
            self.note("exception",typeName=type(e).__name__)
            result="bridge_exception"
        finally:
            if owned:
                try:
                    if self.ident is not None:
                        self.send("stop")
                    if self.granted:
                        time.sleep(.075)
                        # 只检查本次可能使用的 W 或中键。不释放人工按住的其他键。
                        down=any(self.u.GetAsyncKeyState(k)&0x8000 for k in (4,87))
                        if not down and self.data["hostReturned"]:
                            self.data.update(held=[],releaseVerified=True)
                        else:
                            self.note("release_unconfirmed")
                            result="release_unconfirmed"
                    lock.unlink()
                except Exception:
                    result="cleanup_failed"
                    self.data["releaseVerified"]=False
        return self.finish(result,result=="effect_observed")
