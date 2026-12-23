// 後備：馬會 GraphQL 讀唔到時，改讀東網「綜合賠率」靜態頁（獨贏／位置），再用 apply_live.mjs 寫入 index.html。
// 頁面：https://racing.on.cc/racing/rat/current/rjrata00NNx0.html（NN = 場次，Big5 編碼）
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');

export function parseOncc(html){
  const text=s=>s.replace(/<[^>]*>/g,' ').replace(/&nbsp;/g,' ').replace(/\s+/g,' ').trim();
  const m=html.match(/賽事日期[：:]\s*(\d{1,2})\/(\d{1,2})\/(\d{4})/);
  const date=m?`${m[3]}-${m[2].padStart(2,'0')}-${m[1].padStart(2,'0')}`:null;
  const race=+((html.match(/第\s*(\d{1,2})\s*場/)||[])[1]||0)||null;
  const win={},pla={};
  for(const tr of html.match(/<tr[\s\S]*?<\/tr>/gi)||[]){
    const c=(tr.match(/<t[dh][^>]*>[\s\S]*?<\/t[dh]>/gi)||[]).map(text);
    if(c.length<4||!/^\d{1,2}$/.test(c[0])||!/[一-鿿]/.test(c[1])||!/^\d+(\.\d+)?$/.test(c[2])||!/^\d+(\.\d+)?$/.test(c[3]))continue;
    const w=parseFloat(c[2]),p=parseFloat(c[3]);if(w>1)win[c[0]]=w;if(p>=1)pla[c[0]]=p;
  }
  return {date,race,win,pla};
}

async function main(){
  const html=fs.readFileSync(path.join(ROOT,'index.html'),'utf8');
  const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1];
  const times={};const re=/\{n:(\d+),time:'(\d{2}:\d{2})'/g;let mm;while((mm=re.exec(html)))times[+mm[1]]=mm[2];
  const now=new Date(Date.now()+8*3600e3).toISOString();
  const hm=now.slice(11,16);
  let wrote=0;
  for(const n of Object.keys(times).map(Number).sort((a,b)=>a-b)){
    if(Date.now()>=Date.parse(`${date}T${times[n]}:00+08:00`))continue;
    try{
      const r=await fetch(`https://racing.on.cc/racing/rat/current/rjrata${String(n).padStart(4,'0')}x0.html`,{headers:{'user-agent':'Mozilla/5.0'}});
      if(!r.ok){console.log(`R${n} HTTP ${r.status}`);continue}
      const page=new TextDecoder('big5').decode(await r.arrayBuffer());
      const p=parseOncc(page);
      if(p.date!==date||(p.race&&p.race!==n)){console.log(`R${n} skip: page ${p.date} R${p.race}`);continue}
      if(Object.keys(p.win).length<5){console.log(`R${n} skip: win odds ${Object.keys(p.win).length}`);continue}
      const f=path.join(ROOT,`.oncc_R${n}.json`);
      fs.writeFileSync(f,JSON.stringify({race:n,time:hm,win:p.win,pla:p.pla}));
      const b=spawnSync(process.execPath,[path.join(ROOT,'scripts','apply_live.mjs'),f],{cwd:ROOT,encoding:'utf8'});
      fs.unlinkSync(f);
      if(b.status!==0){console.log(`R${n} apply failed: ${b.stderr||b.stdout}`);continue}
      process.stdout.write(b.stdout);wrote++;
    }catch(e){console.log(`R${n} failed: ${e.message}`)}
  }
  console.log(`東網後備：更新 ${wrote} 場`);
  if(!wrote)process.exit(1);
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main();
