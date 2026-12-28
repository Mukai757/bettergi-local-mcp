import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from ask import Router,HERE
from client import Client
import local_tasks as tasks
from policy import Stop,Report


class Limits(unittest.TestCase):
    def test_other_directions(self):
        for direction,xy in (("up",(0,-8)),("down",(0,8)),("center",(0,0)),("step",(0,0))):
            self.assertEqual(tasks.live_command(dict(mode="pulse",scenario=direction),{}),(xy,None))
        with self.assertRaises(Stop):
            tasks.live_command(dict(mode="pulse",scenario="left"),{})

    def test_preflight_reasons(self):
        with patch.object(tasks,"trigger_state",return_value={"autoSkipConfig":True}), \
             patch.object(tasks,"probe",return_value=dict(gameWindow=None,inputAgeMs=0)), \
             patch.object(tasks.Smoke,"ensure",side_effect=Stop("bridge_missing")):
            d=tasks.LocalTask().run("camera",dict(mode="preflight"))
            self.assertEqual(d["issued"],0)
            self.assertEqual(d["evidence"][0]["blocking"],["bgi_conflict","game_not_foreground","window_or_idle_check","bridge_missing"])

    def test_distance_limits(self):
        from distance_ocr import choose
        for sample in [[("52/62",.99)],[("8m",.86)],[("物品28m",.95)],[("8m",.95),("9m",.99)]]:
            self.assertIsNone(choose(sample)["distanceM"])
        self.assertEqual(choose([("29米",.95)])["distanceM"],29)

    def test_stopped_by_triggers(self):
        with patch.object(tasks,"trigger_state",return_value={"autoEatConfig":True}):
            d=tasks.LocalTask().run("camera",dict(mode="calibrate",scenario="left"))
            self.assertEqual((d["error"],d["issued"]),("bgi_conflict",0))

    def test_unreadable_config(self):
        with patch.object(tasks,"trigger_state",return_value={"config":"unavailable"}):
            self.assertEqual(tasks.LocalTask().run("camera",dict(mode="turn"))["error"],"bgi_conflict")

    def test_preview(self):
        p=tasks.preview(-37.5,.25)
        self.assertEqual((p["fullPulses"],p["lastUnits"],p["direction"]),(9,6,"left"))
        self.assertFalse(p["dispatched"] or p["realCalibration"])
        for d in [0,-190,float("nan")]:
            with self.assertRaises(Stop):
                tasks.preview(d,1)

    def test_calibration(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("GUARD_TEST_TMP")) as d,patch.object(tasks,"STATE",Path(d)):
            fp={"hwnd":1,"size":[2560,1440,120]}
            for direction,sign in (("left",-1),("right",1)):
                a=dict(mode="turn",scenario=direction,degrees=sign*4)
                self.assertEqual(tasks.live_command(dict(a,mode="calibrate"),fp),((8*sign,0),None))
                with self.assertRaisesRegex(Stop,"calibration_needed"):
                    tasks.live_command(a,fp)
                p=tasks.calibration_file(direction)
                stamp=dict(direction=direction,degreesPerUnit=.5,fingerprint=fp,time=time.time())
                p.write_text(json.dumps(stamp))
                self.assertEqual(tasks.live_command(a,fp),((8*sign,0),4))
                with self.assertRaisesRegex(Stop,"calibration_stale"):
                    tasks.live_command(a,dict(fp,size=[1920,1080,96]))
                with self.assertRaisesRegex(Stop,"single_turn_limit"):
                    tasks.live_command(dict(a,degrees=10*sign),fp)
                p.write_text(json.dumps(dict(stamp,time=time.time()-601)))
                with self.assertRaisesRegex(Stop,"calibration_stale"):
                    tasks.live_command(a,fp)

    def test_key_receipt(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("GUARD_TEST_TMP")) as d,patch.object(tasks,"ROOT",Path(d)):
            (Path(d)/"BetterGI.exe").write_bytes(b"placeholder for JS tests")
            p=Path(d)/"User/JsScript/GuardedPulse/key-test.json"
            p.parent.mkdir(parents=True)
            stamp=int(time.time()*1000)-100
            a=dict(action="key_test",at=stamp,id=stamp-3000,downs=10,ups=10,duplicates=0,complete=True)
            p.write_text(json.dumps(a))
            self.assertEqual(tasks.keycheck(Report()),"ten_pairs_reported")
            for changes in [dict(ups=9),dict(complete=False),dict(action="left"),dict(duplicates=1),dict(at=111,id=100)]:
                p.write_text(json.dumps(dict(a,**changes)))
                with self.assertRaises(Stop):
                    tasks.keycheck(Report())


class Protocol(unittest.TestCase):
    @unittest.skipUnless((tasks.ROOT/"Assets/Model/PaddleOCR/Det/V4/PP-OCRv4_mobile_det_infer/slim.onnx").exists(),"requires OCR")
    def test_distance(self):
        with Client(local=True) as c:
            r=c.wait(c.call("observe",source="distance"))
            self.assertEqual(r["outcome"],"distance_verified_fixture")
            self.assertTrue(r["simulated"])
            self.assertEqual(r["issued"],0)
            self.assertEqual(r["evidence"][-2]["distanceM"],123)

    def test_isolation(self):
        with Client() as a,Client(local=True) as b:
            self.assertEqual(len(a.tools),4)
            self.assertEqual(len(b.tools),8)
            self.assertTrue(all(k.startswith("bgi_guard_") for k in b.tools))
            self.assertNotIn("bgi_guard_smoke",b.tools)
            self.assertTrue(set(a.tools)<=set(b.tools))
            self.assertEqual(b.info["serverInfo"]["version"],"0.2.0")

    def test_limit_rejections(self):
        with Client(local=True) as c:
            for args in [dict(mode="turn",degrees=11),dict(mode="turn",degrees=3,previewScale=.3),
                        dict(mode="calibrate",direction="up"),dict(mode="preview",degrees=0),
                        dict(mode="preview",degrees=1,script="go"),dict(mode="turn",direction="right"),
                        dict(mode="pulse",direction="right"),dict(mode="pulse",direction="step",degrees=3),
                        dict(mode="preflight",direction="left")]:
                self.assertEqual(c.call("camera",**args)["status"],"rejected")
            self.assertEqual(c.call("mission",kind="archon",minutes=181)["status"],"rejected")
            self.assertEqual(c.call("observe",source="desktop")["status"],"rejected")

    def test_quest_scope(self):
        with Client(local=True) as c:
            for k in ("world","archon","story"):
                d=c.wait(c.call("mission",kind=k))
                self.assertEqual((d["error"],d["issued"]),("story_execution_disabled",0))
                self.assertFalse(d["evidence"][1]["liveStarted"])

    def test_preview_rpc(self):
        with Client(local=True) as c:
            d=c.wait(c.call("camera",mode="preview",degrees=37.5,previewScale=.25))
            self.assertTrue(d["simulated"] and d["readOnly"])
            self.assertEqual((d["issued"],d["outcome"]),(0,"preview_only"))
            self.assertEqual(d["evidence"][0]["direction"],"right")

    def test_cancel_local(self):
        with Client(local=True) as c:
            j=c.call("start",scenario="watch",paceMs=800)
            self.assertEqual(c.call("camera",mode="preview",degrees=12)["error"],"busy")
            time.sleep(.75)
            d=c.call("cancel",jobId=j["jobId"])
            self.assertTrue(d["cancellation"]["confirmed"])
            self.assertFalse(d["running"] or d["held"])

    @unittest.skipUnless((tasks.ROOT/"Assets/Model/World/bgi_world.onnx").exists(),"requires BGI world model")
    def test_world_fixture(self):
        with Client(local=True) as c:
            d=c.wait(c.call("observe",source="fixture"))
            self.assertEqual((d["outcome"],d["issued"]),("inspected",0))
            onnx=next(e for e in d["evidence"] if e["event"]=="onnx")
            self.assertEqual(len(onnx["classes"]),7)


@unittest.skipUnless((HERE/"models/model_quantized.onnx").exists(),"requires BGE")
class Language(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r=Router()

    def test_ask(self):
        for q,intent in [("检查原神窗口和焦点","probe"),("准备世界任务","mission"),("实机转镜前检查","preflight"),
                        ("检查按键宏接收结果","keycheck"),("识别示例图","fixture"),("测试任务距离识别","distance"),
                        ("查看当前游戏画面","game"),("离线模拟卡墙","wall"),("测试取消离线回放","watch")]:
            self.assertEqual(self.r.route(q)["intent"],intent)

    def test_degrees(self):
        for q,d in [("向右转15度",15),("试算向左转37.5度",-37.5)]:
            self.assertEqual(self.r.route(q)["arguments"],dict(mode="preview",degrees=d))

    def test_denied(self):
        for q in ["讲个笑话","把镜头向右转","用原石充值","向右转200度","抽卡然后向左转10度","别查看当前游戏画面"]:
            with self.assertRaises(Stop):
                self.r.route(q)

    def test_mcp(self):
        with Client(local=True) as c:
            d=self.r.run(c,"试算向左转37.5度")
            self.assertEqual(d["result"]["outcome"],"preview_only")
            self.assertEqual(d["result"]["issued"],0)

    def test_panel_hidden(self):
        import tkinter as tk
        from panel import Panel
        root=tk.Tk()
        root.withdraw()
        app=Panel(root,local=True)
        try:
            app.text.set("试算向左转37.5度")
            app.askbtn.invoke()
            until=time.monotonic()+12
            while (app.busy or app.active) and time.monotonic()<until:
                root.update()
                time.sleep(.02)
            self.assertEqual(app.last["outcome"],"preview_only")
            self.assertEqual(app.last["issued"],0)
            self.assertEqual(app.plan["arguments"]["degrees"],-37.5)
        finally:
            app.close()


if __name__=="__main__":
    unittest.main()
