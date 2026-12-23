// 將 data/livebet/<今日>/R<場>-<HHMM>.json（星島 /api/liveBet/latest 原樣）最新一份轉成 apply_live 格式，寫入 BIGMONEY／MONEYDETAIL
// 金額單位：千元（同 apply_live 一向一樣；星島頁面單位未逐項核對）
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const hk=d=>new Date(d.getTime()+8*3600e3).toISOString();
const today=hk(new Date()).slice(0,10),hm=hk(new Date()).slice(11,16);
const dir=path.join(ROOT,'data','livebet',today);
if(!fs.existsSync(dir)){console.log('no livebet dir');process.exit(0)}
const T={win:'W',place:'PLA',quin:'Q','place-quin':'PQ'};
const latest={};
for(const f of fs.readdirSync(dir)){const m=f.match(/^R(\d+)-(\d{4,6})\.json$/);if(m){m[2]=m[2].padEnd(6,'0');if(!latest[m[1]]||m[2]>latest[m[1]].t)latest[m[1]]={t:m[2],f}}}
for(const [race,{f}] of Object.entries(latest)){
  let j;try{j=JSON.parse(fs.readFileSync(path.join(dir,f),'utf8'))}catch(e){console.log(`R${race} parse fail`);continue}
  const rows=(j.data||[]).filter(x=>T[x.type]&&!x.parlay&&x.horseNo1!=null).sort((a,b)=>b.snapshotTime.localeCompare(a.snapshotTime));
  if(!rows.length)continue;
  const big=rows.map(x=>[hk(new Date(x.snapshotTime)).slice(11,16),x.horseNo2!=null?`${x.horseNo1}-${x.horseNo2}`:String(x.horseNo1),T[x.type],x.value]);
  const live={race:+race,time:hm,updated:`${today.replace(/-/g,'/')} ${hm}`,big};
  const tmp=path.join(os.tmpdir(),`live_${race}.json`);fs.writeFileSync(tmp,JSON.stringify(live));
  const r=spawnSync(process.execPath,[path.join(ROOT,'scripts','apply_live.mjs'),tmp],{cwd:ROOT,encoding:'utf8'});
  console.log((r.stdout||'')+(r.stderr||''));
}
