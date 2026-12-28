"""复用已安装的 BGI PaddleOCR v4，限任务跟踪区域。只保留距离候选。"""
import hashlib
import re
import time
import cv2 as cv
import numpy as np

from desktop import ROOT
from policy import Stop
from world import open_model

OCR=ROOT/"Assets/Model/PaddleOCR"
DET=OCR/"Det/V4/PP-OCRv4_mobile_det_infer"
REC=OCR/"Rec/V4/PP-OCRv4_mobile_rec_infer"
DET_HASH="c0f2e256776e81d9e38f49e7cc2a37864a326ee8097e84adf30a8e0ebcc0b24b"
REC_HASH="df79157f86aa181ee0daa43364203cfc892f98e2a1b425614a1c98e0b96d7393"
DICT_HASH="018c94645678dc492754754291705c4999f35c6e5be854a42b4f918fefd06ab4"


def regions(img):
    det=open_model(DET/"slim.onnx",DET_HASH)
    a=cv.resize(img,(640,224)).astype(np.float32)/255
    a=(a-np.float32([.485,.456,.406]))/np.float32([.229,.224,.225])
    pred=det.run(None,{"x":a.transpose(2,0,1)[None]})[0][0,0]
    if pred.shape!=(224,640) or not np.isfinite(pred).all():
        raise Stop("invalid_text_map")
    parts=cv.findContours((pred>.3).astype(np.uint8),cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]
    boxes=[]
    for c in parts:
        x,y,w,h=cv.boundingRect(c)
        mask=np.zeros(pred.shape,np.uint8)
        cv.drawContours(mask,[c],-1,1,-1)
        if w<8 or h<6 or w/h>12 or cv.mean(pred,mask=mask)[0]<.60:
            continue
        pad=round(.64*h)
        boxes.append((max(0,x-pad),max(0,y-pad),min(640,x+w+pad),min(224,y+h+pad)))
    if len(boxes)>8:
        raise Stop("noisy_tracking_area")
    return [cv.resize(img,(640,224))[t:b,l:r] for l,t,r,b in boxes]


def choose(results):
    hits=[]
    for s,score in results:
        m=re.fullmatch(r"([0-9]{1,4})\s*(?:米|[mM])",s.strip())
        if m:
            hits.append((int(m[1]),score))
    value=hits[0] if len(hits)==1 and hits[0][1]>=.90 else (None,0)
    return {"distanceM":value[0],"minCharScore":round(value[1],4),"matches":len(hits),
            "status":"candidate" if value[0] is not None else "unknown"}


def recognize(crops,check):
    import yaml
    raw=(REC/"inference.yml").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=DICT_HASH:
        raise Stop("unverified_dictionary")
    alphabet=[""]+yaml.safe_load(raw.decode())["PostProcess"]["character_dict"]+[" "]
    net=open_model(REC/"slim.onnx",REC_HASH)
    for img in crops:
        check()
        w=max(16,min(640,round(48*img.shape[1]/img.shape[0])))
        x=np.zeros((1,3,48,max(w,320)),dtype=np.float32)
        x[0,:,:,:w]=cv.resize(img,(w,48)).transpose(2,0,1).astype(np.float32)/127.5-1
        pred=net.run(None,{"x":x})[0][0]
        if pred.shape[-1]!=len(alphabet) or not np.isfinite(pred).all():
            raise Stop("invalid_text_logits")
        labels=pred.argmax(axis=1)
        indices=[i for i,n in enumerate(labels) if n and (not i or n!=labels[i-1])]
        if indices:
            yield "".join(alphabet[labels[i]] for i in indices),float(min(pred[i,labels[i]] for i in indices))


def distance(frame,check=lambda:None):
    start=time.perf_counter()
    check()
    # AutoTrackTask 的左上任务区域，在统一到 1080p 后留出边距。
    roi=cv.resize(frame,(1920,1080))[192:332,:400]
    crops=regions(roi)
    check()
    out=choose(recognize(crops,check)) if crops else choose([])
    return dict(out,model="BGI/PaddleOCRv4",lines=len(crops),elapsedOcrMs=round((time.perf_counter()-start)*1000,1))
