"""显式分步安装。拒绝覆盖已有不同配置或脚本文件。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
import urllib.request

HERE=Path(__file__).resolve().parent
BGI=Path(os.environ.get("BETTERGI_ROOT",r"C:\Program Files\BetterGI")).resolve()


def require(ok,reason):
    if not ok:
        raise SystemExit(reason)


def copy_once(p,b):
    if p.is_symlink() or p.is_junction():
        raise SystemExit("linked_path")
    if p.exists():
        require(p.is_file() and p.stat().st_nlink==1 and p.read_bytes()==b,"existing_file_differs")
    else:
        with p.open("xb") as f:
            f.write(b)
    require(p.read_bytes()==b,"verification_failed")
    print(p.name,hashlib.sha256(b).hexdigest())


def model():
    from ask import MODEL,REV,FILES
    folder=HERE/"models"
    require(not (folder.is_symlink() or folder.is_junction()),"linked_models")
    folder.mkdir(exist_ok=True)
    for url,sha in FILES.items():
        p=folder/Path(url).name
        if p.exists():
            require(not p.is_symlink() and p.stat().st_size<=25_000_000,"invalid_model_file")
            b=p.read_bytes()
        else:
            with urllib.request.urlopen(f"https://huggingface.co/{MODEL}/resolve/{REV}/{url}",timeout=60) as res:
                b=res.read(25_000_001)
        require(hashlib.sha256(b).hexdigest()==sha,"hash_mismatch")
        copy_once(p,b)


def bridge():
    folder=BGI/"User/JsScript/GuardedPulse"
    require((BGI/"BetterGI.exe").is_file() and folder.parent.is_dir(),"missing_BGI")
    for p in [folder.parent.parent,folder.parent,folder]:
        require(not(p.is_symlink() or p.is_junction()),"linked_script_path")
    require(not folder.exists(),"script_folder_already_exists")
    folder.mkdir()
    for name in ("main.js","settings.json","manifest.json"):
        copy_once(folder/name,(HERE/"GuardedPulse"/name).read_bytes())
    print("Installed disabled script only. No scheduler or settings changes.")


def config():
    p=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))/"config.toml"
    return tomllib.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}


def register():
    node=shutil.which("node.exe")
    codex=shutil.which("codex.exe")
    require(node and codex and (HERE/"local.mjs").is_file(),"missing_runtime")
    before=config()
    name="bgi_local"
    require(name not in before.get("mcp_servers",{}),"MCP name already in use")
    cmd=[codex,"mcp","add",name,"--env","GUARD_PYTHON="+sys.executable,"--env","BETTERGI_ROOT="+str(BGI),
         "--",node,str(HERE/"local.mjs")]
    subprocess.run(cmd,check=True,timeout=30)
    after=config()
    item=after["mcp_servers"].pop(name)
    if "mcp_servers" not in before and not after["mcp_servers"]:
        del after["mcp_servers"]
    require(before==after,"other_config_changed")
    require(item["command"]==node and item["args"]==[str(HERE/"local.mjs")] and
            item["env"]=={"GUARD_PYTHON":sys.executable,"BETTERGI_ROOT":str(BGI)},"config_verification_failed")
    print(json.dumps({"mcpServers":{name:item},"otherConfigUnchanged":True},ensure_ascii=False))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("step",choices=["model","bridge","register"])
    globals()[ap.parse_args().step]()
