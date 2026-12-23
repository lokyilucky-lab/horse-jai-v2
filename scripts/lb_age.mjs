// 該場最近一份大票房存檔嘅「注單快照」距今幾多秒（冇存檔＝Infinity）。快照仲有新更新＝彩池未封，開跑時間過咗都要繼續拎。
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
export function snapAge(date,n){
  const dir=path.join(ROOT,'data','livebet',date);let fl;
  try{fl=fs.readdirSync(dir).filter(f=>f.startsWith(`R${n}-`)).sort()}catch(e){return Infinity}
  if(!fl.length)return Infinity;
  try{const j=JSON.parse(fs.readFileSync(path.join(dir,fl[fl.length-1]),'utf8'));
    const t=Math.max(...(j.data||[]).map(x=>Date.parse(x.snapshotTime)||0));return t?(Date.now()-t)/1000:Infinity}catch(e){return Infinity}
}
