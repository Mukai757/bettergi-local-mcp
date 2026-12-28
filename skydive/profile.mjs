// 隔离工具表。一个 stdio 会话至多一个工作进程，无等待队列。
import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const cases = JSON.parse(readFileSync(join(here, 'cases.json'), 'utf8'));
const now = () => new Date().toISOString();
const shapes = (properties = {}, required = []) => ({type:'object', properties, required, additionalProperties:false});
const jobId = {type:'string', maxLength:64};
const start = shapes({scenario:{type:'string', enum:['inbox',...Object.keys(cases)]}, paceMs:{type:'integer',minimum:5,maximum:1000},
  timeoutMs:{type:'integer',minimum:100,maximum:15000}, maxActions:{type:'integer',minimum:0,maximum:8},
  retries:{type:'integer',minimum:0,maximum:1}},['scenario']);

function valid(a, schema) {
  if (!a || typeof a !== 'object' || Array.isArray(a)) return false;
  if (!schema.required.every(k => Object.hasOwn(a,k))) return false;
  return Object.entries(a).every(([k,v]) => {
    if (!Object.hasOwn(schema.properties,k)) return false;
    const t = schema.properties[k];
    if (t.type === 'integer') return Number.isInteger(v) && v >= t.minimum && v <= t.maximum;
    if (t.type === 'number') return Number.isFinite(v) && v >= t.minimum && v <= t.maximum;
    return typeof v === 'string' && v.length > 0 && v.length <= (t.maxLength ?? 64) && (!t.enum || t.enum.includes(v));
  });
}
const state = (status,other={}) => ({
  status, timestamp:now(), running:false, error:null, confidence:0, evidence:[],
  issued:0, executed:0, observed:0, held:[], cancellation:null, ...other
});
const reply = x => ({isError:!!x.error,structuredContent:x,content:[{type:'text',text:JSON.stringify(x)}]});
const fail = (code,other) => state('rejected',{error:code,...other});

export function createProfile({evaluateRunGate, skillDir}) {
  const local=process.argv.includes('--local-bgi');
  const info = local ? {name:'bettergi-local',version:'0.2.0'} : {name:'bettergi-mcp-guard',version:'0.1.0'};
  const tools = [], handlers = Object.create(null);
  let job = null, closing = false, seq = 0;
  const add = (name,description,inputSchema,fn) => {
    tools.push({name,description,inputSchema});
    handlers[name] = async (a,id) => {
      if (!valid(a,inputSchema)) return reply(fail('invalid_arguments'));
      try { return reply(await fn(a,id)); }
      catch (e) { return reply(fail('controller_error',{detail:String(e.message)})); }
    };
  };
  const python = (script, args) => spawn(process.env.GUARD_PYTHON || 'py',
    [...(process.env.GUARD_PYTHON ? [] : ['-3.12']),'-B','-u',join(here,script),...args],
    {cwd:here,stdio:['pipe','pipe','pipe'],windowsHide:true,env:{...process.env,PYTHONUTF8:'1'}});
  let probing = null;
  add('bgi_guard_probe','只读窗口、DPI、BGI 占用和依赖；不抓屏、不聚焦。',shapes(),(_,id) => {
    if (probing || job?.view.running) return fail('busy',{active:job?.view.jobId});
    return new Promise(resolve => {
      let out='',err='',reason;
      const cp = python('desktop.py',[]);
      probing = {id,stop:()=>{reason='cancelled';cp.kill();}};
      const timer=setTimeout(()=>{reason='probe_timeout';cp.kill();},4000);
      cp.stdout.setEncoding('utf8').on('data',s=>out+=s);
      cp.stderr.setEncoding('utf8').on('data',s=>err+=s);
      cp.on('error',()=>reason='python_unavailable');
      cp.on('close',code=>{
        clearTimeout(timer); probing=null;
        if (reason || code) return resolve(fail(reason || 'probe_failed',{detail:err.slice(-260)}));
        try {
          const data=JSON.parse(out), gate=evaluateRunGate(data);
          data.communityGate={canRun:gate.canRun, blockers:gate.blockers, warnings:gate.warnings};
          data.helperPresent=existsSync(join(skillDir,'bgi-doctor.ps1'));
          data.inputEnabled=false;
          resolve(state('sampled',{source:'win32',confidence:1,evidence:[data]}));
        } catch { resolve(fail('invalid_probe')); }
      });
    });
  });
  function stop(j,reason) {
    if (!j?.view.running || j.reason) return;
    j.reason=reason;
    j.view={...j.view,status:'stopping',timestamp:now(),cancellation:{requested:true,confirmed:false,source:reason}};
    j.cp.stdin.end(reason+'\n');
    j.kill=setTimeout(()=>{j.forced=true;j.cp.kill();},1200);
  }
  function launch(args,id,kind) {
    if (closing || probing || job?.view.running) return fail('busy',{active:job?.view.jobId,activeRunning:!!job?.view.running});
    const timeout=args.timeoutMs ?? (kind==='smoke'||kind==='camera'?18000:kind==='observe'?12000:8000);
    const cp=python('worker.py',[kind,JSON.stringify(args)]);
    const base={jobId:String(process.pid)+'-'+Date.now()+'-'+(++seq),source:kind,started:now(),scenario:args.scenario};
    let finish;
    const j=job={cp,id,view:state('starting',{...base,running:true}),done:new Promise(r=>finish=r)};
    const timer=setTimeout(()=>stop(j,'deadline'),timeout);
    let buf='',terminal=null,err='';
    cp.stdin.on('error',()=>{}); // worker may already have exited
    cp.on('error',()=>{j.reason='python_unavailable';});
    cp.stderr.setEncoding('utf8').on('data',s=>err=(err+s).slice(-300));
    cp.stdout.setEncoding('utf8').on('data',s=>{
      buf+=s;
      let n;
      while ((n=buf.indexOf('\n'))!==-1) {
        const line=buf.slice(0,n);buf=buf.slice(n+1);
        try {
          const e=JSON.parse(line);
          if (e.running===false) terminal=e;
          else if (!j.reason) j.view=state('running',{...e,...base,running:true});
        } catch {stop(j,'invalid_worker_output');}
      }
      if (buf.length>262144) stop(j,'output_limit');
    });
    cp.on('close',code=>{
      clearTimeout(timer);clearTimeout(j.kill);
      const clean=!code && terminal && !j.forced;
      j.view=clean ? state(terminal.status,{...terminal,...base,running:false,timestamp:now()})
        : state('failed',{...j.view,running:false,status:'failed',timestamp:now(),
          error:j.reason || 'worker_exit',detail:err,held:null,releaseVerified:false,confidence:0});
      if (j.reason) {
        const confirmed=Boolean(clean && terminal.interruptedBy===j.reason && terminal.releaseVerified);
        j.view.cancellation={requested:true,source:j.reason,confirmed,forced:!!j.forced};
        if (!confirmed && !j.view.error) {j.view.error='cancel_unconfirmed';j.view.status='uncertain';}
      }
      finish(j.view);
    });
    return j.view;
  }
  add('bgi_guard_start','有界离线回放。inbox 仅分析主动提供的本地 PNG，其他场景为合成画面与模拟输入。',start,
    (a,id)=>launch(a,id,a.scenario==='inbox'?'inspect':'replay'));
  add('bgi_guard_status','查看本会话最后一个任务的状态和证据。',shapes({jobId}),a=>
    a.jobId && a.jobId!==job?.view.jobId ? fail('unknown_job') : job?.view ?? state('idle'));
  add('bgi_guard_cancel','按任务 ID 请求终止，等待退出和释放报告。',shapes({jobId},['jobId']),async a=>{
    if (a.jobId!==job?.view.jobId) return fail('unknown_job');
    const j=job;
    if (!j.view.running) return {...j.view,cancellation:j.view.cancellation ?? {requested:false,confirmed:false,reason:'already_terminal'}};
    stop(j,'client');return j.done;
  });
  if (local) {
    const oneOf=(...values)=>({type:'string',enum:values});
    add('bgi_guard_observe','本机 BGI 世界目标、距离与 HUD 识别。game 仅请求原神窗口，fixture 为合成帧，distance 单测 123m。无输入，返回任务号。',shapes({
      source:oneOf('fixture','distance','game','inbox')
    },['source']),(a,id)=>launch({...a,scenario:a.source},id,'observe'));
    add('bgi_guard_camera','preflight 无输入检查。preview 试算正右负左。calibrate 左右校准，turn 小角度转镜，pulse 仅 up/down/center/step。实机需明确授权、空地与 BGI 手启同名单次脚本，禁止用于当前剧情。须查询终态。',shapes({
      mode:oneOf('preflight','preview','calibrate','turn','pulse'),degrees:{type:'number',minimum:-180,maximum:180},
      direction:oneOf('right','left','up','down','center','step'),previewScale:{type:'number',minimum:0.05,maximum:5}
    },['mode']),(a,id)=>{
      if (a.mode==='preflight') {
        if (Object.keys(a).length!==1) return fail('invalid_arguments');
        return launch({...a,scenario:'preflight'},id,'camera');
      }
      const directions={calibrate:['left','right'],pulse:['up','down','center','step']}[a.mode];
      if (directions ? (!directions.includes(a.direction) || a.degrees!==undefined) : (!a.degrees || a.direction!==undefined)) return fail('invalid_angle');
      if (a.mode!=='preview' && a.previewScale!==undefined) return fail('preview_scale_forbidden');
      if (a.mode==='turn' && (Math.abs(a.degrees)>10 || Math.abs(a.degrees)<1)) return fail('single_turn_limit');
      return launch({...a,scenario:a.direction || (a.degrees>0?'right':'left')},id,'camera');
    });
    add('bgi_guard_mission','按本地策略核对魔神、传说、世界任务的范围、已装执行器、风险和执行前提。不启动剧情。',shapes({
      kind:oneOf('archon','story','world'),minutes:{type:'integer',minimum:1,maximum:180}
    },['kind']),(a,id)=>launch({...a,scenario:a.kind},id,'mission'));
    add('bgi_guard_keycheck','读本机 BGI 按键宏可用性及最近一次 F13 只收不发测试的计数。不会发送按键。',shapes(),
      (_,id)=>launch({scenario:'keycheck'},id,'keycheck'));
  }
  // 手工在进程启动时固定授权范围。任何 MCP 实参均不能打开它或改变动作。
  const pulse=process.argv.find(x=>x.startsWith('--reviewed-one='))?.split('=')[1];
  if (pulse && !local) {
    if (!['left','right','up','down','center','step'].includes(pulse)) throw Error('invalid pulse');
    let spent=false;
    add('bgi_guard_smoke','仅供已协调的 BGI 一次性测试 / '+pulse,shapes(),(_,id)=>{
      if (spent) return fail('spent');
      spent=true;return launch({scenario:pulse},id,'smoke');
    });
  }
  return {info,tools,handlers,
    requestDone(id){if (job?.id===id) job.id=null;},
    cancelRequest(id){if (id!=null && id===job?.id) stop(job,'rpc'); if (id!=null && id===probing?.id) probing.stop();},
    close(){closing=true;probing?.stop();stop(job,'eof');process.stdin.pause();}};
}
