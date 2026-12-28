"""重建几何测试图和时间线。没有任何游戏截图、图标或用户数据。"""
import json
from pathlib import Path
import cv2 as cv
import numpy as np

HERE=Path(__file__).parent
OUT=HERE/"frames"
OUT.mkdir(exist_ok=True)
track=np.full((1080,1920,3),35,np.uint8)
cv.putText(track,"123m",(68,292),cv.FONT_HERSHEY_SIMPLEX,.85,(45,208,255),2,cv.LINE_AA)
(OUT/"track_123.png").write_bytes(cv.imencode(".png",track)[1].tobytes())
rng=np.random.default_rng(904)
background=np.full((360,640,3), (103,85,75),np.uint8)
for x,y,r,b in rng.integers([0,0,1,55],[640,360,6,185],size=(1100,4)):
    cv.circle(background,(int(x),int(y)),int(r),(int(b),int(b),int(b)),-1)


def picture(name,dx=0,dy=0,bend=0,gap=False,bars=(),black=False):
    im=np.roll(background,(dy,dx),(0,1))
    cv.fillPoly(im,[np.array([[52,49],[60,49],[56,34]])],(248,245,15))
    cv.polylines(im,[np.array([[320,327],[320,267],[320+bend,190],[320+bend,107]])],False,(25,218,255),5)
    cv.polylines(im,[np.array([[371,69],[381,80],[371,91],[361,80]])],True,(25,218,255),2)
    if gap:
        cv.rectangle(im,(250,170),(355,260),(70,70,80),-1)
    for x,y,p,red in bars:
        im[y:y+5,x:x+80]=20
        im[y:y+5,x:x+int(80*p)]=(25,25,240) if red else (40,215,40)
    if black:
        im[:]=0
    (OUT/(name+".png")).write_bytes(cv.imencode(".png",im)[1].tobytes())


for name,dx,dy in [("idle",0,0),("right",-8,0),("left",8,0),("up",0,7),("down",0,-7),
                   ("forward",0,3),("far",0,6)]:
    picture(name,dx,dy)
picture("turn",bend=70)
picture("gap",gap=True)
picture("black",black=True)
picture("low",bars=[(280,325,.2,False)])
picture("board",bars=[(315,190,.25,False),(190,156,.75,False),
                      (256,130,.8,True),(364,150,.85,True),(332,220,.9,True)])

cases={}
def case(key,events,expected,**init):
    cases[key]=dict(frames=events,expected=expected,**init)


def f(image="idle",mode="walk",**rest):
    return dict(image=image,mode=mode,**rest)


def walk(image="idle",n=10,**params):
    return f(image,**dict(dict(ocr=[str(n)+"m"],level="street",road=True,safe=True),**params))


for d in ("left","right","up","down","center"):
    end="left" if d=="center" else d
    case("camera_"+d,[f(yaw=10),f(end,yaw={"center":270,"left":2,"right":18}.get(d,10))],
         "effect_observed",camera=d)
case("no_effect",[f(yaw=0),f(yaw=0)],"no_visual_effect",camera="right")
case("wrong_way",[f(yaw=0),f("left",yaw=352)],"wrong_direction",camera="right")
case("bad_angle",[f(yaw=0),f("left",yaw=-8)],"yaw_missing",camera="right")
case("calibration",[f(yaw=358),f("right",yaw=6)],"calibrated",camera="right",calibrate=True)
case("normal",[walk(),walk("forward",9),walk("far",8,arrived=True)],"waypoint_only")
case("bend",[walk("turn",yaw=10),walk("right",yaw=18),walk("forward",8,arrived=True)],"waypoint_only")
case("occluded",[walk("gap"),walk("gap")],"route_lost")
case("blink",[walk("gap"),walk(),walk("forward",9,arrived=True)],"waypoint_only")
case("pillar",[walk() for _ in range(4)],"stuck")
case("recovery",[walk(),walk(),walk(),walk(clearSide="left"),walk("left",9,arrived=True)],"waypoint_only")
case("slow",[walk(slow=True) for _ in range(4)],"slow_uncertain")
case("hidden_door",[walk(door="hidden")],"unverified_exit")
case("auto_door",[walk(door="closed"),walk(door="open"),walk("forward",9,arrived=True)],"waypoint_only")
case("stairs",[walk(level="upper",nextLevel="lower")],"level_change")
case("anchor",[f(mode="map",floor="street",anchors=[["underground",3],["street",18]])],"anchor_candidate")
case("wrong_floor",[f(mode="map",floor="street",anchors=[["underground",3]])],"no_matching_floor")
case("drop",[walk(),f(mode="fall")],"fall")
case("climb",[walk(),f(mode="climb")],"climb")
case("danger",[walk(safe=False)],"terrain")
case("uncalibrated",[walk()],"calibration_needed",calibrated=False)
case("no_heading",[walk("black")],"black_or_loading")
case("frozen",[walk(),walk("forward",9,frameAge=950)],"stale_frame")
case("focus",[walk(during="focus_lost"),walk()],"focus_lost")
case("user",[walk(during="user")],"user")
case("bgi",[walk(during="bgi")],"bgi")
case("nack",[walk(ack="nack")],"nack")
case("delayed",[walk(ackMs=2500)],"late_ack")
case("uncertain",[walk(ack="missing")],"ack_missing")
case("exception",[walk(during="exception")],"exception")
case("interrupt",[walk(holdMs=180),walk("forward",9),walk("far",8)],"budget_end")
case("loading",[f("black","unknown") for _ in range(4)],"black_or_loading")
case("cutscene",[f(mode="cutscene",elapsed=i) for i in (0,10,30,45)],"scene_timeout")
case("special",[f(mode="special",elapsed=i) for i in (0,2,6)],"special_timeout")
case("watch",[f(mode="dialogue",elapsed=i) for i in range(15)],"budget_end")
for mode in ("hidden_hud","interact","option","qte","aim","flight","menu","unknown","dead","pause"):
    case(mode,[f(mode=mode)],mode)
case("low_hp",[f("low","combat",target=True,cd=0)],"low_hp")
case("cooldown",[f(mode="combat",target=True,hp=.7,cd=3)],"cooldown")
case("combat_lag",[f(mode="combat",target=True,hp=.7,cd=0,latency=950)],"input_lag")
case("combat",[f(mode="combat",target=True,hp=.8,cd=0,t=ms) for ms in (0,90,340)],"budget_end")
case("dead_food",[f(mode="combat",hp=0,food=True,full=True)],"dead")
case("board",[f("board","board",ocr=["52/62"])],"surrounded")
case("escort_loss",[f("board","board",ocr=["52/62","护送失败"])],"escort_failed")
case("turret",[f(mode="turret",latency=1500,charge=.4,wave=2)],"input_lag")
case("charge",[f(mode="turret",latency=30,charge=.9,wave=2)],"turret_manual")
for name,s in [("chapter_open","章节开启"),("battle","战斗胜利"),("subtask","任务完成"),("act","本幕完成")]:
    case(name,[f(mode="settlement",ocr=[s])],name)
case("ambiguous",[f(mode="settlement",ocr=["战斗胜利","任务完成"])],"unverified_stage")
(HERE/"cases.json").write_text("{\n"+",\n".join("  "+json.dumps(k)+": "+json.dumps(v,ensure_ascii=False)
    for k,v in cases.items())+"\n}\n",encoding="utf-8",newline="\n")
print(len(cases),"simulated timelines")
