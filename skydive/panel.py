"""Skydive 可点击入口。按钮只调用隔离配置的 stdio 工具。"""
from client import Client
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk

BG="#eef3f6"
INK="#112b3c"
MUTED="#536777"
TEAL="#00675e"
FONT="Microsoft YaHei UI"
STATES={"sampled":"诊断完成","idle":"已连接","starting":"正在启动","running":"回放中",
        "stopping":"正在取消","cancelled":"已取消","completed":"回放完成","failed":"运行失败",
        "rejected":"请求被拒绝","stopped":"已安全停止","uncertain":"待核对"}


class Panel:
    def __init__(self,root,local=False):
        self.root=root
        self.client=Client(local=local)
        self.router=None
        self.plan=None
        self.local=local
        self.inbox=queue.Queue()
        self.active=None
        self.busy=False
        self.closed=False
        self.last={}
        root.title("本地 AI · BetterGI MCP" if local else "Skydive · BGI 离线控制台")
        root.configure(bg=BG)
        root.minsize(770,510)
        root.geometry("890x675" if local else "870x610")
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.bind("<Escape>",lambda _:self.cancel())
        style=ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",padding=7,fieldbackground="white",bordercolor="#bdced5")
        head=tk.Frame(root,bg=INK,padx=24,pady=17)
        head.pack(fill="x")
        self.label(head,"本地 AI   /   BetterGI" if local else "Skydive   /   BGI",16,"white",True).pack(side="left")
        self.label(head,"面板只读与回放   ·   游戏输入关闭",11,"#86e1cc",True).pack(side="right")
        main=tk.Frame(root,bg=BG,padx=23,pady=14)
        main.pack(fill="both",expand=True)
        row=tk.Frame(main,bg=BG)
        row.pack(fill="x")
        self.state=self.label(row,"已连接",16,TEAL,True)
        self.state.pack(side="left")
        self.label(row,"MCP  stdio    /    "+str(len(self.client.tools))+" 个工具",10,MUTED).pack(side="right")
        self.detail=self.label(main,"inbox 只分析指定目录的 PNG。其余场景使用合成画面。",10,MUTED)
        self.detail.pack(anchor="w",pady=(4,13))
        if local:
            prompt=tk.Frame(main,bg=BG)
            prompt.pack(fill="x",pady=(0,13))
            self.text=ttk.Combobox(prompt,font=(FONT,11),values=[
                "试算向左转37.5度","实机转镜前检查","检查原神窗口和焦点","识别示例图","检查按键宏接收结果",
                "离线模拟卡墙","测试任务距离识别","准备世界任务","查看当前游戏画面"])
            self.text.current(0)
            self.text.pack(side="left",fill="x",expand=True,padx=(0,8))
            self.text.bind("<Return>",lambda _:self.ask())
            self.askbtn=self.button(prompt,"本地 AI 解析并调用",self.ask,TEAL)
        actions=tk.Frame(main,bg=BG)
        actions.pack(fill="x")
        cases=self.client.tools["bgi_guard_start"]["properties"]["scenario"]["enum"]
        self.pick=ttk.Combobox(actions,values=cases,state="readonly",font=("Consolas",12),width=18)
        self.pick.set("camera_right")
        self.pick.pack(side="left",padx=(0,8))
        self.runbtn=self.button(actions,"开始回放",self.run,TEAL)
        self.readbtn=self.button(actions,"只读诊断",self.probe,INK)
        self.watchbtn=self.button(actions,"取消演练",self.watch,INK)
        self.stopbtn=self.button(actions,"取消任务  Esc",self.cancel,"#9e3e32")
        self.stopbtn["state"]="disabled"
        stats=tk.Frame(main,bg=BG)
        stats.pack(fill="x",pady=(17,10))
        self.stats=[]
        for i,label in enumerate(["已发出","模拟执行","观察到效果","证据置信度","仍在运行"]):
            stats.columnconfigure(i,weight=1,uniform="counts")
            card=tk.Frame(stats,bg="white",padx=12,pady=8)
            card.grid(row=0,column=i,sticky="nsew",padx=(0,6 if i<4 else 0))
            self.label(card,label,9,MUTED).pack(anchor="w")
            val=self.label(card,"—",14,INK,True)
            val.pack(anchor="w")
            self.stats.append(val)
        self.label(main,"事件与证据",10,INK,True).pack(anchor="w",pady=4)
        box=tk.Frame(main,bg="white")
        box.pack(fill="both",expand=True)
        scroll=ttk.Scrollbar(box,orient="vertical")
        scroll.pack(side="right",fill="y")
        self.body=tk.Text(box,height=8,bg="white",fg=INK,bd=0,wrap="word",font=("Consolas",10),
                          padx=12,pady=8,yscrollcommand=scroll.set)
        self.body.pack(side="left",expand=True,fill="both")
        scroll.config(command=self.body.yview)
        self.show("已发现以下工具\n\n"+"\n".join(self.client.tools)+
                  "\n\n“取消演练”会启动一段等待回放。按 Esc 或点击“取消任务”终止。")
        self.footer=self.label(main,"本机推理   ·   角度仅试算   ·   任务仅预检" if local else "仅本机连接   ·   未连接 Skydive 原生 MCP",9,MUTED)
        self.footer.pack(anchor="w",pady=(9,0))
        self.root.after(40,self.drain)

    def label(self,parent,text,size,color,bold=False):
        return tk.Label(parent,text=text,bg=parent["bg"],fg=color,
                        font=(FONT,size,"bold" if bold else "normal"),anchor="w")

    def button(self,parent,text,cmd,color):
        b=tk.Button(parent,text=text,command=cmd,bg=color,fg="white",bd=0,font=(FONT,10,"bold"),
                    padx=13,pady=8,activebackground="#28767b",activeforeground="white",disabledforeground="#aec0c5",cursor="hand2")
        b.pack(side="left",padx=4)
        return b

    def show(self,text):
        self.body.configure(state="normal")
        self.body.delete("1.0","end")
        self.body.insert("end",text)
        self.body.configure(state="disabled")

    def request(self,name,**args):
        if self.busy or self.closed:
            return
        if name not in ("status","cancel"):
            if self.active:
                return
            self.plan=None
        self.busy=True
        def work():
            try:
                if name=="ask":
                    from ask import Router
                    if not self.router:
                        self.router=Router()
                    self.plan=self.router.route(args["text"])
                    self.inbox.put(self.client.call(self.plan["tool"],**self.plan["arguments"]))
                else:
                    self.inbox.put(self.client.call(name,**args))
            except Exception as ex:
                self.inbox.put(dict(status="failed",error=str(ex),running=False))
        threading.Thread(target=work,daemon=True).start()

    def ask(self):
        if self.busy or self.active or self.closed:
            return
        self.state["text"]="本机解析中"
        self.request("ask",text=self.text.get())

    def probe(self):
        self.request("probe")

    def run(self):
        self.request("start",scenario=self.pick.get(),paceMs=190)

    def watch(self):
        self.pick.set("watch")
        self.request("start",scenario="watch",paceMs=850,timeoutMs=15000)

    def cancel(self):
        if self.active:
            self.want_cancel=True
            self.state["text"]="正在取消"
            self.stopbtn["state"]="disabled"
            if not self.busy:
                self.request("cancel",jobId=self.active)

    def poll(self,job_id):
        if self.active==job_id and not self.busy:
            self.request("cancel" if self.want_cancel else "status",jobId=job_id)

    def drain(self):
        if self.closed:
            return
        try:
            result=self.inbox.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy=False
            self.render(result)
        self.root.after(40,self.drain)

    def render(self,r):
        self.last=r
        if not self.active:
            self.want_cancel=False
        running=r.get("running")
        self.active=r["jobId"] if running else None
        for b in (self.runbtn,self.readbtn,self.watchbtn):
            b["state"]="disabled" if running else "normal"
        if self.local:
            self.askbtn["state"]="disabled" if running else "normal"
        self.stopbtn["state"]="normal" if running and not self.want_cancel else "disabled"
        self.state.config(text=STATES.get(r["status"],r["status"]),fg="#9e3e32" if r.get("error") else TEAL)
        if self.local and r["status"] in ("completed","running"):
            self.state["text"]="处理完成" if not running else "正在处理"
        cancel=r.get("cancellation") or {}
        summary=r.get("error") or r.get("outcome") or r.get("scenario") or ""
        if cancel.get("confirmed"):
            summary="已确认退出，模拟按键已释放"
        if r["status"]=="sampled":
            p=r["evidence"][0]
            g=p.get("gameWindow") or {}
            focus="前台" if g.get("foreground") else "非前台或未知"
            summary=f"{p['monitors']} 台显示器   ·   游戏 {g.get('clientWidth','?')} × {g.get('clientHeight','?')}   ·   DPI {g.get('dpi','?')}   ·   {focus}   ·   未抓屏"
        self.detail["text"]=str(summary)[:95]
        for cell,value in zip(self.stats,[r.get("issued"),r.get("executed"),r.get("observed"),
                                          r.get("confidence"),"是" if running else "否"]):
            cell["text"]="—" if value is None else str(value)
        self.footer["text"]=(r.get("jobId","Win32") +"    /    "+r.get("timestamp","")+"    /    无真实游戏输入")
        if self.plan:
            if r.get("outcome")=="preview_only":
                self.detail["text"]="仅试算   ·   目标角度 "+str(self.plan["arguments"]["degrees"])+"°   ·   未校准，未发送"
            if running and self.plan["intent"]=="watch" and not self.want_cancel:
                self.root.after(850,lambda j=self.active:self.cancel() if j==self.active else None)
        self.show(json.dumps(dict(route=self.plan,result=r) if self.plan else r,ensure_ascii=False,indent=2))
        if running:
            self.root.after(110,lambda j=self.active:self.poll(j))

    def close(self):
        if self.closed:
            return
        self.closed=True
        try:
            if self.active:
                self.client.call("cancel",jobId=self.active)
        finally:
            self.client.close()
            self.root.destroy()


if __name__=="__main__":
    root=tk.Tk()
    app=Panel(root)
    root.mainloop()
