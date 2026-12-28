// 读取实际交付的 JS，在隔离的模拟 BGI 宿主内逐条验证。没有桌面 API。
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import assert from 'node:assert/strict';
import test from 'node:test';

const source=readFileSync(new URL('./GuardedPulse/main.js',import.meta.url),'utf8');
async function exercise(action, fault='') {
  const calls=[], files={}, listeners={};
  let now=10000, closed=0;
  const put=(k,data)=>files[k+'.json']=JSON.stringify({id:10000,action,at:now,...data});
  const host={
    settings:{pulse:action},getVersion:()=>fault==='version'?'0.65.0':'0.68.0',
    Date:{now:()=>now},
    file:{
      isFile:n=>Object.hasOwn(files,n),
      readTextSync:n=>files[n],
      writeImageSync:()=>fault!=='capture',
      writeTextSync:(n,data)=>{
        files[n]=data;
        if (n==='ready.json') {
          const dx=action==='left'?-8:action==='right'?8:0;
          const dy=action==='up'?-8:action==='down'?8:0;
          put('prepare',{dx:fault==='size'?30:dx,dy:fault==='axis'?2:dy});
        }
        if (n==='before.json') {
          if (fault==='interrupt') listeners.move();
          if (fault==='cancel') put('stop',{});
          if (fault!=='missing') put('grant',{id:fault==='id'?999:10000,at:fault==='late'?9000:now});
        }
        return true;
      }
    },
    genshin:{getPositionFromMap:(map,cache)=>{
      assert.equal(map,'Teyvat'); assert.equal(cache,0);return fault==='no_map'?null:{x:2,y:4};
    },getCameraOrientation:()=>60},
    KeyMouseHook:class {
      onKeyDown(cb){listeners.down=cb;} onKeyUp(cb){listeners.up=cb;} onMouseDown(){} onMouseUp(){} onMouseWheel(){}
      onMouseMove(cb){listeners.move=cb;} dispose(){closed++;}
    },
    captureGameRegion:()=>({width:1920,height:1080,deriveCrop:()=>({srcMat:{},dispose(){}}),dispose(){}}),
    moveMouseBy:(x,y)=>calls.push([x,y]),middleButtonClick:()=>calls.push('middle'),
    keyPress:key=>calls.push(key),sleep:async ms=>{
      now+=ms;
      if(action==='key_test' && fault!=='silence'){
        if(fault==='other') return listeners.down('A');
        listeners.down('F13');
        if(fault==='repeat') listeners.down('F13');
        listeners.up('F13');
      }
    }
  };
  await runInNewContext(source,host);
  return {calls,files,closed};
}
for (const [name,expected] of Object.entries({right:[8,0],left:[-8,0],up:[0,-8],down:[0,8],center:'middle',step:'VK_W'})){
  test('host / '+name,async()=>{
    const r=await exercise(name);
    assert.deepEqual(r.calls,[expected]);
    assert.equal(r.closed,1);
    for(const k of ['before','returned','after']) assert.ok(r.files[k+'.json']);
    assert.equal(r.files['fault.json'],undefined);
  });
}
for (const failure of ['late','id','size','axis','interrupt','cancel','capture','missing','no_map']){
  test('deny / '+failure,async()=>{
    const r=await exercise('right',failure);
    assert.equal(r.calls.length,0);
    assert.ok(r.files['fault.json']);
  });
}
test('default denied',async()=>assert.equal((await exercise('disabled')).calls.length,0));
test('version mismatch',async()=>assert.rejects(exercise('step','version'),/version_mismatch/));
for(const fault of ['','silence','other','repeat']){
  test('F13 receiver / '+(fault||'ten pairs'),async()=>{
    const {calls,files,closed}=await exercise('key_test',fault);
    assert.deepEqual(calls,[]);
    assert.equal(closed,1);
    assert.deepEqual(Object.keys(files),['key-test.json']);
    const d=JSON.parse(files['key-test.json']);
    assert.equal(d.complete,!fault);
    assert.equal(d.ups, !fault||fault==='repeat'?10:0);
    assert.equal(d.duplicates,fault==='repeat'?10:0);
  });
}
