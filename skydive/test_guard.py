"""不启动 BetterGI 或游戏，不写外部目录，不发送任何桌面输入。"""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
import os
import time
import unittest
from unittest.mock import patch
from unittest.mock import Mock
import cv2 as cv

import numpy as np
from desktop import physical_point
from client import Client
from policy import BASE, CASES, Replay, Report, Stop, pulse, choose_anchor, verify
from vision import read, displacement, parse_ocr, hud, template, inspect
from smoke import Smoke, measured_command, eligible
from inbox_reader import Reader


class Timelines(unittest.TestCase):
    pass


def generate(key):
    def check(t):
        result=Replay().run(dict(scenario=key,paceMs=0))
        t.assertEqual(result["outcome"],CASES[key]["expected"])
        t.assertTrue(result["releaseVerified"])
        t.assertFalse(result["running"])
        t.assertEqual(result["held"],[])
        t.assertLessEqual(result["issued"],6)
        t.assertLessEqual(result["observed"],result["executed"])
        t.assertLessEqual(result["executed"],result["issued"])
        t.assertEqual(result["resourceUse"],[])
        if key in ("focus","user","bgi","nack","uncertain","delayed","exception"):
            t.assertEqual((result["issued"],result["executed"],result["observed"]),(1,0,0))
            t.assertIn("sim_up",[e["event"] for e in result["evidence"]])
        if key in ("climb","drop"):
            t.assertEqual(result["issued"],1)
        if key=="pillar":
            t.assertEqual(result["issued"],3)
        if key=="combat":
            t.assertEqual(result["issued"],2)
        if key in ("anchor","low_hp","loading","special","qte","hidden_hud","turret","escort_loss","board","unknown"):
            t.assertEqual(result["issued"],0)
        if key=="board":
            e=next(e for e in result["evidence"] if e["event"]=="board")
            t.assertEqual(len(e["units"]),5)
            t.assertEqual(e["progress"],[52,62])
        if key.startswith("camera_"):
            t.assertEqual((result["issued"],result["observed"]),(1,1))
    return check


for key in CASES:
    setattr(Timelines,"test_"+key,generate(key))


class Unit(unittest.TestCase):
    def test_multi_dpi(self):
        self.assertEqual(physical_point(960,540,[-2560,0,2560,1440],[-2560,0,4480,1440])[0],[-1280,720])
        self.assertEqual(physical_point(0,0,[0,0,2560,1440],[0,0,5920,2160]),([0,0],[0,0]))
        with self.assertRaises(ValueError):
            physical_point(1920,540,[0,0,1920,1080],[0,0,1920,1080])

    def test_all_owned(self):
        r=Report()
        r.held.update(["W","A","MButton","Q"])
        r.release()
        self.assertEqual(r.held,set())
        self.assertEqual(len(r.data["evidence"]),4)

    def test_cancel_during_hold(self):
        flag=[]
        r=Replay(lambda d:flag.append(1) if d["held"] else None,lambda:"client" if flag else None)
        out=r.run(dict(scenario="interrupt",paceMs=0))
        self.assertEqual((out["status"],out["held"]),("cancelled",[]))
        self.assertIn("sim_up",[e["event"] for e in out["evidence"]])

    def test_retries_and_limits(self):
        self.assertEqual(Replay().run(dict(scenario="recovery",paceMs=0,retries=0))["error"],"stuck")
        self.assertEqual(Replay().run(dict(scenario="normal",paceMs=0,maxActions=1))["error"],"action_limit")

    def test_map(self):
        self.assertEqual(choose_anchor("up",[["down",1],["up",7]]),["up",7])
        self.assertIsNone(choose_anchor(None,[["down",1]]))

    def test_calibration(self):
        self.assertEqual(pulse("up",6,1,-1),(0,6))
        with self.assertRaises(ValueError):
            pulse("up",36)
        with patch.dict(os.environ,dict(GUARD_DEGREES="4",GUARD_DEGREES_PER_UNIT=".5",GUARD_X_SIGN="-1")):
            self.assertEqual(measured_command("left"),((8,0),4))
            with self.assertRaises(Stop):
                measured_command("up")
        self.assertEqual(verify("right",2,10,dict(dx=-7,dy=0,confidence=.9),0,(8,0),3)[0],"angle_miss")

    def test_no_texture(self):
        flat=np.zeros((300,600,3),np.uint8)
        self.assertEqual(displacement(flat,flat)["confidence"],0)

    def test_ocr(self):
        self.assertEqual(parse_ocr(["地下 19米"])["layer"],"地下")
        self.assertIsNone(parse_ocr(["地下 上层 2m 5m"])["distance"])

    def test_bgi_templates(self):
        if any(template(x) is None for x in ("space","x","hud")):
            self.skipTest("本机 BGI 模板不可用")
        a=np.full((1080,1920,3),70,np.uint8)
        for name,x,y,mode in [("hud",50,40,"hud"),("space",1680,930,"flight"),("x",1570,878,"climb")]:
            t=template(name)
            h,w=t.shape
            a[y:y+h,x:x+w]=t[:,:,None]
            self.assertEqual(hud(a)["modeCandidate"],mode)

    def test_deny_unsafe_window(self):
        g=dict(foreground=True,minimized=False,is169=True,atLeast1080p=True,insideDesktop=True,
               responsive=True,dpi=120)
        p=dict(gameWindow=g,pids={"bgi":[1]},inputAgeMs=900)
        self.assertTrue(eligible(p))
        for item in ("foreground","is169","atLeast1080p","responsive","insideDesktop","dpi"):
            self.assertFalse(eligible({**p,"gameWindow":{**g,item:False}}))
        self.assertFalse(eligible({**p,"inputAgeMs":2}))

    def test_smoke_uninstalled(self):
        s=Smoke()
        s.folder=BASE/"not-installed"
        self.assertEqual(s.run("right")["error"],"bridge_missing")

    def test_synthetic_js_exchange(self):
        # 同时运行实际 Python 交接逻辑和实际 JS，以假窗口、假宿主和几何图隔离游戏。
        with tempfile.TemporaryDirectory(dir=os.environ.get("GUARD_TEST_TMP")) as d:
            s=Smoke()
            s.folder=Path(d)
            shutil.copytree(BASE/"GuardedPulse",d,dirs_exist_ok=True)
            (s.folder/"synthetic-test.txt").touch()
            for filename,frame in [("before","idle"),("after","right")]:
                a=read(BASE/"frames"/(frame+".png"))[:338]
                (s.folder/(filename+".png")).write_bytes(cv.imencode(".png",a)[1].tobytes())
            fake=Mock()
            fake.GetAsyncKeyState.return_value=0
            fake.GetForegroundWindow.return_value=1
            fake.GetDpiForWindow.return_value=120
            fake.IsIconic.return_value=0
            fake.GetWindowThreadProcessId.side_effect=lambda h,p:setattr(p._obj,"value",8)
            g=dict(hwnd=1,clientWidth=640,clientHeight=360,foreground=True,minimized=False,
                   is169=True,atLeast1080p=True,insideDesktop=True,responsive=True,dpi=120)
            p=dict(gameWindow=g,pids={"bgi":[1],"game":[8]},inputAgeMs=900)
            with patch("smoke.trigger_state",return_value={"autoSkipConfig":False}), \
                 patch("smoke.probe",return_value=p), patch("smoke.windows",return_value=fake), \
                 patch("smoke.last_input",return_value=100), \
                 patch("vision.hud",return_value=dict(modeCandidate="hud",missing=[],templateScores={})), \
                 patch.dict(os.environ,{"GUARD_UNITS":"8","GUARD_X_SIGN":"1","GUARD_Y_SIGN":"1"}):
                os.environ.pop("GUARD_DEGREES",None)
                with subprocess.Popen(["node",str(BASE/"mock-bgi.mjs")],cwd=d) as child:
                    try:
                        result=s.run("right")
                        self.assertEqual(result["outcome"],"effect_observed",result)
                        self.assertTrue(result["hostReturned"])
                        self.assertIsNone(result["executed"])
                        self.assertEqual(result["observed"],1)
                        self.assertEqual(child.wait(timeout=2),0)
                    finally:
                        if child.poll() is None:
                            child.terminate()

    def test_inbox(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("GUARD_TEST_TMP")) as d:
            r=Reader()
            r.folder=Path(d)
            self.assertEqual(r.run({})["error"],"no_001_png")
            for name,png in [("001","idle"),("002","right")]:
                shutil.copyfile(BASE/"frames"/(png+".png"),r.folder/(name+".png"))
            result=Reader()
            result.folder=Path(d)
            info=result.run({})
            self.assertTrue(info["readOnly"])
            self.assertEqual(info["issued"],0)
            self.assertAlmostEqual(info["evidence"][1]["flow"]["dx"],-8,delta=.3)
            (r.folder/"001.png").write_text("invalid",encoding="utf-8")
            self.assertEqual(r.run({})["error"],"invalid_png")


class Transport(unittest.TestCase):
    def test_legacy(self):
        with Client(guard=False) as c:
            self.assertEqual(len(c.tools),29)
            self.assertIn("bgi_run_js",c.tools)

    def test_profile(self):
        with Client() as c:
            self.assertEqual(len(c.tools),4)
            self.assertNotIn("bgi_guard_smoke",c.tools)
            for name in ("bgi_run_js","constructor","__proto__","bgi_guard_smoke"):
                with self.assertRaisesRegex(RuntimeError,"32602"):
                    c.rpc("tools/call",dict(name=name,arguments={}))
            for sample in (dict(scenario="../x"),dict(scenario="normal",force=True),dict(scenario="normal",maxActions=9)):
                self.assertEqual(c.call("start",**sample)["error"],"invalid_arguments")
            self.assertEqual(c.call("probe")["status"],"sampled")
            j=c.call("start",scenario="camera_up")
            self.assertEqual(c.wait(j)["observed"],1)

    def test_cancel_busy(self):
        with Client() as c:
            j=c.call("start",scenario="watch",paceMs=800)
            self.assertEqual(c.call("start",scenario="normal")["error"],"busy")
            self.assertEqual(c.call("cancel",jobId="old")["error"],"unknown_job")
            z=c.call("cancel",jobId=j["jobId"])
            self.assertTrue(z["cancellation"]["confirmed"],z)
            self.assertFalse(z["running"])
            self.assertEqual(c.call("cancel",jobId=j["jobId"]),z)
            self.assertEqual(c.call("status",jobId=j["jobId"]),z)

    def test_late_rpc_cancel_does_not_target_async_job(self):
        with Client() as c:
            j=c.call("start",scenario="watch",paceMs=700)
            c.notify("notifications/cancelled",dict(requestId=c.n))
            self.assertTrue(c.call("status",jobId=j["jobId"])["running"])
            self.assertEqual(c.call("cancel",jobId=j["jobId"])["interruptedBy"],"client")

    def test_deadline(self):
        with Client() as c:
            j=c.call("start",scenario="watch",paceMs=800,timeoutMs=1100)
            r=c.wait(j)
            self.assertFalse(r["running"])
            self.assertEqual(r["error"],"deadline")

    def test_eof(self):
        c=Client()
        self.assertTrue(c.call("start",scenario="watch",paceMs=1000)["running"])
        c.close()
        self.assertEqual(c.process.returncode,0)


if __name__=="__main__":
    unittest.main(verbosity=2)
