// 讀馬會 GraphQL 嘅獨贏彩池 sellStatus：停止投注＝開跑。第一次見到停售就記低時間，寫入 index.html 嘅 OFF 同 data/off/<日期>.json
// 開跑前 8 分鐘至開跑後 10 分鐘先查；原始狀態值每次都記落 data/off，方便核對字眼。
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
// 馬會 GraphQL 有白名單：query 文字要同 update_odds.mjs 嘅 horsePoolQuery 一模一樣
const horsePoolQuery=(()=>{const src=fs.readFileSync(path.join(ROOT,'scripts','update_odds.mjs'),'utf8');const i=src.indexOf('export const horsePoolQuery = `')+'export const horsePoolQuery = `'.length;return src.slice(i,src.indexOf('`;',i))})();
const HTML=path.join(ROOT,'index.html');
let html=fs.readFileSync(HTML,'utf8');
const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1],venue=(html.match(/venue:'(ST|HV)'/)||[])[1];
const times={};const re=/\{n:(\d+),time:'(\d{2}:\d{2})'/g;let m;while((m=re.exec(html)))times[+m[1]]=m[2];
const hkt=new Date(Date.now()+8*3600e3).toISOString().slice(0,10);
if(date!==hkt){console.log('page date != today');process.exit(0)}
const dir=path.join(ROOT,'data','off');fs.mkdirSync(dir,{recursive:true});
const fp=path.join(dir,date+'.json');let st={};try{st=JSON.parse(fs.readFileSync(fp,'utf8'))}catch(e){}
export const isStopped=s=>!!s&&!/^(START|OPEN|SELL)/i.test(s)&&/STOP|CLOSE|SUSPEND|NOT|END/i.test(s);
let changed=false;
for(const [n,t] of Object.entries(times)){
  const d=(Date.parse(`${date}T${t}:00+08:00`)-Date.now())/60000;
  if(d>8||d<-10||(st[n]&&st[n].off))continue;
  if((st._dbg||[]).length>40)st._dbg=st._dbg.slice(-20);
  try{
    const r=await fetch('https://info.cld.hkjc.com/graphql/base/',{method:'POST',headers:{'content-type':'application/json','accept':'application/json','user-agent':'Mozilla/5.0 (compatible; libby-horsejai/1.0)','origin':'https://bet.hkjc.com','referer':'https://bet.hkjc.com/'},body:JSON.stringify({query:horsePoolQuery,variables:{date,venueCode:venue,oddsTypes:['WIN','PLA','QIN','QPL'],raceNo:+n}})});
    const j=await r.json();const p=(((j.data||{}).raceMeetings||[])[0]||{}).poolInvs||[];const w=p.find(x=>x.oddsType==='WIN')||p[0];
    if(!w){console.log(`R${n} no pool`);(st._dbg=st._dbg||[]).push({n,at:new Date().toISOString(),http:r.status,body:JSON.stringify(j).slice(0,300)});changed=true;continue}
    const rec=st[n]||(st[n]={});rec.raw=w.sellStatus;rec.status=w.status;rec.seen=new Date().toISOString();
    if(isStopped(w.sellStatus)||/RACING|OFF|CLOSED|RESULT/i.test(w.status||'')){rec.off=rec.off||new Date().toISOString();console.log(`R${n} OFF (${w.sellStatus}/${w.status})`)}
    else console.log(`R${n} selling (${w.sellStatus}/${w.status})`);
    changed=true;
  }catch(e){console.log(`R${n} failed: ${e.message}`);(st._dbg=st._dbg||[]).push({n,at:new Date().toISOString(),err:String(e.message).slice(0,200)});changed=true}
}
if(changed)fs.writeFileSync(fp,JSON.stringify(st,null,1));
// 寫入頁面 OFF（HKT 毫秒時間戳）
const off={};for(const [n,v] of Object.entries(st))if(n!=='_dbg'&&v.off)off[n]=Date.parse(v.off);
const blk=`/*OFF_START*/const OFF=${JSON.stringify(off)};/*OFF_END*/`;
if(/\/\*OFF_START\*\/[\s\S]*?\/\*OFF_END\*\//.test(html))html=html.replace(/\/\*OFF_START\*\/[\s\S]*?\/\*OFF_END\*\//,blk);
if(html!==fs.readFileSync(HTML,'utf8'))fs.writeFileSync(HTML,html);
