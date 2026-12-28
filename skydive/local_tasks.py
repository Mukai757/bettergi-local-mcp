"""AI 入口的边界控制。任务计划、角度试算、实机单次校验严格分开。"""
import json
import math
import os
from pathlib import Path
import time
from desktop import ROOT,probe
from policy import Report,Stop,BASE,pulse
from smoke import Smoke,trigger_state,eligible

PREF=json.loads((BASE/"preferences.json").read_text(encoding="utf-8"))
STATE=BASE/"state"


def preflight(r):
    p=probe()
    g=p.get("gameWindow") or {}
    flags=trigger_state()
    blocks=[]
    if any(v is not False for v in flags.values()):
        blocks.append("bgi_conflict")
    if not g.get("foreground"):
        blocks.append("game_not_foreground")
    if not eligible(p):
        blocks.append("window_or_idle_check")
    bridge=Smoke()
    try:
        bridge.ensure()
        if (bridge.folder/"pulse.lock").exists():
            blocks.append("busy_or_stale_lock")
    except Stop as ex:
        blocks.append(str(ex))
    except OSError:
        blocks.append("bridge_unreadable")
    r.note("preflight",blocking=blocks,flags=flags,game=g,inputAgeMs=p["inputAgeMs"],
           grant=False,owner="unknown",required=["manual_safe_scene","fresh_bgi_ready","hud_and_heading"])
    if blocks:
        raise Stop("live_conditions_blocked")
    return "manual_checks_still_required"


def checkpoint():
    p=probe()
    g=p["gameWindow"]
    return {"game":p["pids"]["game"],"bgi":p["pids"]["bgi"],
            "hwnd":g["hwnd"] if g else None,
            "size":[g["clientWidth"],g["clientHeight"],g["dpi"]] if g else None}


def preview(degrees,scale):
    if not math.isfinite(degrees) or not 0<abs(degrees)<=180 or not math.isfinite(scale) or not .05<=scale<=5:
        raise Stop("invalid_angle")
    cap=min(16,int(10/scale))
    total=round(abs(degrees)/scale)
    if total<1:
        raise Stop("below_one_unit")
    n,last=divmod(total,cap)
    return dict(degrees=degrees,direction="right" if degrees>0 else "left",
                hypotheticalDegreesPerUnit=scale,fullPulses=n,fullUnits=cap,lastUnits=last,
                estimatedDegrees=math.copysign(total*scale,degrees),singlePulsePossible=bool(total<=cap and abs(degrees)<=10),
                realCalibration=False,dispatched=False)


def calibration_file(action):
    if action not in ("left","right"):
        raise Stop("unknown_direction")
    return STATE/(action+".json")


def live_command(opts,fp):
    direction=opts["scenario"]
    if opts["mode"]=="pulse":
        if direction not in ("up","down","step","center"):
            raise Stop("unknown_direction")
        return pulse(direction,8),None
    if opts["mode"]=="calibrate":
        return pulse(direction,8),None
    deg=opts["degrees"]
    if not 1<=abs(deg)<=10 or direction!=("right" if deg>0 else "left"):
        raise Stop("single_turn_limit")
    try:
        record=json.loads(calibration_file(direction).read_text(encoding="utf-8"))
        if not (record["fingerprint"]==fp and 0<=time.time()-record["time"]<=600 and record["direction"]==direction):
            raise Stop("calibration_stale")
        scale=record["degreesPerUnit"]
        if type(scale) not in (int,float) or not .05<=scale<=5:
            raise Stop("calibration_invalid")
    except (OSError,ValueError,KeyError,TypeError):
        raise Stop("calibration_needed")
    units=round(abs(deg)/scale)
    if not 1<=units<=16 or abs(units*scale-abs(deg))>max(.5,abs(deg)*.1):
        raise Stop("single_turn_limit")
    return pulse(direction,units),abs(deg)


class LocalPulse(Smoke):
    def command(self):
        return self.request

    def guard(self):
        super().guard()
        if not self.granted and self.game["hwnd"]!=self.fingerprint["hwnd"]:
            raise Stop("window_changed")

    def send(self,name,**fields):
        if name=="grant":
            if checkpoint()!=self.fingerprint:
                raise Stop("window_changed")
        super().send(name,**fields)


def keycheck(r):
    root=ROOT/"User"
    exe=ROOT/"BetterGI.exe"
    # 启动时会创建 BgiMacro。配合二进制中可见的公开功能名称核对发行包差异。
    if not exe.is_file():
        raise Stop("bgi_missing")
    import mmap
    with exe.open("rb") as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        symbols={name:data.find(name.encode())>=0 for name in
                 ("KeyMacroRunner","KeyMacroHotkeyHost","KeyMacroConfig","KeyMouseHook","MoveMouseBy","GetCameraOrientation")}
    folder=root/"BgiMacro"
    r.note("installed",namesPresent=symbols,macroDirectory=folder.is_dir(),
           nativeMacroConfirmed=False,triggers=trigger_state(),keySent=False)
    report=root/"JsScript/GuardedPulse/key-test.json"
    if not report.is_file():
        raise Stop("no_key_receipt")
    if report.stat().st_size>512 or report.is_symlink():
        raise Stop("invalid_key_receipt")
    d=json.loads(report.read_text(encoding="utf-8-sig"))
    if not isinstance(d,dict) or d.get("action")!="key_test" or not all(
        type(d.get(k)) is int and 0<=d[k]<=100 for k in ("downs","ups","duplicates")):
        raise Stop("invalid_key_receipt")
    if type(d.get("at")) is not int or type(d.get("id")) is not int or not 0<=d["at"]-d["id"]<=16000:
        raise Stop("invalid_key_receipt")
    if not 0<=time.time()*1000-d["at"]<=600000:
        raise Stop("old_key_receipt")
    r.note("js_listener",downs=d["downs"],ups=d["ups"],duplicates=d["duplicates"],
           source="BGI KeyMouseHook",nativeMacro=False)
    if d.get("complete") is not True or d["downs"]!=10 or d["ups"]!=10 or d["duplicates"]!=0:
        raise Stop("key_count_mismatch")
    return "ten_pairs_reported"


class LocalTask(Report):
    def run(self,kind,opts):
        self.data.update(readOnly=True,simulated=False)
        try:
            self.check()
            if kind=="observe":
                from world import observe
                outcome=observe(self,opts["source"])
            elif kind=="mission":
                if opts["kind"] not in PREF["questKinds"]:
                    raise Stop("unsupported_scope")
                self.note("scope",goal=PREF["questKinds"][opts["kind"]],
                          budgetMinutes=opts.get("minutes",PREF["defaultMinutes"]),
                          maxRetries=PREF["retryLimitPerStage"],preferences=PREF)
                catalog=ROOT/"User/JsScript/AutoStoryLoader/manifest.json"
                self.note("preflight",triggers=trigger_state(),storyLoader=catalog.is_file(),
                          questRouteVerified=False,storyAuthorized=False,liveStarted=False,
                          fallback="Skydive 仅供人工选择，不自动启动")
                raise Stop("story_execution_disabled")
            elif kind=="keycheck":
                outcome=keycheck(self)
            elif kind=="camera":
                if opts["mode"]=="preflight":
                    outcome=preflight(self)
                elif opts["mode"]=="preview":
                    self.data.update(simulated=True)
                    self.note("preview",**preview(opts["degrees"],opts.get("previewScale",1)))
                    outcome="preview_only"
                else:
                    state=trigger_state()
                    self.note("triggers",values=state)
                    if any(v is not False for v in state.values()):
                        raise Stop("bgi_conflict")
                    fp=checkpoint()
                    if not fp["hwnd"] or len(fp["bgi"])!=1:
                        raise Stop("window_unavailable")
                    action=opts["scenario"]
                    s=LocalPulse(self.publish,self.interrupted)
                    s.request=live_command(opts,fp)
                    s.fingerprint=fp
                    result=s.run(action)
                    if opts["mode"]=="calibrate" and result["status"]=="completed":
                        measure=result["measurement"]
                        scale=measure["degreesPerUnit"]
                        if not .05<=scale<=5 or checkpoint()!=fp:
                            return s.finish("calibration_invalid")
                        try:
                            STATE.mkdir(exist_ok=True)
                            path=calibration_file(action)
                            tmp=path.with_suffix("."+str(os.getpid())+".tmp")
                            with tmp.open("x",encoding="utf-8") as stream:
                                json.dump(dict(direction=action,fingerprint=fp,time=time.time(),
                                    degreesPerUnit=scale),stream)
                            os.replace(tmp,path)
                            result["calibrationStoredSeconds"]=600
                        except OSError:
                            return s.finish("calibration_write_failed")
                    return result
            else:
                raise Stop("invalid_request")
            self.check()
            return self.finish(outcome,True)
        except Stop as ex:
            return self.finish(str(ex))
        except Exception as ex:
            self.note("error",typeName=type(ex).__name__)
            return self.finish("local_task_failed")
