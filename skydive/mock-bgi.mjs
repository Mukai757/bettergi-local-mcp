// 只供 test_guard.py 启动，工作目录和两张裁剪的 PNG 由单测准备。
import {readFileSync, writeFileSync, existsSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
if (!existsSync('synthetic-test.txt')) throw Error('fixture_required');
const source=readFileSync(new URL('./GuardedPulse/main.js',import.meta.url),'utf8');
let called=0;
const host={
  settings:{pulse:'right'},getVersion:()=>'0.68.0',
  file:{
    isFile:existsSync,
    readTextSync:name=>readFileSync(name,'utf8'),
    writeImageSync:name=>existsSync(name),
    writeTextSync:(name,content)=>{writeFileSync(name,content);return true;}
  },
  genshin:{getPositionFromMap:()=>({x:10,y:15}),getCameraOrientation:()=>called?6:358},
  KeyMouseHook:class {
    onKeyDown(){} onKeyUp(){} onMouseDown(){} onMouseUp(){} onMouseWheel(){}
    onMouseMove(){} dispose(){}
  },
  captureGameRegion:()=>({width:640,height:360,deriveCrop:()=>({srcMat:{},dispose(){}}),dispose(){}}),
  moveMouseBy:(x,y)=>{if (x!==8 || y!==0 || ++called!==1) throw Error('bad_motion');},
  sleep:ms=>new Promise(resolve=>setTimeout(resolve,ms))
};
await runInNewContext(source,host);
if (called!==1) process.exitCode=1;
