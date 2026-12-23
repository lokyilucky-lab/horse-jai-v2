// 將瀏覽器由星島「贏跑網」讀到嘅獨贏／位置賠率同大票房寫入 index.html 嘅 ODDS 區塊。
// 用法：node scripts/apply_live.mjs live.json
// live.json：{race, time:'HH:MM', updated:'2026/11/14 13:15', win:{no:odds}, pla:{no:odds},
//             big:[[time,'1-5','Q',99], ...]}   // 金額單位：千元
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const HTML=path.join(ROOT,'index.html');
const KEYS=['SNAP_TIME','SNAP','PLACE_PRESET','PRESET','POOL_ODDS','POOL_INV','BIGMONEY','MONEYDETAIL','ADVICE','RESULTS'];
const fail=m=>{console.error(m);process.exit(1)};

const live=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const race=String(live.race);
if(!/^\d{1,2}$/.test(race)) fail('race missing');
if(!/^\d\d:\d\d$/.test(live.time||'')) fail('time must be HH:MM');

let html=fs.readFileSync(HTML,'utf8');
const s=html.indexOf('/*ODDS_START*/'),e=html.indexOf('/*ODDS_END*/');
if(s<0||e<0) fail('missing ODDS markers');
const d=new Function(html.slice(s+14,e)+`\nreturn {${KEYS.join(',')}};`)();
for(const k of KEYS) if(d[k]==null) d[k]=k==='SNAP_TIME'?'':{};

const nWin=Object.keys(live.win||{}).length;
if(nWin){
  if(nWin<5) fail('WIN odds too short');
  d.PRESET[race]=Object.assign({},d.PRESET[race],{[live.time]:live.win});
}
if(Object.keys(live.pla||{}).length) d.PLACE_PRESET[race]=live.pla;

if(live.agg&&live.agg.tot){
  const a=live.agg;
  d.BIGMONEY[race]=a.tot;
  d.MONEYDETAIL[race]={t:`${live.time}（星島大票房 ${a.n||'?'} 張，更新 ${a.h||live.updated||'—'}；Q／PQ 計入每隻腳）`,w:a.w||{},p:a.p||{},q:a.q||{},pq:a.pq||{},big:a.big||[],latest:a.latest||[]};
}else if(Array.isArray(live.big)&&live.big.length){
  const tot={},w={},p={};
  for(const [,sel,type,amt] of live.big){
    const legs=String(sel).split('-');
    for(const h of legs){tot[h]=(tot[h]||0)+amt}
    if(type==='W') w[legs[0]]=(w[legs[0]]||0)+amt;
    if(type==='PLA') p[legs[0]]=(p[legs[0]]||0)+amt;
  }
  const r1=o=>Object.fromEntries(Object.entries(o).map(([k,v])=>[k,Math.round(v)]));
  d.BIGMONEY[race]=r1(tot);
  d.MONEYDETAIL[race]={t:`${live.time}（星島大票房，更新 ${live.updated||'—'}；Q／PQ 計入每隻腳）`,w:r1(w),p:r1(p),
    latest:live.big.slice(0,8).map(([t,sel,type,amt])=>`${t} ${sel}${type} ${amt}`)};
}

const inner=KEYS.map(k=>`const ${k}=${JSON.stringify(d[k])};`).join('\n');
html=html.slice(0,s)+'/*ODDS_START*/\n'+inner+'\n/*ODDS_END*/'+html.slice(e+12);
fs.writeFileSync(HTML,html);
const b=spawnSync(process.execPath,[path.join(ROOT,'scripts','build_api.js')],{cwd:ROOT,encoding:'utf8'});
if(b.status!==0){process.stderr.write(b.stdout+b.stderr);fail('build_api failed')}
console.log(`R${race} ${live.time}: WIN ${nWin}, PLA ${Object.keys(live.pla||{}).length}, 大票房 ${(live.big||[]).length} 張`);
