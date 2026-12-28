"""本地候选检测，适用于截图或解码后的视频帧。几何启发式不能解锁真实输入。"""
from functools import lru_cache
from pathlib import Path
import json
import math
import re
import sys

import cv2 as cv
import numpy as np
from desktop import ROOT

cv.setNumThreads(1)
COMMON = "Common/Element"
TEMPLATES = {
    "hud": (COMMON, "paimon_menu", (0, 0, 240, 170)),
    "space": (COMMON, "key_space", (1250, 670, 1920, 1080)),
    "x": (COMMON, "key_x", (1250, 670, 1920, 1080)),
    "dialogue": ("AutoSkip", "chat_history", (0, 0, 1920, 240)),
    "option": ("AutoSkip", "icon_option", (800, 180, 1850, 990)),
    "interact": ("AutoPick", "F", (850, 280, 1530, 970)),
}


def read(path):
    raw = np.fromfile(path, dtype=np.uint8)
    frame = cv.imdecode(raw, cv.IMREAD_COLOR) if raw.size else None
    if frame is None or min(frame.shape[:2]) < 90:
        raise ValueError("invalid_frame")
    return frame


@lru_cache(None)
def template(name):
    area, stem, _ = TEMPLATES[name]
    file = ROOT / "GameTask" / area / "Assets/1920x1080" / (stem + ".png")
    if not file.is_file():
        return None
    return cv.imdecode(np.fromfile(file, np.uint8), cv.IMREAD_GRAYSCALE)


def hud(frame):
    gray = cv.cvtColor(cv.resize(frame, (1920, 1080)), cv.COLOR_BGR2GRAY)
    scores, missing = {}, []
    for key, (_, _, (x, y, r, b)) in TEMPLATES.items():
        needle = template(key)
        if needle is None:
            missing.append(key)
            continue
        score = cv.minMaxLoc(cv.matchTemplate(gray[y:b, x:r], needle, cv.TM_CCOEFF_NORMED))[1]
        scores[key] = round(score, 4)
    hits = {k for k, v in scores.items() if v >= 0.90}
    if "space" in hits:
        mode = "climb" if "x" in hits else "flight"
    else:
        mode = next((m for m in ("option", "dialogue", "interact", "hud") if m in hits), "unknown")
    return {"modeCandidate": mode, "templateScores": scores, "missing": missing}


def displacement(a, b):
    """以背景块的双向一致性估计画面平移，排除 HUD 与中央人物。单位为 640 宽像素。"""
    def gray(x):
        return cv.cvtColor(cv.resize(x, (640, 360)), cv.COLOR_BGR2GRAY).astype(np.float32)
    a, b = gray(a), gray(b)
    shifts = []
    for lo in (55, 385):
        for top in (85, 182):
            roi = np.s_[top:top+96, lo:lo+200]
            if min(a[roi].std(), b[roi].std()) < 7:
                continue
            (x, y), score = cv.phaseCorrelate(a[roi], b[roi], cv.createHanningWindow((200,96), cv.CV_32F))
            if score > .36 and math.hypot(x,y) < 40:
                shifts.append((x, y, min(score,1)))
    if len(shifts) < 3:
        return dict(dx=None, dy=None, confidence=0)
    mx, my = np.median(shifts, axis=0)[:2]
    valid = [s for s in shifts if math.hypot(s[0]-mx,s[1]-my)<2.5]
    return dict(dx=round(float(mx),2), dy=round(float(my),2),
                confidence=round(sum(s[2] for s in valid)/4,3))


def yellow(frame):
    """从脚边向上找连续窄色带。遮挡不外推，孤立菱形只作目标候选。"""
    small = cv.resize(frame, (640,360))
    mask = cv.inRange(cv.cvtColor(small, cv.COLOR_BGR2HSV), (17,125,175),(36,255,255))
    points, candidates = [], []
    prev = 320
    for y in range(310, 107, -20):
        xs = np.flatnonzero(mask[y-3:y+4].max(axis=0))
        runs = [r for r in np.split(xs,np.where(np.diff(xs)>3)[0]+1) if 2<=len(r)<=38]
        good = [round(float(np.mean(r))) for r in runs if abs(float(np.mean(r))-prev)<=42]
        if len(good) != 1:
            break
        prev = good[0]
        points.append([prev,y])
    contours = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]
    for c in contours:
        x,y,w,h = cv.boundingRect(c)
        if 8<=w<=38 and 8<=h<=38 and .65<w/h<1.4 and .29<cv.contourArea(c)/(h*w)<.72:
            candidates.append([x+w//2,y+h//2])
    target = candidates[0] if len(candidates)==1 else None
    return {"line":points, "bend":points[min(5,len(points)-1)][0]-320 if len(points)>=5 else None,
            "coverage":round(len(points)/11,2), "marker":target}


def bars(frame):
    """找带暗色底槽的红绿横条。阵营、单位身份仍需独立证据。"""
    a = cv.resize(frame,(640,360))
    h,s,v = cv.split(cv.cvtColor(a,cv.COLOR_BGR2HSV))
    out = []
    for label, hue in [("green",(h>38)&(h<88)),("red",(h<10)|(h>170))]:
        mask = ((s>110)&(v>125)&hue).astype("uint8")
        for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,b = cv.boundingRect(c)
            if not (2<=b<=10 and w>=3 and w<191 and w>=b and cv.contourArea(c)>.45*w*b):
                continue
            end=x+w
            while end<min(x+195,640) and v[y+b//2,end]<52:
                end+=1
            if 30<=end-x<=190:
                out.append(dict(color=label,x=x,y=y,hp=round(w/(end-x),2)))
    return sorted(out,key=lambda obj:(obj["y"],obj["x"]))[:20]


def heading(frame):
    """高饱和青色三角指示器候选，角度以向右为零，顺时针为正。"""
    m = cv.resize(frame,(640,360))[:82,:110]
    mask = cv.inRange(cv.cvtColor(m,cv.COLOR_BGR2HSV),(80,125,170),(104,255,255))
    angles=[]
    for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
        if not 20<cv.contourArea(c)<250:
            continue
        p=cv.approxPolyDP(c,0.07*cv.arcLength(c,True),True).reshape(-1,2)
        if len(p)!=3:
            continue
        center=p.mean(axis=0)
        radii=np.linalg.norm(p-center,axis=1)
        if max(radii)<1.18*sorted(radii)[1]:
            continue
        dx,dy=p[np.argmax(radii)]-center
        angles.append(round(math.degrees(math.atan2(dy,dx))%360,1))
    return angles[0] if len(angles)==1 else None


def parse_ocr(lines):
    """只接受目标区域内显式字样。调用方负责提供裁剪区域和识别置信度。"""
    text=" ".join(lines)
    distance=re.findall(r"(?<![\d/])(\d{1,4})\s*(?:米|m\b)",text)
    progress=re.findall(r"(?<!\d)(\d{1,3})\s*/\s*(\d{1,3})(?!\d)",text)
    stage = {"战斗胜利":"battle","任务完成":"subtask","章节开启":"chapter_open",
             "本幕完成":"act","护送失败":"escort_failed"}
    found = [v for k,v in stage.items() if k in text]
    layer = [s for s in ["地下","上层","下层","地面"] if s in text]
    return dict(distance=int(distance[0]) if len(distance)==1 else None,
                progress=list(map(int,progress[0])) if len(progress)==1 else None,
                stage=found[0] if len(found)==1 else None,layer=layer[0] if len(layer)==1 else None)


def inspect(frame, previous=None, match=True):
    gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
    data=dict(black=bool(np.percentile(gray,99)<12), heading=heading(frame),
              path=yellow(frame),bars=bars(frame))
    if previous is not None:
        data["flow"]=displacement(previous,frame)
    if match:
        data.update(hud(frame))
    return data


if __name__ == "__main__":
    previous=None
    for path in sys.argv[1:]:
        current=read(Path(path))
        print(json.dumps(inspect(current,previous),ensure_ascii=False))
        previous=current
