// 試閘表現：讀馬會「試閘結果」（近 N 日），按現有排位表嘅馬名整理成 TRIALS，寫入 index.html。
// 用法：node scripts/fetch_trials.mjs [--days 75]
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const HTML=path.join(ROOT,'index.html');
const URL0='https://racing.hkjc.com/zh-hk/local/information/btresult';
const txt=s=>s.replace(/<[^>]*>/g,' ').replace(/&nbsp;/g,' ').replace(/\s+/g,' ').trim();

export function parseTrials(h){
  const date=((h.match(/<option selected="selected" value="(\d\d\/\d\d\/\d{4})"/)||[])[1]||'').split('/').reverse().join('-');
  const out=[];
  const parts=h.split(/(?=第(?:&nbsp;|\s)*\d+(?:&nbsp;|\s)*組\s*-)/);
  for(const p of parts.slice(1)){
    const hd=txt(p.slice(0,200)).match(/第\s*(\d+)\s*組\s*-\s*(.*?)\s*-\s*(\d{3,4})米/);
    if(!hd)continue;
    let rank=0;
    for(const tr of p.match(/<tr[\s\S]*?<\/tr>/gi)||[]){
      const c=(tr.match(/<td[\s\S]*?<\/td>/gi)||[]).map(txt);
      const m=(c[0]||'').match(/^(.+?)\s*\((\w+)\)$/);
      if(!m||c.length<9)continue;
      rank++;
      out.push({date,group:+hd[1],track:hd[2],dist:+hd[3],name:m[1],code:m[2],jockey:c[1],rank,gear:c[4],margin:c[5],time:c[7]||'',pass:c[8]||'',comment:c[9]||''});
    }
  }
  return out;
}

async function get(u){const r=await fetch(u,{headers:{'user-agent':'Mozilla/5.0'}});if(!r.ok)throw new Error('HTTP '+r.status);return r.text()}

async function main(){
  const days=+(process.argv[process.argv.indexOf('--days')+1])||75;
  let html=fs.readFileSync(HTML,'utf8');
  const names=new Set([...html.matchAll(/\[(\d+),'([^']+)','[^']+','[^']+',\d+,\d+,(?:\d+|null)\]/g)].map(m=>m[2]));
  const first=await get(URL0);
  const dates=[...first.matchAll(/<option[^>]*value="(\d\d\/\d\d\/\d{4})"/g)].map(m=>m[1]);
  const cutoff=Date.now()-days*86400e3;
  const T={};let pages=0;
  for(const d of dates){
    const [dd,mm,yy]=d.split('/');if(Date.parse(`${yy}-${mm}-${dd}T00:00:00+08:00`)<cutoff)break;
    let h=first;
    if(pages>0){try{h=await get(`${URL0}?Date=${d}`)}catch(e){console.log(d+' '+e.message);continue}}
    pages++;
    for(const t of parseTrials(h)){if(!names.has(t.name))continue;
      (T[t.name]=T[t.name]||[]).push([t.date,(t.track.replace('沙田','沙').replace('跑馬地','馬')+' '+t.dist+'m'),t.rank,t.margin||'',t.pass,t.comment])}
    await new Promise(r=>setTimeout(r,400));
  }
  for(const k of Object.keys(T))T[k].sort((a,b)=>b[0].localeCompare(a[0]));
  const line=`const TRIALS=${JSON.stringify(T)};`;
  html=/^const TRIALS=.*$/m.test(html)?html.replace(/^const TRIALS=.*$/m,()=>line):html.replace(/^const ONCC=\{/m,()=>line+'\nconst ONCC={');
  fs.writeFileSync(HTML,html);
  console.log(`試閘：讀 ${pages} 日，${Object.keys(T).length}/${names.size} 匹有試閘紀錄`);
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main().catch(e=>{console.error(e.stack||e);process.exit(1)});
