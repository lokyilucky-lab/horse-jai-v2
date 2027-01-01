// 輸出 "F"＝而家喺任何一場 T-3…開跑後 1 分鐘內（大票房每 10 秒拎）；否則輸出建議 sleep 秒數（最多 120，唔會瞓過 T-5）
import fs from 'node:fs';
import {snapAge} from './lb_age.mjs';
let OFFS={};try{OFFS=JSON.parse(fs.readFileSync(new URL('../data/off/'+((fs.readFileSync(new URL('../index.html',import.meta.url),'utf8').match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1])+'.json',import.meta.url),'utf8'))}catch(e){}
const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8');
const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1];
const re=/\{n:(\d+),time:'(\d{2}:\d{2})'/g;let m,best=1e9;
while((m=re.exec(html))){const d=(Date.parse(`${date}T${m[2]}:00+08:00`)-Date.now())/60000;
  if(OFFS[m[1]]&&OFFS[m[1]].off)continue;   // 馬會已停止投注＝開跑，唔使再拎
  if(d<-1&&d>=-8){console.log('F');process.exit(0)}   // 過咗牌示時間，但馬會未出 STOP_SELL（未真正開跑）→ 繼續，以馬會停止投注為準（最多到 +8 分鐘）
  if(d<=3&&d>=-1){console.log('F');process.exit(0)}
  if(d>3)best=Math.min(best,(d-3)*60)}
console.log(Math.max(15,Math.min(120,Math.floor(best))));
