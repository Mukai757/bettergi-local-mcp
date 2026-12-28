"""仅读取人工放入专用目录的有界 PNG 序列，不接受外部文件路径。"""
import math
import struct
from policy import BASE, Report, Stop
from vision import inspect, read


class Reader(Report):
    folder=BASE/"inbox"

    def run(self,options):
        self.data.update(origin="user_png",simulated=False,readOnly=True)
        previous=None
        still=lost=0
        try:
            if self.folder.is_symlink() or self.folder.is_junction():
                raise Stop("linked_folder")
            for i in range(1,17):
                self.check()
                name="%03d.png"%i
                p=self.folder/name
                if not p.is_file():
                    break
                if p.is_symlink() or p.stat().st_nlink!=1 or p.stat().st_size>12*1024**2:
                    raise Stop("file_rejected")
                with p.open("rb") as stream:
                    header=stream.read(24)
                if len(header)!=24 or header[:8]!=b"\x89PNG\r\n\x1a\n" or header[12:16]!=b"IHDR":
                    raise Stop("invalid_png")
                w,h=struct.unpack(">II",header[16:])
                if w*9!=h*16 or not (320<=w<=3840):
                    raise Stop("unsupported_size")
                img=read(p)
                if previous is not None and img.shape!=previous.shape:
                    raise Stop("size_changed")
                s=inspect(img,previous)
                self.data["frame"]=i
                flow=s.get("flow",{})
                confidence=flow.get("confidence",0)
                self.data["confidence"]=confidence
                if confidence>=.6 and math.hypot(flow["dx"],flow["dy"])<1.3:
                    still+=1
                else:
                    still=0
                lost=lost+1 if s["path"]["coverage"]<.63 else 0
                warnings=[]
                if s["black"]:
                    warnings.append("black_or_loading")
                if s["modeCandidate"]!="hud":
                    warnings.append(s["modeCandidate"])
                if still>=3:
                    warnings.append("static_background_not_proof_of_stuck")
                if lost>=2:
                    warnings.append("route_lost")
                if s["path"]["bend"] is not None and abs(s["path"]["bend"])>=20:
                    warnings.append("possible_bend")
                if any(b["hp"]<.35 for b in s["bars"]):
                    warnings.append("low_bar_identity_unknown")
                s.update(warnings=warnings,stationaryPairs=still,missingLineFrames=lost)
                self.note("visual_candidates",file=name,**s)
                self.publish(self.data)
                previous=img
                self.wait(options.get("paceMs",10))
            if previous is None:
                raise Stop("no_001_png")
            return self.finish("inspected",True)
        except Stop as e:
            return self.finish(str(e))
        except Exception as e:
            self.note("read_error",typeName=type(e).__name__)
            return self.finish("inspect_failed")
