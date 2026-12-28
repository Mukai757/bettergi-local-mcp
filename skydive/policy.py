"""本地回放控制器。策略与 I/O 分离，绝不将模拟动作转换成桌面按键。"""
import json
import math
from pathlib import Path
import time
from vision import displacement, inspect, parse_ocr, read

BASE=Path(__file__).parent
CASES=json.loads((BASE/"cases.json").read_text(encoding="utf-8"))


class Stop(Exception):
    pass


def diff(a,b):
    return (a-b+180)%360-180


def pulse(direction, units=8, xsign=1, ysign=1):
    if not (type(units) is int and 1<=units<=16 and xsign in (-1,1) and ysign in (-1,1)):
        raise ValueError("pulse_limit")
    return {"left":(-xsign*units,0),"right":(xsign*units,0),"up":(0,-ysign*units),
            "down":(0,ysign*units),"center":(0,0),"step":(0,0)}[direction]


def verify(direction, before, after, flow, heading, command, target=None):
    """水平使用小地图和背景两个证据，垂直仅报告画面位移，回正核对角色箭头。"""
    x,y=flow["dx"],flow["dy"]
    if flow["confidence"]<.60 or x is None or y is None:
        return "uncertain_flow",None
    if math.hypot(x,y)<1.3:
        return "no_visual_effect",None
    if direction in ("up","down"):
        if abs(y)<1.5*abs(x) or y*(1 if direction=="up" else -1)<=0:
            return "wrong_direction",None
        return "effect_observed",{"pixelsPerUnit":round(y/command[1],3)}
    if not all(type(v) in (int,float) and math.isfinite(v) and 0<=v<360 for v in (before,after)):
        return "yaw_missing",None
    delta=diff(after,before)
    if direction=="center":
        if heading is None or abs(diff(after,heading))>6 or abs(diff(before,heading))<8:
            return "center_unverified",None
        return "effect_observed",{"yawDelta":delta,"heading":heading}
    sign=1 if direction=="right" else -1
    if abs(x)<1.5*abs(y) or x*sign>=0 or not 1<=sign*delta<=30:
        return "wrong_direction",None
    if target is not None and abs(delta-sign*target)>max(1,target*.25):
        return "angle_miss",None
    return "effect_observed",{"yawDelta":delta,"degreesPerUnit":round(delta/command[0],3)}


def choose_anchor(floor,anchors):
    good=[a for a in anchors if floor and a[0]==floor and a[1]>=0]
    return min(good,key=lambda a:a[1]) if good else None


def board(v,ocr):
    friends=[b for b in v["bars"] if b["color"]=="green"]
    bad=[b for b in v["bars"] if b["color"]=="red"]
    for unit in friends:
        unit["nearby"]=sum(math.hypot(unit["x"]-e["x"],unit["y"]-e["y"])<=98 for e in bad)
    details=dict(units=v["bars"],progress=ocr["progress"],lineCandidate=v["path"]["line"])
    if ocr["stage"]=="escort_failed":
        return "escort_failed",details
    if any(f["nearby"]>=3 or (f["nearby"]>=2 and f["hp"]<.35) for f in friends):
        return "surrounded",details
    return "board_manual",details


class Report:
    def __init__(self, publish=lambda _:None, interrupted=lambda:None):
        self.publish=publish
        self.interrupted=interrupted
        self.start=time.monotonic()
        self.data=dict(evidence=[],held=[],issued=0,executed=0,observed=0,
                       confidence=0,running=True,error=None,releaseVerified=True)
        self.held=set()

    def note(self, kind, **fields):
        e=dict(atMs=time.time_ns()//1000000,elapsedMs=round((time.monotonic()-self.start)*1000),
               event=kind,**fields)
        self.data["evidence"]=(self.data["evidence"]+[e])[-28:]

    def check(self):
        if why:=self.interrupted():
            raise Stop(why)

    def wait(self,ms):
        end=time.monotonic()+ms/1000
        while True:
            self.check()
            rem=end-time.monotonic()
            if rem<=0:
                return
            time.sleep(min(.008,rem))

    def release(self):
        for key in sorted(self.held):
            self.note("sim_up",key=key)
        self.held.clear()
        self.data["held"]=[]
        self.data["releaseVerified"]=True

    def finish(self,reason,success=False):
        cancelled=reason in {"client","rpc","eof"}
        self.data.update(running=False,outcome=reason,
                         status="completed" if success else "cancelled" if cancelled else "stopped",
                         error=None if success or cancelled else reason,
                         interruptedBy=None if success else reason)
        self.note("terminal",reason=reason)
        return self.data


class Replay(Report):
    def run(self, options):
        self.case=CASES[options["scenario"]]
        self.limit=options.get("maxActions",6)
        self.retries=options.get("retries",1)
        self.data.update(simulated=True,resourceUse=[],origin="synthetic_png+annotations")
        self.pending=None
        self.stalls=self.gaps=self.doors=0
        self.last_attack=-9999
        self.prev_mode=None
        reason="budget_end"
        try:
            for i,event in enumerate(self.case["frames"][:80]):
                self.check()
                img=read(BASE/"frames"/(event["image"]+".png"))
                v=inspect(img,match=False)
                ocr=parse_ocr(event.get("ocr",[]))
                m=event["mode"]
                if self.prev_mode!=m or i==len(self.case["frames"])-1:
                    self.note("keyframe",index=i,frame=event["image"],annotatedMode=m,
                              heading=v["heading"],marker=v["path"]["marker"],ocr=ocr)
                self.prev_mode=m
                self.frame=event
                self.img=img
                self.v=v
                self.ocr=ocr
                self.data["frame"]=i
                self.tick(m)
                self.publish(self.data)
                self.wait(options.get("paceMs",60))
        except Stop as exc:
            reason=str(exc)
        except Exception as exc:
            self.note("exception",kindName=type(exc).__name__)
            reason="exception"
        finally:
            self.release()
        return self.finish(reason,reason in {"calibrated","effect_observed","waypoint_only",
                            "anchor_candidate","chapter_open","battle","subtask","act"})

    def send(self,action):
        self.check()
        if self.data["issued"]>=self.limit:
            raise Stop("action_limit")
        f=self.frame
        code={"forward":"W","left_step":"A","right_step":"D","combat_basic":"basic"}.get(action)
        command=None if code else pulse(action,self.case.get("units",8))
        self.data["issued"]+=1
        self.note("sim_issued",action=action,delta=command,seq=self.data["issued"])
        try:
            if code:
                self.held.add(code)
                self.data.update(held=sorted(self.held),releaseVerified=False)
                self.publish(self.data)
            if why:=f.get("during"):
                if why=="exception":
                    raise RuntimeError("simulated")
                raise Stop(why)
            delay=f.get("ackMs",10)
            if delay>220:
                self.note("discarded_ack",delayMs=delay)
                raise Stop("late_ack")
            if f.get("ack","ok")!="ok":
                raise Stop("nack" if f["ack"]=="nack" else "ack_missing")
            self.data["executed"]+=1
            self.note("sim_ack",delayMs=delay)
            if code:
                self.wait(min(180,f.get("holdMs",0)))
            self.pending=(action,self.img,self.ocr,self.frame,command)
        finally:
            self.release()

    def tick(self,m):
        f,v,ocr=self.frame,self.v,self.ocr
        if f.get("frameAge",0)>300:
            raise Stop("stale_frame")
        if v["black"]:
            self.pending=None
            self.gaps+=1
            if self.gaps>=2 or m=="walk":
                raise Stop("black_or_loading")
            return
        if m=="board":
            reason,details=board(v,ocr)
            self.note("board",**details)
            raise Stop(reason)
        if m=="settlement":
            self.data["stage"]=ocr["stage"]
            raise Stop(ocr["stage"] or "unverified_stage")
        if m=="map":
            a=choose_anchor(f.get("floor"),f.get("anchors",[]))
            self.note("map_candidate",anchor=a,teleported=False)
            raise Stop("anchor_candidate" if a else "no_matching_floor")
        if m in ("dialogue","special","cutscene"):
            self.pending=None
            if f.get("elapsed",0)>=(5 if m=="special" else 30):
                raise Stop("special_timeout" if m=="special" else "scene_timeout")
            return
        if m in ("turret","combat"):
            if f.get("latency",999 if m=="turret" else 0)>180:
                raise Stop("input_lag")
            if m=="turret":
                self.note("manual_aim",wave=f.get("wave"),charge=f.get("charge"))
                raise Stop("turret_manual")
            hp=f.get("hp",min((u["hp"] for u in v["bars"] if u["color"]=="green"),default=None))
            self.note("combat",hp=hp,cooldown=f.get("cd"),target=f.get("target"),food="denied")
            if hp is None or hp<=.35:
                raise Stop("dead" if hp==0 else "low_hp")
            if not f.get("target") or f.get("cd")!=0:
                raise Stop("cooldown")
            if f.get("t",0)-self.last_attack>=300:
                self.last_attack=f.get("t",0)
                self.send("combat_basic")
            return
        if m!="walk":
            raise Stop(m)
        if self.pending:
            act,old,prior,old_f,cmd=self.pending
            self.pending=None
            flow=displacement(old,self.img)
            self.data["confidence"]=flow["confidence"]
            self.note("observed_frame",action=act,flow=flow,distance=ocr["distance"])
            if cmd:
                outcome,cal=verify(act,old_f.get("yaw"),f.get("yaw"),flow,v["heading"],cmd)
                if outcome!="effect_observed":
                    raise Stop(outcome)
                self.data["observed"]+=1
                self.data["measurement"]=cal
                if self.case.get("camera"):
                    raise Stop("calibrated" if self.case.get("calibrate") else outcome)
            else:
                if flow["confidence"]<.6 or None in (prior["distance"],ocr["distance"]):
                    raise Stop("progress_unknown")
                delta=prior["distance"]-ocr["distance"]
                moved=math.hypot(flow["dx"],flow["dy"])>=1.5
                if delta>0 and moved:
                    self.stalls=0
                    self.data["observed"]+=1
                elif delta==0 and not moved:
                    self.stalls+=1
                else:
                    raise Stop("conflicting_progress")
                if self.stalls>=3:
                    self.note("stop_first",noProgress=self.stalls)
                    if f.get("slow"):
                        raise Stop("slow_uncertain")
                    side=f.get("clearSide")
                    if not self.retries or side not in ("left","right") or not f.get("safe") or not f.get("road") or f.get("door") or f.get("nextLevel"):
                        raise Stop("stuck")
                    self.retries-=1
                    self.stalls=0
                    self.send(side+"_step")
                    return
        if self.case.get("camera"):
            self.send(self.case["camera"])
            return
        if not self.case.get("calibrated",True):
            raise Stop("calibration_needed")
        if not f.get("road") or not f.get("safe") or not f.get("level"):
            raise Stop("terrain")
        if f.get("nextLevel",f["level"])!=f["level"]:
            raise Stop("level_change")
        if f.get("door")=="closed" and self.doors<1:
            self.doors+=1
            return
        if f.get("door") not in (None,"open"):
            raise Stop("unverified_exit")
        if f.get("arrived") and self.data["observed"] and not self.stalls:
            raise Stop("waypoint_only")
        if v["heading"] is None or ocr["distance"] is None or v["path"]["marker"] is None:
            raise Stop("route_unknown")
        path=v["path"]
        if path["coverage"]<.63:
            self.gaps+=1
            if self.gaps>=2:
                raise Stop("route_lost")
            self.note("wait_line",coverage=path["coverage"])
            return
        self.gaps=0
        turn=path["bend"]
        self.note("route",bend=turn,level=f["level"],distance=ocr["distance"])
        self.send("forward" if abs(turn)<20 else "left" if turn<0 else "right")
