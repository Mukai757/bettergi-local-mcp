"""工作进程与 stdio 入口同寿命，父管道关闭即停。"""
import json
import os
import sys
import ctypes
import msvcrt
import time

reason=[]
def check_pipe():
    # Windows 上跨线程阻塞读 stdin 会阻塞部分原生库初始化。只读已经到达的控制消息。
    if reason:
        return reason[0]
    size=ctypes.c_uint()
    handle=ctypes.c_void_p(msvcrt.get_osfhandle(0))
    if not ctypes.windll.kernel32.PeekNamedPipe(handle,None,0,None,ctypes.byref(size),None):
        reason.append("eof")
    elif size.value:
        msg=os.read(0,min(128,size.value)).decode("ascii","ignore").strip()
        reason.append(msg if msg in ("client","rpc","deadline") else "eof")
    return reason[0] if reason else None


def emit(data):
    try:
        print(json.dumps(data,ensure_ascii=True,allow_nan=False),flush=True)
    except (OSError,BrokenPipeError):
        reason.append("eof")


if __name__=="__main__":
    kind=sys.argv[1]
    options=json.loads(sys.argv[2])
    limit=18000 if kind in ("smoke","camera") else 12000 if kind=="observe" else 8000
    stop_at=time.monotonic()+options.get("timeoutMs",limit)/1000

    def cancelled():
        return check_pipe() or ("deadline" if time.monotonic()>=stop_at else None)

    from policy import Replay
    if kind=="replay":
        result=Replay(emit,cancelled).run(options)
    elif kind=="inspect":
        from inbox_reader import Reader
        result=Reader(emit,cancelled).run(options)
    elif kind=="smoke":
        from smoke import Smoke
        result=Smoke(emit,cancelled).run(options["scenario"])
    elif kind in ("camera","mission","keycheck","observe"):
        from local_tasks import LocalTask
        result=LocalTask(emit,cancelled).run(kind,options)
    else:
        raise ValueError("invalid mode")
    emit(result)
