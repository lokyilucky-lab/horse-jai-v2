// 賽前一晚：讀馬會排位表網頁，將 index.html 換成下一個賽日（馬匹、檔位、騎練、近績分、場地、日期），並清走上個賽日嘅賠率／賽果。
// 用法：node scripts/build_card.mjs            （自動搵下一個賽日；上個賽日已過先會換）
//       node scripts/build_card.mjs --date 2026-11-18 --venue HV --force
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const HTML=path.join(ROOT,'index.html');
const UA={'user-agent':'Mozilla/5.0'};
const VN={ST:'沙田',HV:'跑馬地'},VS={ST:'sha-tin',HV:'happy-valley'};
const txt=s=>s.replace(/<[^>]*>/g,' ').replace(/&nbsp;/g,' ').replace(/\s+/g,' ').trim();
const CLS={'第一班':1,'第二班':2,'第三班':3,'第四班':4,'第五班':5};
const SC={1:100,2:80,3:60,4:45,5:30,6:20};
export const formScore=l=>{const v=String(l).split('/').filter(x=>/^\d+$/.test(x)).map(x=>SC[+x]||8);return v.length?Math.round(v.reduce((a,b)=>a+b,0)/v.length):null};

export function parseRacePage(h){
  const head=txt(h.slice(Math.max(0,h.search(/第\s*\d+\s*場\s*-/)),Math.max(0,h.search(/第\s*\d+\s*場\s*-/))+700));
  const m=head.match(/第\s*(\d+)\s*場\s*-\s*(.*?)\s*(\d{4})年(\d{1,2})月(\d{1,2})日[^,]*,\s*[^,]*,\s*(\S+),\s*(\d{1,2}:\d{2})/);
  if(!m)return null;
  const date=`${m[3]}-${m[4].padStart(2,'0')}-${m[5].padStart(2,'0')}`;
  const venue=m[6]==='沙田'?'ST':m[6]==='跑馬地'?'HV':null;
  const dist=+((head.match(/(\d{3,4})米/)||[])[1]||0);
  const cls=CLS[(head.match(/第[一二三四五]班/)||[])[0]]??0;
  const i=h.search(/<td[^>]*>\s*馬匹編號\s*<\/td>/);if(i<0)return null;
  const s=h.lastIndexOf('<tr',i),e=h.indexOf('</table>',i);
  const R=[];
  for(const tr of (h.slice(s,e).match(/<tr[\s\S]*?<\/tr>/gi)||[]).slice(1)){
    const c=(tr.match(/<td[\s\S]*?<\/td>/gi)||[]).map(txt);
    if(c.length<20||!/^\d+$/.test(c[0]))continue;
    R.push([+c[0],c[3],c[6].replace(/\s*\(.*\)/,''),c[9],+c[8]||null,+c[5]||null,formScore(c[1])]);
  }
  return {n:+m[1],name:m[2],date,venue,time:m[7],dist,cls,R};
}

async function get(u){const r=await fetch(u,{headers:UA});if(!r.ok)throw new Error('HTTP '+r.status+' '+u);return r.text()}

async function main(){
  const args=process.argv.slice(2);const arg=k=>{const i=args.indexOf(k);return i>=0?args[i+1]:null};
  const force=args.includes('--force');
  let html=fs.readFileSync(HTML,'utf8');
  const curDate=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1];
  const curVenue=(html.match(/venue:'(ST|HV)'/)||[])[1];
  const today=new Date(Date.now()+8*3600e3).toISOString().slice(0,10);
  let date=arg('--date'),venue=arg('--venue');
  if(!date){
    const d=await get('https://racing.hkjc.com/zh-hk/local/information/racecard');
    const m=d.match(/racedate=(\d{4})\/(\d{2})\/(\d{2})&(?:amp;)?Racecourse=(ST|HV)/);
    if(!m){console.log('搵唔到下一個賽日');process.exit(1)}
    date=`${m[1]}-${m[2]}-${m[3]}`;venue=m[4];
  }
  console.log(`下一個賽日：${date} ${venue}；而家頁面：${curDate} ${curVenue}`);
  if(!force){
    if(date===curDate){console.log('頁面已經係呢個賽日，唔使換');return}
    if(curDate>=today){console.log('而家頁面賽日（'+curDate+'）未過，今次唔換');return}
    if(date<curDate){console.log('下一個賽日比現有頁面舊，唔換');return}
  }
  const races=[];
  for(let n=1;n<=14;n++){
    let p=null;
    try{p=parseRacePage(await get(`https://racing.hkjc.com/zh-hk/local/information/racecard?racedate=${date.replace(/-/g,'/')}&Racecourse=${venue}&RaceNo=${n}`))}catch(e){console.log('R'+n+' '+e.message)}
    if(!p||p.n!==n||p.date!==date||!p.R.length){break}
    races.push(p);
  }
  if(races.length<4){console.log('排位表場次太少（'+races.length+'），唔換');process.exit(1)}
  for(const r of races)if(r.R.length<5||!r.dist||!r.time){console.log('R'+r.n+' 資料唔齊，唔換');process.exit(1)}
  console.log(`讀到 ${races.length} 場，共 ${races.reduce((a,r)=>a+r.R.length,0)} 匹`);
  // 存檔舊頁面
  fs.mkdirSync(path.join(ROOT,'archive'),{recursive:true});
  const ap=path.join(ROOT,'archive',`${curDate}-${VS[curVenue]||curVenue}.html`);
  if(!fs.existsSync(ap))fs.writeFileSync(ap,html);
  // RACES
  const q=s=>"'"+String(s).replace(/\\/g,'\\\\').replace(/'/g,"\\'")+"'";
  const body=races.map(r=>`{n:${r.n},time:'${r.time}',dist:${r.dist},cls:${r.cls},R:[${r.R.map(x=>`[${x[0]},${q(x[1])},${q(x[2])},${q(x[3])},${x[4]},${x[5]},${x[6]}]`).join(',')}]},`).join('\n');
  const a=html.indexOf('const RACES=[\n'),b=html.indexOf('\n];',a);
  if(a<0||b<0)throw new Error('搵唔到 RACES');
  html=html.slice(0,a)+'const RACES=[\n'+body+html.slice(b);
  // 日期、場地
  html=html.replace(/(raceMs=t=>Date\.parse\(')\d{4}-\d{2}-\d{2}(T)/,`$1${date}$2`);
  html=html.replace(/(\n\s*date:')\d{4}-\d{2}-\d{2}(',)/,`$1${date}$2`);
  html=html.replace(/venue:'(ST|HV)'/,`venue:'${venue}'`);
  html=html.replace(/--date \d{4}-\d{2}-\d{2} --venue (ST|HV)/,`--date ${date} --venue ${venue}`);
  const [yy,mm,dd]=date.split('-');
  html=html.replace(/<title>libby-horsejai · (沙田|跑馬地)心水機<\/title>/,`<title>libby-horsejai · ${VN[venue]}心水機</title>`);
  html=html.replace(/<h1>(沙田|跑馬地)心水機<\/h1>/,`<h1>${VN[venue]}心水機</h1>`);
  html=html.replace(/libby-horsejai · (沙田|跑馬地)(日|夜)馬 · [^<]*<\/div>/,`libby-horsejai · ${VN[venue]}${races[0].time>='17:00'?'夜':'日'}馬 · ${+yy}年${+mm}月${+dd}日 · ${races.length}場 · 首場 ${races[0].time}</div>`);
  html=html.replace(/(<div class="meta">[\s\S]*?)<span>第\d+場：[^<]*<\/span>/,'$1');  // 清走上個賽日嘅退出／後備提示
  html=html.replace(/🏇 (沙田|跑馬地) R\$\{n\}/,`🏇 ${VN[venue]} R\${n}`);
  // 清走上個賽日嘅賠率／賽果／取消／退出
  const s0=html.indexOf('/*ODDS_START*/'),e0=html.indexOf('/*ODDS_END*/');
  const inner=["SNAP_TIME=''","SNAP={}","PLACE_PRESET={}","PRESET={}","POOL_ODDS={}","POOL_INV={}","BIGMONEY={}","MONEYDETAIL={}","ADVICE={}","RESULTS={}"].map(x=>'const '+x+';').join('\n');
  html=html.slice(0,s0)+'/*ODDS_START*/\n'+inner+'\n/*ODDS_END*/'+html.slice(e0+12);
  html=html.replace(/const CANCELLED=\{[^\n]*\};/,'const CANCELLED={};').replace(/const SCRATCHED=\{[^\n]*\};/,'const SCRATCHED={};');
  html=html.replace(/const TIPSIDX=\{[^\n]*\};/,'const TIPSIDX={};').replace(/const JKC=\{[^\n]*\};/,"const JKC={t:'',rows:{}};");
  html=html.replace(/const REFLECT=\{[\s\S]*?\n\};/,'const REFLECT={\n};');
  html=html.replace(/const ONCC=\{[\s\S]*?\n\};/,'const ONCC={\n};').replace(/const PANEL=\{[^\n]*\};/,'const PANEL={};').replace(/const RA=\{[^\n]*\};/,'const RA={};');
  html=html.replace(/^const TRIALS=.*$/m,'const TRIALS={};');
  fs.writeFileSync(HTML,html);
  console.log('已換成 '+date+' '+VN[venue]);
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main().catch(e=>{console.error(e.stack||e);process.exit(1)});
