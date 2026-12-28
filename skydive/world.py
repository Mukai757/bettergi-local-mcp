"""本地复用 BGI 的世界目标模型。只输出候选，不传出像素、不发输入。"""
import ast
import hashlib
import struct
import time

import cv2 as cv
import numpy as np
from desktop import ROOT,probe
from policy import BASE,Stop
from vision import inspect,read


def open_model(path,sha):
    import onnxruntime as rt
    if not path.is_file():
        raise Stop("missing_model")
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=sha:
        raise Stop("unverified_model")
    opt=rt.SessionOptions()
    opt.intra_op_num_threads=3
    opt.inter_op_num_threads=1
    return rt.InferenceSession(data,sess_options=opt,providers=["CPUExecutionProvider"])


def frame(source):
    if source=="fixture":
        return read(BASE/"frames/idle.png"),{"simulated":True}
    if source=="distance":
        return read(BASE/"frames/track_123.png"),{"simulated":True}
    if source=="inbox":
        p=BASE/"inbox/001.png"
        if not p.is_file():
            raise Stop("no_001_png")
        if p.is_symlink() or p.parent.is_symlink() or p.parent.is_junction() or p.stat().st_nlink!=1 or p.stat().st_size>12*1024**2:
            raise Stop("file_rejected")
        with p.open("rb") as f:
            head=f.read(24)
        if len(head)!=24 or head[:8]!=b"\x89PNG\r\n\x1a\n" or head[12:16]!=b"IHDR":
            raise Stop("invalid_png")
        width,height=struct.unpack(">II",head[16:])
        if width*9!=height*16 or not 320<=width<=3840:
            raise Stop("unsupported_size")
        return read(p),{"simulated":False,"origin":"inbox"}
    if source!="game":
        raise Stop("unknown_source")
    from PIL import ImageGrab
    before=probe()
    g=before["gameWindow"]
    if not g or not g["responsive"] or g["minimized"] or not g["is169"] or not 320<=g["clientWidth"]<=5120:
        raise Stop("game_window_unavailable")
    # 只请求指定窗口，不进行桌面兜底。窗口黑帧或遮挡均不让模型继续推断。
    try:
        with ImageGrab.grab(window=g["hwnd"]) as im:
            if im.size!=(g["clientWidth"],g["clientHeight"]):
                raise Stop("capture_geometry")
            a=cv.cvtColor(np.asarray(im),cv.COLOR_RGB2BGR)
    except OSError as ex:
        raise Stop("capture_unavailable") from ex
    after=probe()
    if after["gameWindow"]!=g or before["pids"]["game"]!=after["pids"]["game"]:
        raise Stop("window_changed")
    a[int(len(a)*.94):]=0
    return a,dict(simulated=False,foreground=g["foreground"],origin="game_window",frameAgeMs=None)


def detect_world(img):
    model=ROOT/"Assets/Model/World/bgi_world.onnx"
    net=open_model(model,"7c0add59558ea38f3dc882e7ad924840e2705382372738c5048e5f145b3aca4a")
    names=ast.literal_eval(net.get_modelmeta().custom_metadata_map["names"])
    width,height=img.shape[1],img.shape[0]
    ratio=min(1280/width,1280/height)
    w,h=round(width*ratio),round(height*ratio)
    x0,y0=(1280-w)//2,(1280-h)//2
    canvas=np.full((1280,1280,3),114,np.uint8)
    canvas[y0:y0+h,x0:x0+w]=cv.resize(img,(w,h))
    blob=cv.dnn.blobFromImage(canvas,1/255.,swapRB=True)
    start=time.perf_counter()
    output=net.run(None,{"images":blob})[0][0].T
    latency=round(1000*(time.perf_counter()-start),1)
    if output.shape!=(33600,11) or not np.isfinite(output).all():
        raise Stop("invalid_prediction")
    candidates=[]
    for k,label in names.items():
        rows=output[output[:,4+k]>=.45]
        if not len(rows):
            continue
        boxes=rows[:,:4].copy()
        boxes[:,:2]-=boxes[:,2:]/2
        ids=cv.dnn.NMSBoxes(boxes.tolist(),rows[:,4+k].tolist(),.45,.45)
        for i in np.asarray(ids).flatten()[:12]:
            x,y,bw,bh=boxes[i]
            left,top=max(0.,(x-x0)/ratio),max(0.,(y-y0)/ratio)
            right,bottom=min(width,(x+bw-x0)/ratio),min(height,(y+bh-y0)/ratio)
            if right>left and bottom>top:
                candidates.append(dict(label=label,score=round(float(rows[i,4+k]),3),
                    xyxy=[int(n) for n in (left,top,right,bottom)]))
    return dict(model="BGI/bgi_world.onnx",provider="CPU",inferenceMs=latency,classes=list(names.values()),
                candidates=sorted(candidates,key=lambda it:-it["score"])[:20])


def observe(report,source):
    report.data.update(readOnly=True,simulated=source in ("fixture","distance"),origin=source)
    img,meta=frame(source)
    report.data.update(meta)
    report.check()
    stats=inspect(img)
    report.note("capture",size=list(img.shape[1::-1]),black=stats["black"],hud=stats["modeCandidate"],
                hudScore=stats["templateScores"].get("hud"),saved=False)
    if stats["black"]:
        raise Stop("black_or_loading")
    if source=="game" and stats["templateScores"].get("hud",0)<.90:
        raise Stop("hud_unconfirmed")
    report.check()
    report.note("visual_candidates",**stats)
    try:
        from distance_ocr import distance
        report.note("track",**distance(img,report.check))
    except (ImportError,OSError) as ex:
        report.note("track",distanceM=None,status="unavailable",reason=type(ex).__name__)
    except Stop as ex:
        if str(ex) not in ("missing_model","unverified_model","unverified_dictionary","noisy_tracking_area"):
            raise
        report.note("track",distanceM=None,status="unavailable",reason=str(ex))
    report.check()
    if source=="distance":
        event=report.data["evidence"][-1]
        if event.get("distanceM")!=123:
            raise Stop("ocr_check_failed")
        report.data["confidence"]=event["minCharScore"]
        return "distance_verified_fixture"
    detected=detect_world(img)
    report.check()
    report.note("onnx",**detected)
    report.data["confidence"]=max((d["score"] for d in detected["candidates"]),default=0)
    return "inspected"
