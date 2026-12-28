"""本地中文意图检索。仅能检查、试算、运行离线回放。无云端兜底。"""
import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata

import numpy as np
from client import Client,HERE
from policy import Stop
from world import open_model

MODEL="Xenova/bge-small-zh-v1.5"
REV="75c43b069aac4d136ba6bc1122f995fedcfd2781"
FILES={"vocab.txt":"45bbac6b341c319adc98a532532882e91a9cefc0329aa57bac9ae761c27b291c",
       "onnx/model_quantized.onnx":"15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc"}
EXAMPLES={
    "probe":["检查原神窗口和焦点","看看游戏有没有在前台","诊断屏幕缩放和连接状态","检查本机环境"],
    "preflight":["实机转镜前检查","检查能否控制镜头","查看输入冲突","能否开始转镜测试"],
    "keycheck":["检查按键宏接收结果","键盘有没有丢键","查看快捷键回执","检查按键测试"],
    "camera":["向左转三十度","镜头往右转动十度","试算视角角度","预览向左转十度"],
    "mission":["检查魔神任务","准备世界任务","传说任务开始前检查","能否自动跑剧情任务"],
    "fixture":["用视觉模型检测测试图片","识别示例图","分析合成画面","离线测试视觉模型"],
    "distance":["测试任务距离识别","读出示例图的米数","离线识别任务距离"],
    "game":["只读识别原神画面","查看当前游戏画面","只看游戏窗口图像"],
    "watch":["测试取消离线回放","测试紧急停止","演练暂停和取消"],
    "wall":["离线模拟卡墙","回放柱子卡住的情况","模拟避障卡墙"],
}


class Router:
    def __init__(self,path=HERE/"models"):
        v=path/"vocab.txt"
        if not v.is_file():
            raise Stop("missing_vocab")
        data=v.read_bytes()
        if hashlib.sha256(data).hexdigest()!=FILES["vocab.txt"]:
            raise Stop("unverified_vocab")
        self.words={s:i for i,s in enumerate(data.decode().split("\n"))}
        self.net=open_model(path/"model_quantized.onnx",FILES["onnx/model_quantized.onnx"])
        self.keys=[k for k,phrases in EXAMPLES.items() for _ in phrases]
        self.corpus=self.encode([s for phrases in EXAMPLES.values() for s in phrases])

    def encode(self,texts):
        # 面向短中文指令，数字统一替换。无需下载 tokenizer 代码。
        ids=[[101]+[self.words.get(c,100) for c in re.sub(r"\d+(?:\.\d+)?","十",s) if not c.isspace()]+[102] for s in texts]
        tokens=np.zeros((len(ids),max(map(len,ids))),dtype=np.int64)
        for idx,row in enumerate(ids):
            tokens[idx,:len(row)]=row
        v=self.net.run(["last_hidden_state"],dict(input_ids=tokens,attention_mask=(tokens!=0).astype(np.int64),
                          token_type_ids=np.zeros_like(tokens)))[0][:,0].astype(np.float32)
        return v/np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-8)

    def route(self,text):
        s=unicodedata.normalize("NFKC",text).strip()
        if not 2<=len(s)<=60 or re.search(r"不要|不许|禁止|(?<!识)别|充值|抽卡|抽取|原石|树脂|装备|消费|购买|账号|分解|吃药|食物|祈愿|传送|然后|再去|接着|[;，,。\n]",s):
            raise Stop("unsafe_or_compound")
        start=time.perf_counter()
        scores=self.corpus@self.encode([s])[0]
        ranking=sorted(((max(float(x) for i,x in enumerate(scores) if self.keys[i]==k),k)
                       for k in EXAMPLES),reverse=True)
        score,intent=ranking[0]
        gap=score-ranking[1][0]
        if not np.isfinite(score) or score<.60 or gap<.025:
            raise Stop("unclear_intent")
        args={}
        tool=intent
        if intent=="preflight":
            tool,args="camera",dict(mode="preflight")
        elif intent=="camera":
            match=re.fullmatch(r"(?:请|帮我|预览|试算|镜头|视角|把镜头|向|往|\s)*(左|右)\s*(?:转动?|旋转|偏转|移动)?\s*(\d{1,3}(?:\.\d{1,2})?)\s*(?:度|°)",s)
            if not match or not 0<float(match[2])<=180:
                raise Stop("need_signed_angle")
            args=dict(mode="preview",degrees=float(match[2])*(1 if match[1]=="右" else -1))
        elif intent=="mission":
            tags=[k for tag,k in [("魔神","archon"),("世界","world"),("传说","story")] if tag in s]
            if len(tags)!=1:
                raise Stop("need_quest_kind")
            args=dict(kind=tags[0])
        elif intent in ("game","fixture","distance"):
            if intent=="game" and not re.search(r"(游戏|原神)(窗口)?(画面|图像|截图)",s):
                raise Stop("need_explicit_game_image")
            tool,args="observe",dict(source=intent)
        elif intent in ("watch","wall"):
            tool,args="start",dict(scenario="pillar" if intent=="wall" else "watch",
                                   paceMs=850 if intent=="watch" else 45,timeoutMs=15000)
        return dict(model=MODEL,localOnly=True,intent=intent,cosine=round(score,4),margin=round(gap,4),
                    queryMs=round((time.perf_counter()-start)*1000,2),tool=tool,arguments=args)

    def run(self,c,text):
        plan=self.route(text)
        if "bgi_guard_"+plan["tool"] not in c.tools:
            raise Stop("tool_unavailable")
        j=c.call(plan["tool"],**plan["arguments"])
        if plan["intent"]=="watch" and j["running"]:
            time.sleep(.85)
            j=c.call("cancel",jobId=j["jobId"])
        return dict(route=plan,result=c.wait(j))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("text",nargs="+",help="可传入多个带引号的独立短句")
    args=ap.parse_args()
    rc=0
    try:
        router=Router()
        with Client(local=True) as c:
            for s in args.text:
                try:
                    result=router.run(c,s)
                    if result["result"]["error"]:
                        rc=2
                    print(json.dumps(result,ensure_ascii=False),flush=True)
                except Stop as ex:
                    print(json.dumps(dict(status="rejected",error=str(ex),dispatched=False)))
                    rc=2
    except (OSError,Stop,RuntimeError) as ex:
        print(json.dumps(dict(status="failed",error=str(ex))))
        rc=2
    return rc


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
