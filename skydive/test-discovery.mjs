// Offline contract tests. Discover tools without starting Python, BGI or the game.
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import test from 'node:test';
import assert from 'node:assert/strict';

const rpc = (id, method, params={}) => ({jsonrpc:'2.0',id,method,params});
const call = (id, name, args={}) => rpc(id,'tools/call',{name,arguments:args});
const portable = ['probe','start','status','cancel'];
const local = [...portable,'observe','camera','mission','keycheck'];

for (const [entry,keys] of [['safe.mjs',portable],['local.mjs',local]]) {
  test(entry+' · isolated stdio discovery and rejected live requests',()=>{
    const file=fileURLToPath(new URL('./'+entry,import.meta.url));
    const messages=[
      rpc(1,'initialize',{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'offline-check',version:'1'}}),
      {jsonrpc:'2.0',method:'notifications/initialized',params:{}},
      rpc(2,'tools/list'),
      call(3,'bgi_guard_status'),
      call(4,'bgi_run_js'),
      call(5,'bgi_guard_smoke'),
      call(6,'bgi_guard_camera',{mode:'turn',degrees:99}),
      call(7,'bgi_guard_cancel',{jobId:'missing'}),
    ];
    const p=spawnSync(process.execPath,[file,'--reviewed-one=right'],{
      input:messages.map(m=>JSON.stringify(m)).join('\n')+'\n',
      encoding:'utf8',timeout:10000,windowsHide:true,
    });
    assert.ifError(p.error);
    assert.equal(p.status,0,p.stderr);
    const replies=p.stdout.trim().split('\n').map(s=>JSON.parse(s));
    const byId=new Map(replies.map(m=>[m.id,m]));
    assert.equal(replies.length,7);
    assert.equal(byId.get(1).result.protocolVersion,'2025-06-18');
    const tools=byId.get(2).result.tools;
    assert.deepEqual(tools.map(t=>t.name).sort(),keys.map(k=>'bgi_guard_'+k).sort());
    for(const t of tools) assert.equal(t.inputSchema.additionalProperties,false);
    assert.equal(byId.get(3).result.structuredContent.status,'idle');
    for(const i of [4,5]) assert.equal(byId.get(i).error.code,-32602);
    if(entry==='local.mjs'){
      const d=byId.get(6).result.structuredContent;
      assert.equal(d.error,'single_turn_limit');
      assert.equal(d.issued,0);
      assert.equal(d.running,false);
    }else assert.equal(byId.get(6).error.code,-32602);
    assert.equal(byId.get(7).result.structuredContent.error,'unknown_job');
  });
}
