// 讀馬會賽果頁（localresults），將已完場嘅頭 4 名（按名次）寫入 index.html 嘅 RESULTS，騎師王積分由頁面自動重計
// 用法：node scripts/fetch_results.mjs        （日期、場地讀自 index.html）
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const HTML=path.join(ROOT,'index.html');
const KEYS=['SNAP_TIME','SNAP','PLACE_PRESET','PRESET','POOL_ODDS','POOL_INV','BIGMONEY','MONEYDETAIL','ADVICE','RESULTS'];
const txt=s=>s.replace(/<[^>]+>/g,' ').replace(/&nbsp;/g,' ').replace(/&amp;/g,'&').replace(/\s+/g,' ').trim();
export function parseResults(h){
  const k=h.indexOf('名次');if(k<0)return null;
  const tb=h.slice(h.lastIndexOf('<table',k),h.indexOf('</table>',k));
  const out=[];
  for(const tr of tb.match(/<tr[\s\S]*?<\/tr>/gi)||[]){
    const c=(tr.match(/<t[dh][\s\S]*?<\/t[dh]>/gi)||[]).map(txt);
    if(c.length>=4&&/^\d+$/.test(c[0])&&/^\d+$/.test(c[1]))out.push({pos:+c[0],no:+c[1],jockey:c[3]});
  }
  return out;
}
async function main(){
  let html=fs.readFileSync(HTML,'utf8');
  const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1],venue=(html.match(/venue:'(ST|HV)'/)||[])[1];
  const nraces=(html.match(/\n\{n:\d+,time:/g)||[]).length||12;
  const s=html.indexOf('/*ODDS_START*/'),e=html.indexOf('/*ODDS_END*/');
  const d=new Function(html.slice(s+14,e)+`\nreturn {${KEYS.join(',')}};`)();
  for(const k of KEYS)if(d[k]==null)d[k]=k==='SNAP_TIME'?'':{};
  let changed=0;
  for(let n=1;n<=nraces;n++){
    if(d.RESULTS[n]&&d.RESULTS[n].length>=4)continue;
    let rows;
    try{const r=await fetch(`https://racing.hkjc.com/zh-hk/local/information/localresults?racedate=${date.replace(/-/g,'/')}&Racecourse=${venue}&RaceNo=${n}`,{headers:{'user-agent':'Mozilla/5.0'}});if(!r.ok)continue;rows=parseResults(await r.text())}catch(er){console.log('R'+n,er.message);continue}
    if(!rows||rows.length<4)continue;
    rows.sort((a,b)=>a.pos-b.pos);
    d.RESULTS[n]=rows.slice(0,4).map(x=>x.no);changed++;
    console.log(`R${n} 賽果 ${d.RESULTS[n].join('-')}`);
  }
  if(!changed){console.log('冇新賽果');return}
  const inner=KEYS.map(k=>`const ${k}=${JSON.stringify(d[k])};`).join('\n');
  html=html.slice(0,s)+'/*ODDS_START*/\n'+inner+'\n/*ODDS_END*/'+html.slice(e+12);
  fs.writeFileSync(HTML,html);
  spawnSync(process.execPath,[path.join(ROOT,'scripts','build_api.js')],{cwd:ROOT});
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main().catch(e=>{console.error(e.stack||e);process.exit(0)});
