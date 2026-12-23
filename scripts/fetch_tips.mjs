// 東網「孖三T貼士」（五位專家每場頭 5 揀）→ ONCC。頁面日期同 index.html 賽日唔同就唔寫（頁面返舊快取）。
// 用法：node scripts/fetch_tips.mjs
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const HTML=path.join(ROOT,'index.html');
const txt=s=>s.replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>/gi,' ').replace(/<[^>]*>/g,' ').replace(/&nbsp;/g,' ').replace(/\s+/g,' ').trim();

export function parseTips(h){
  const x=txt(h);
  const m=x.match(/賽事日期[：:]\s*(\d{1,2})\/(\d{1,2})\/(\d{4})/);
  const date=m?`${m[3]}-${m[2].padStart(2,'0')}-${m[1].padStart(2,'0')}`:null;
  const experts=[];let cur=null,last=0;
  const parts=x.split(/第\s*(\d+)\s*場/);
  for(let i=1;i<parts.length;i+=2){
    const race=+parts[i],picks=[...parts[i+1].matchAll(/(?:^|\s)(\d{1,2})\s+(?=[^\d\s])/g)].map(k=>+k[1]).slice(0,5);
    if(!cur||race<=last){cur={};experts.push(cur)}
    cur[race]=picks;last=race;
  }
  const byRace={};
  for(const e of experts)for(const [r,p] of Object.entries(e))if(p.length>=3)(byRace[r]=byRace[r]||[]).push(p);
  return {date,experts:experts.length,byRace};
}

async function main(){
  let html=fs.readFileSync(HTML,'utf8');
  const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1];
  const r=await fetch('https://racing.on.cc/racing/fav/current/rjfavf0101x0.html',{headers:{'user-agent':'Mozilla/5.0'}});
  if(!r.ok){console.log('HTTP '+r.status);process.exit(1)}
  const p=parseTips(new TextDecoder('big5').decode(await r.arrayBuffer()));
  if(p.date!==date){console.log(`東網貼士頁係 ${p.date}，同賽日 ${date} 唔同，未更新`);return}
  const n=Object.keys(p.byRace).length;if(!n){console.log('冇貼士');return}
  const lines=Object.entries(p.byRace).sort((a,b)=>a[0]-b[0]).map(([k,v])=>`${k}:${JSON.stringify(v)},`).join('\n');
  const block='const ONCC={\n'+lines+'\n};';
  const old=html.match(/const ONCC=\{[\s\S]*?\n\};/)[0];
  if(old===block){console.log('貼士冇變');return}
  html=html.replace(old,()=>block);fs.writeFileSync(HTML,html);
  console.log(`東網貼士：${p.experts} 位專家，${n} 場`);
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main().catch(e=>{console.error(e.stack||e);process.exit(1)});
