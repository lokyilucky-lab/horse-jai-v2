// 讀馬會排位表頁頭嘅開跑時間；比頁面（index.html）遲就改頁面（延遲開跑只會推遲，唔會提早）
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const HTML=path.join(ROOT,'index.html');
export const parseTime=h=>{const t=h.replace(/<[^>]+>/g,' ').replace(/&nbsp;/g,' ').replace(/\s+/g,' ');const m=t.match(/星期.,\s*(?:沙田|跑馬地),\s*(\d{1,2}:\d{2})/);return m?m[1].padStart(5,'0'):null};
async function main(){
  let html=fs.readFileSync(HTML,'utf8');
  const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1],venue=(html.match(/venue:'(ST|HV)'/)||[])[1];
  const times={};const re=/\n\{n:(\d+),time:'(\d{2}:\d{2})'/g;let m;while((m=re.exec(html)))times[+m[1]]=m[2];
  const changed=[];
  for(const [n,cur] of Object.entries(times)){
    if(Date.now()>Date.parse(`${date}T${cur}:00+08:00`)+30*60e3)continue;   // 已完場
    if(process.env.FAST&&Date.parse(`${date}T${cur}:00+08:00`)-Date.now()>12*60e3)continue;   // 快模式只查 12 分鐘內開跑嘅場次
    let t;try{const r=await fetch(`https://racing.hkjc.com/zh-hk/local/information/racecard?racedate=${date.replace(/-/g,'/')}&Racecourse=${venue}&RaceNo=${n}`,{headers:{'user-agent':'Mozilla/5.0'}});if(!r.ok)continue;t=parseTime(await r.text())}catch(e){continue}
    if(t&&t>cur){html=html.replace(`\n{n:${n},time:'${cur}'`,`\n{n:${n},time:'${t}'`);changed.push(`R${n} ${cur}→${t}`)}
  }
  if(changed.length){fs.writeFileSync(HTML,html);console.log('開跑時間更新：'+changed.join('、'))}else console.log('開跑時間冇變');
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main().catch(e=>{console.error(e.message);process.exit(0)});
