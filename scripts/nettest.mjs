// GitHub Actions 網絡測試：睇下 GitHub 伺服器讀唔讀到馬會／東網／星島（結果寫入 data/nettest.txt）
import fs from 'node:fs';
import {parseOncc} from './update_odds_oncc.mjs';
const out=[];const log=s=>{console.log(s);out.push(s)};
const T=async(name,fn)=>{try{log(`${name}: ${await fn()}`)}catch(e){log(`${name}: ERROR ${e.message}`)}};
const src=fs.readFileSync(new URL('./update_odds.mjs',import.meta.url),'utf8');
const q=src.match(/export const horseQuery = `([\s\S]*?)`;/)[1];
await T('HKJC GraphQL 11/18 HV (repo horseQuery)',async()=>{
  const r=await fetch('https://info.cld.hkjc.com/graphql/base/',{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/json','Origin':'https://bet.hkjc.com','Referer':'https://bet.hkjc.com/','User-Agent':'Mozilla/5.0 (compatible; libby-horsejai/1.0)'},body:JSON.stringify({query:q,variables:{date:'2026-11-18',venueCode:'HV'}})});
  const t=await r.text();let n='';try{const j=JSON.parse(t);const m=j.data&&j.data.raceMeetings&&j.data.raceMeetings[0];n=m?` races=${m.races.length} r1runners=${m.races[0].runners.length}`:' (no meeting) '+JSON.stringify(j.errors||'').slice(0,120)}catch{}
  return `HTTP ${r.status} len=${t.length}${n} ${t.slice(0,100).replace(/\s+/g,' ')}`});
await T('HKJC 排位表 HTML 11/18 HV R1',async()=>{const r=await fetch('https://racing.hkjc.com/zh-hk/local/information/racecard?racedate=2026/11/18&Racecourse=HV&RaceNo=1',{headers:{'user-agent':'Mozilla/5.0'}});const t=await r.text();return `HTTP ${r.status} len=${t.length} 有排位表=${/馬匹編號/.test(t)}`});
await T('東網 賠率頁 R1',async()=>{const r=await fetch('https://racing.on.cc/racing/rat/current/rjrata0001x0.html',{headers:{'user-agent':'Mozilla/5.0'}});const t=new TextDecoder('big5').decode(await r.arrayBuffer());const p=parseOncc(t);return `HTTP ${r.status} len=${t.length} date=${p.date} race=${p.race} win=${Object.keys(p.win).length} pla=${Object.keys(p.pla).length}`});
await T('東網 賠率頁 R2 (網址格式)',async()=>{const r=await fetch('https://racing.on.cc/racing/rat/current/rjrata0002x0.html',{headers:{'user-agent':'Mozilla/5.0'}});const t=new TextDecoder('big5').decode(await r.arrayBuffer());const p=parseOncc(t);return `HTTP ${r.status} date=${p.date} race=${p.race} win=${Object.keys(p.win).length}`});
await T('星島 liveBet API R1',async()=>{const r=await fetch('https://racing.stheadline.com/api/liveBet/latest?raceNo=1',{headers:{'user-agent':'Mozilla/5.0','accept':'application/json'}});const t=await r.text();return `HTTP ${r.status} len=${t.length} ${t.slice(0,80)}`});
fs.mkdirSync('data/samples',{recursive:true});
await T('日本盃 來源',async()=>{const U=[
['jc_pdf','https://consvc.hkjc.com/-/media/Sites/JCRW/FormGuide/Simulcast/25_26/20261129/OSC20261129_starter_S1_all.pdf'],
['jc_racecard','https://racing.hkjc.com/zh-hk/local/information/racecard?racedate=2026/11/29&Racecourse=S1&RaceNo=1'],
['jc_overseas','https://racing.hkjc.com/zh-hk/overseas/simulcast_fixture'],
['jc_news','https://racingnews.hkjc.com/chinese/2026/11/25/%E5%86%AC%E7%9B%A1%E9%8C%A6%E6%A8%99%E8%B3%BD%E9%A6%AC%E6%97%A5%E5%A4%8F%E5%AD%A3%E7%9B%83%E8%B3%BD%E9%A6%AC%E6%97%A5%E5%8F%8A%E6%97%A5%E6%9C%AC%E7%9B%83%E8%B6%8A%E6%B4%8B%E8%BD%89%E6%92%AD%E4%BE%86/'],
['jra_jc','https://www.jra.go.jp/keiba/overseas/'],
['netkeiba_card','https://race.netkeiba.com/race/shutuba.html?race_id=202605050812'],
['netkeiba_odds','https://race.netkeiba.com/api/api_get_jra_odds.html?race_id=202605050812&type=1&action=init'],
['oncc_jc','https://racing.on.cc/racing/rat/current/rjrata0001x0.html'],
['stheadline_jc','https://www.stheadline.com/api/liveBet/latest?raceNo=1&type=S1']];
const o=[];for(const [k,u] of U){try{const r=await fetch(u,{headers:{'user-agent':'Mozilla/5.0'},redirect:'follow'});const b=Buffer.from(await r.arrayBuffer());fs.writeFileSync(`data/samples/jc_${k}.${k==='jc_pdf'?'pdf':'html'}`,b);o.push(`${k} ${r.status} ${b.length}`)}catch(e){o.push(`${k} ERR ${e.message}`)}}return o.join('; ')});
await T('日本 netkeiba 2',async()=>{const B='https://race.netkeiba.com/api/api_get_jra_odds.html?race_id=202605050812&action=init&type=';
const U=[['db_horse','https://db.netkeiba.com/horse/2021105521/'],['res_2025','https://race.netkeiba.com/race/result.html?race_id=202505050812'],['odds_t1','https://race.netkeiba.com/api/api_get_jra_odds.html?race_id=202605050812&action=init&type=1'],['odds_t4',B+'4'],['odds_t5',B+'5'],['odds_t6',B+'6'],['odds_t7',B+'7'],['odds_oldfmt','https://race.netkeiba.com/odds/index.html?type=b5&race_id=202605050812&housiki=c0'],['shutuba_past','https://race.netkeiba.com/race/shutuba_past.html?race_id=202605050812']];
const o=[];for(const [k,u] of U){try{const r=await fetch(u,{headers:{'user-agent':'Mozilla/5.0'}});const b=Buffer.from(await r.arrayBuffer());fs.writeFileSync(`data/samples/jp_${k}.html`,b);o.push(`${k} ${r.status} ${b.length}`)}catch(e){o.push(`${k} ERR ${e.message}`)}}return o.join('; ')});
await T('澳洲來源',async()=>{const U=[
['hk_os_summary','https://racing.hkjc.com/zh-hk/overseas/race-summary'],
['hk_os_summary2','https://racing.hkjc.com/zh-hk/overseas/race-summary?RaceDate=20261128&Racecourse=S1&raceno=2'],
['hk_os_odds','https://racing.hkjc.com/zh-hk/overseas/odds?RaceDate=20261128&Racecourse=S1&raceno=2'],
['tab_meetings','https://api.beta.tab.com.au/v1/tab-info-service/racing/dates/2026-11-28/meetings?jurisdiction=NSW'],
['tab_race','https://api.beta.tab.com.au/v1/tab-info-service/racing/dates/2026-11-28/meetings/R/ASC/races/2?jurisdiction=NSW&fixedOdds=true'],
['racingcom','https://www.racing.com/form/2026-11-28/ascot/race/2'],
['punters','https://www.punters.com.au/api/web/public/Races/getRace/?meetingId=0&raceNo=2']];
const o=[];for(const [k,u] of U){try{const r=await fetch(u,{headers:{'user-agent':'Mozilla/5.0','accept':'application/json,text/html'}});const b=Buffer.from(await r.arrayBuffer());fs.writeFileSync(`data/samples/au_${k}.html`,b);o.push(`${k} ${r.status} ${b.length}`)}catch(e){o.push(`${k} ERR ${e.message}`)}}return o.join('; ')});
await T('存樣本 賽果',async()=>{const o=[];for(const [d,v,n] of [['2026/11/18','HV',1],['2026/11/18','HV',9],['2026/11/14','ST',1]]){const r=await fetch(`https://racing.hkjc.com/zh-hk/local/information/localresults?racedate=${d}&Racecourse=${v}&RaceNo=${n}`,{headers:{'user-agent':'Mozilla/5.0'}});const t=await r.text();fs.writeFileSync(`data/samples/results_${d.replace(/\//g,'')}_${v}_R${n}.html`,t);o.push(`${d} ${v} R${n} ${r.status} len=${t.length}`)}return o.join('; ')});
await T('存樣本 排位表',async()=>{const get=async u=>{const r=await fetch(u,{headers:{'user-agent':'Mozilla/5.0'}});return {s:r.status,u:r.url,t:await r.text()}};
  const a=await get('https://racing.hkjc.com/zh-hk/local/information/racecard');fs.writeFileSync('data/samples/racecard_default.html',a.t);
  const b=await get('https://racing.hkjc.com/zh-hk/local/information/racecard?racedate=2026/11/18&Racecourse=HV&RaceNo=1');fs.writeFileSync('data/samples/racecard_1118_R1.html',b.t);
  const c=await get('https://racing.hkjc.com/zh-hk/local/information/racecard?racedate=2026/11/18&Racecourse=HV&RaceNo=2');fs.writeFileSync('data/samples/racecard_1118_R2.html',c.t);
  return `default ${a.s} ${a.u} len=${a.t.length}; R1 len=${b.t.length}; R2 len=${c.t.length}`});
await T('樣本 11/14 ST',async()=>{let o=[];for(const n of [2,5,9]){const r=await fetch(`https://racing.hkjc.com/zh-hk/local/information/racecard?racedate=2026/11/14&Racecourse=ST&RaceNo=${n}`,{headers:{'user-agent':'Mozilla/5.0'}});const t=await r.text();fs.writeFileSync(`data/samples/racecard_1114_R${n}.html`,t);o.push(n+':'+r.status+'/'+t.length)}return o.join(' ')});
await T('樣本 東網貼士／試閘',async()=>{let o=[];
  const L=[['oncc_fav0201','https://racing.on.cc/racing/fav/current/rjfavf0201x0.html',1],['oncc_fav0401','https://racing.on.cc/racing/fav/current/rjfavf0401x0.html',1],['oncc_fav0301','https://racing.on.cc/racing/fav/current/rjfavf0301x0.html',1],['oncc_fav0101','https://racing.on.cc/racing/fav/current/rjfavf0101x0.html',1],['hkjc_btresult','https://racing.hkjc.com/zh-hk/local/information/btresult',0]];
  for(const [f,u,big5] of L){try{const r=await fetch(u,{headers:{'user-agent':'Mozilla/5.0'}});const b=await r.arrayBuffer();const t=big5?new TextDecoder('big5').decode(b):new TextDecoder().decode(b);fs.writeFileSync(`data/samples/${f}.html`,t);o.push(f+':'+r.status+'/'+t.length)}catch(e){o.push(f+':ERR '+e.message)}}
  return o.join(' ')});
fs.mkdirSync('data',{recursive:true});fs.writeFileSync('data/nettest.txt',out.join('\n')+'\n');
