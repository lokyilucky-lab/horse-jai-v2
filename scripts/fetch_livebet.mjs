// 星島「大票房」背後 JSON（/api/liveBet/latest）：臨近開跑（T-20 至開跑前 2 分鐘）嘅場次，原樣存落 data/livebet/<日期>/R<場>-<HHMM>.json
// 先存檔、唔入模型：等同頁面大票房對過單位（累計定單張）再開。失敗唔影響其他步驟。
import fs from 'node:fs';
import {snapAge} from './lb_age.mjs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const html=fs.readFileSync(path.join(ROOT,'index.html'),'utf8');
const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1];
const times={};const re=/\{n:(\d+),time:'(\d{2}:\d{2})'/g;let m;while((m=re.exec(html)))times[+m[1]]=m[2];
const hkt=new Date(Date.now()+8*3600e3).toISOString();
const today=hkt.slice(0,10),hm=hkt.slice(11,19).replace(/:/g,'');
if(date!==today){console.log('page date '+date+' != today '+today);process.exit(0)}
const dir=path.join(ROOT,'data','livebet',date);fs.mkdirSync(dir,{recursive:true});
for(const [n,t] of Object.entries(times)){
  const diff=(Date.parse(`${date}T${t}:00+08:00`)-Date.now())/60000;
  if(process.env.FAST){let off=false;try{off=!!JSON.parse(fs.readFileSync(path.join(ROOT,'data','off',date+'.json'),'utf8'))[n].off}catch(e){}if(off||diff>3.2||diff<-8||(diff<-1&&snapAge(date,n)>=45))continue}else if(diff>20||diff<-4)continue;
  try{
    const r=await fetch(`https://racing.stheadline.com/api/liveBet/latest?raceNo=${n}`,{headers:{'user-agent':'Mozilla/5.0','accept':'application/json'}});
    const txt=await r.text();
    if(!r.ok){console.log(`R${n} HTTP ${r.status}`);continue}
    JSON.parse(txt);
    fs.writeFileSync(path.join(dir,`R${n}-${hm}.json`),txt);
    console.log(`R${n} saved ${txt.length} bytes`);
  }catch(e){console.log(`R${n} failed: ${e.message}`)}
}

// 先讀馬會「停止投注」狀態（真正開跑）
import {spawnSync as _sp} from 'node:child_process';
const _ro=_sp(process.execPath,[path.join(ROOT,'scripts','race_off.mjs')],{cwd:ROOT,encoding:'utf8'});console.log((_ro.stdout||'')+(_ro.stderr||''));

// 存完（或今日已有存檔）就將最新一份轉成 BIGMONEY／MONEYDETAIL
import {spawnSync} from 'node:child_process';
const ap=spawnSync(process.execPath,[path.join(ROOT,'scripts','livebet_apply.mjs')],{cwd:ROOT,encoding:'utf8'});
console.log((ap.stdout||'')+(ap.stderr||''));

// 順手讀賽果（騎師王積分靠 RESULTS 計）
if(!process.env.FAST){const rs=spawnSync(process.execPath,[path.join(ROOT,'scripts','fetch_results.mjs')],{cwd:ROOT,encoding:'utf8'});
console.log((rs.stdout||'')+(rs.stderr||''));}

// 順手同步開跑時間（延遲開跑）
const stm=spawnSync(process.execPath,[path.join(ROOT,'scripts','sync_times.mjs')],{cwd:ROOT,encoding:'utf8'});
console.log((stm.stdout||'')+(stm.stderr||''));
