// 日本盃（馬會越洋轉播 S1-1）自動更新：讀 netkeiba 出賽表／近績／血統、獨贏·複勝·ワイド(=位置Q) 賠率、賽果，
// 寫入 index.html：RACES 第 12 場（{jp:1,...}）、JPINFO、同 ODDS 區塊（SNAP/PLACE_PRESET/PRESET/POOL_ODDS/RESULTS 嘅 '12'）。
// 用法：node scripts/fetch_japan.mjs   （冇網或者出錯唔會搞亂其他場）
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const HTML=path.join(ROOT,'index.html');
const KEYS=['SNAP_TIME','SNAP','PLACE_PRESET','PRESET','POOL_ODDS','POOL_INV','BIGMONEY','MONEYDETAIL','ADVICE','RESULTS'];
const RACE_ID='202605050812', JP_DATE='2026-11-29', JP_TIME='14:40', N='12';
const UA={'user-agent':'Mozilla/5.0'};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const txt=s=>(s||'').replace(/<[^>]+>/g,' ').replace(/&nbsp;/g,' ').replace(/&amp;/g,'&').replace(/\s+/g,' ').trim();
async function get(u){
  const r=await fetch(u,{headers:UA});if(!r.ok)throw new Error(u+' '+r.status);
  const b=Buffer.from(await r.arrayBuffer());let s=b.toString('utf8');
  if((s.match(/�/g)||[]).length>20)s=new TextDecoder('euc-jp').decode(b);
  return s;
}
function hkt(){const d=new Date(Date.now()+8*3600e3);return {date:d.toISOString().slice(0,10),hm:d.toISOString().slice(11,16)}}
// 馬名／練馬師＝馬會官方中文名（racingnews 2026-11-23 報名名單）；騎師部分暫譯；冇對應就保留原文
const M_H={'ヘデントール':'拯救者','コスモキュランダ':'宇宙雨林','メイショウタバル':'名將田原','クロワデュノール':'北十字星','シェイクユアハート':'撼動你心','マスカレードボール':'蒙面舞會','ファイアンクランツ':'祝福花環','オンブズマン':'監察官','カランダガン':'格倫島','ミニーホーク':'劇唱一姐','ヴェルテンベルク':'林森處','テアオ':'鐵驁','アーバンシック':'名城潮流','タガノデュード':'高野俊士','エキサイトバイオ':'振奮寶','ダノンデサイル':'野田分位','ゴリアット':'歌利巨人','エシカルダイヤモンド':'道德美鑽'};
const M_J={'マーカンド':'馬昆','丹内':'丹內祐次','武豊':'武豐','Ｃデムーロ':'C·迪莫羅','古川吉':'古川吉洋','ルメール':'李慕華','モレイラ':'莫雷拉','ビュイック':'巴度','バルザロー':'巴爾薩羅','ムーア':'莫爾','横山典':'橫山典弘','Ｌトーレス':'L·托雷斯','プーシャン':'蒲西安','Ｍデムーロ':'M·迪莫羅','荻野極':'荻野極','戸崎圭':'戶崎圭太','スミヨン':'蘇米榮','坂井':'坂井瑠星'};
const M_T={'木村':'木村哲也','加藤士':'加藤士津八','石橋':'石橋守','斉藤崇':'齊藤崇史','宮':'宮徹','手塚久':'手塚貴久','堀':'堀宣行','ゴスデン':'高仕登及高素德','グラファー':'葛威法','Ａオブライ':'岳伯仁','宮本':'宮本博','サドラー':'薛德拉','武井':'武井亮','今野':'今野貞一','安田':'安田翔伍','マリンズ':'莫威利'};
const M_S={'ルーラーシップ':'王者艦','ステイゴールド':'黃金旅程','アルアイン':'阿爾艾因','ゴールドシップ':'黃金船','フレンチデピュティ':'法蘭西副手','キタサンブラック':'北山黑','ハーツクライ':'心靈呼喚','ドゥラメンテ':'杜拉門特','ディープインパクト':'深度衝擊','シーキングザダイヤ':'尋鑽','スワーヴリチャード':'瑞福理查','ハービンジャー':'先驅者','ヤマカツエース':'山勝王牌','レイデオロ':'雷德奧羅','ゼンノロブロイ':'善諾羅布洛','エピファネイア':'顯靈'};
const M_ST={'逃':'領放','先':'前列','差':'中間追上','追':'後上'};
const tr=(m,x)=>m[x]||x;
const trRest=x=>(x||'').replace(/中(\d+)週/,'隔$1週').replace(/(\d+)ヵ月休養/,'休養$1個月').replace(/連闘/,'連戰').replace(/鉄砲/,'');
const trSex=x=>(x||'').replace(/^セ/,'騸').replace(/(牡|牝|騸)(\d+).*/,'$1$2');
const pts=[100,80,60,45,30,20];
const ptOf=p=>p>=1&&p<=6?pts[p-1]:8;
export function parseCard(h){
  const out={};
  for(const tr of h.match(/<tr\s+class="[^"]*HorseList[\s\S]*?<\/tr>/g)||[]){
    const num=+((tr.match(/<td class="Waku">\s*(\d+)\s*<\/td>/)||[])[1]);if(!num||out[num])continue;
    const waku=+((tr.match(/<td class="Waku\d+">\s*(\d+)/)||[])[1])||null;
    const g=c=>txt((tr.match(new RegExp('class="'+c+'[^"]*"[^>]*>([\\s\\S]*?)</div>'))||[])[1]);
    const name=g("Horse02").replace(/\s+[BＢ]$/,""),sire=g('Horse01'),dam=g('Horse03'),damsire=g('Horse04').replace(/[()（）]/g,'');
    const tr5=g('Horse05').split('・'),stable=tr5[0]||'',trainer=tr5[1]||tr5[0]||'';
    const style=txt((tr.match(/class="kyakusitu">([\s\S]*?)<\/span>/)||[])[1]);
    const rest=txt((tr.match(/class="Horse06[^>]*>([\s\S]*?)<\/div>/)||[])[1]).replace(style,'').trim();
    const jk=(tr.match(/<td class="Jockey">([\s\S]*?)<\/td>/)||[])[1]||'';
    const barei=txt((jk.match(/class="Barei">([\s\S]*?)<\/span>/)||[])[1]);
    const rest2=txt(jk.replace(/<span class="Barei">[\s\S]*?<\/span>/,''));const m=rest2.match(/^(.*?)\s+([\d.]+)$/);
    const jockey=m?m[1].trim():rest2,kg=m?+m[2]:58;
    const past=[];
    for(const p of tr.match(/<td class="Past[^"]*"[\s\S]*?<\/td>/g)||[]){
      const d=g2(p);if(d)past.push(d);
    }
    out[num]={num,waku,name,sire,dam,damsire,stable,trainer,style,rest,sexAge:barei,jockey,kg,past};
  }
  return out;
}
function g2(p){
  const q=c=>txt((p.match(new RegExp('class="'+c+'[^"]*"[^>]*>([\\s\\S]*?)</div>'))||[])[1]);
  const d1=p.match(/<div class="Data01">\s*<span>([\s\S]*?)<\/span>\s*<span class="Num">([\s\S]*?)<\/span>/);
  if(!d1)return null;
  const fin=parseInt(txt(d1[2]),10);
  const nm=txt((p.match(/<div class="Data02">([\s\S]*?)<\/div>/)||[])[1]);
  return {date:txt(d1[1]),pos:Number.isFinite(fin)?fin:null,race:nm,course:q('Data05'),field:q('Data03'),margin:q('Data07')};
}
export function parseJockeys(h){
  const o={};
  for(const tr of h.match(/<tr\s+class="[^"]*HorseList[\s\S]*?<\/tr>/g)||[]){
    const n=+((tr.match(/<td class="Umaban\d* Txt_C">\s*(\d+)/)||[])[1]);
    const j=txt((tr.match(/<td class="Jockey">([\s\S]*?)<\/td>/)||[])[1]);
    if(n&&j)o[n]=j;
  }
  return o;
}
async function oddsApi(type){
  const j=JSON.parse(await get(`https://race.netkeiba.com/api/api_get_jra_odds.html?race_id=${RACE_ID}&action=init&type=${type}`));
  return j&&j.data&&j.data.odds||null;
}
const num=v=>{const x=parseFloat(v);return x>0?x:null};
export function parseResult(h){
  const out=[];
  for(const tr of h.match(/<tr\s+class="[^"]*HorseList[\s\S]*?<\/tr>/g)||[]){
    const rank=parseInt(txt((tr.match(/class="Rank">([\s\S]*?)<\/div>/)||[])[1]),10);if(!rank)continue;
    const tds=tr.match(/<td[\s\S]*?<\/td>/g)||[];const no=parseInt(txt(tds[2]),10);
    if(no)out.push({pos:rank,no});
  }
  return out.sort((a,b)=>a.pos-b.pos);
}
async function main(){
  let html=fs.readFileSync(HTML,'utf8');
  const pageDate=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1];
  if(pageDate!==JP_DATE){console.log('頁面唔係 '+JP_DATE+' 賽日，跳過日本盃');return}
  const s=html.indexOf('/*ODDS_START*/'),e=html.indexOf('/*ODDS_END*/');
  const d=new Function(html.slice(s+14,e)+`\nreturn {${KEYS.join(',')}};`)();
  for(const k of KEYS)if(d[k]==null)d[k]=k==='SNAP_TIME'?'':{};
  const {date,hm}=hkt();
  const started=Date.now()>=Date.parse(`${JP_DATE}T${JP_TIME}:00+08:00`);
  let changed=false;
  // ---- 出賽表／近績／血統（只喺未開跑或者未有資料先重讀；開跑後凍結）----
  let info=null;
  const hasRace=/\n\{jp:1,n:12,/.test(html);
  if(!started||!hasRace){
    try{
      const card=parseCard(await get(`https://race.netkeiba.com/race/shutuba_past.html?race_id=${RACE_ID}`));
      try{const jk=parseJockeys(await get(`https://race.netkeiba.com/race/shutuba.html?race_id=${RACE_ID}`));for(const [n,j] of Object.entries(jk)){if(card[n]&&j.length>=card[n].jockey.length)card[n].jockey=j}}catch(e){}
      const nos=Object.keys(card).map(Number).sort((a,b)=>a-b);
      if(nos.length>=8){
        info=card;
        const R=nos.map(n=>{const c=card[n];const ps=c.past.map(p=>p.pos).filter(x=>x!=null).slice(0,5);
          let sc=null;if(ps.length){const w=[.3,.25,.2,.15,.1].slice(0,ps.length),sw=w.reduce((a,b)=>a+b,0);sc=Math.round(ps.reduce((a,p,i)=>a+w[i]*ptOf(p),0)/sw)}
          return [n,tr(M_H,c.name),tr(M_J,c.jockey),tr(M_T,c.trainer),n,Math.round(c.kg*2.2046),sc]});
        const line=`{jp:1,n:12,time:'${JP_TIME}',dist:2400,cls:'G1',name:'日本盃',R:${JSON.stringify(R)}},`;
        const infoJs=`/*JP_START*/const JPINFO=${JSON.stringify(Object.fromEntries(nos.map(n=>{const c=card[n];return [n,{jn:c.name,waku:c.waku,sire:tr(M_S,c.sire),damsire:tr(M_S,c.damsire),stable:c.stable,style:tr(M_ST,c.style),rest:trRest(c.rest),sexAge:trSex(c.sexAge),past:c.past.map(p=>({date:p.date,pos:p.pos,race:p.race,course:p.course,field:p.field}))}]})))};/*JP_END*/\n`;
        if(hasRace)html=html.replace(/\n\{jp:1,n:12,[^\n]*\n/,'\n'+line+'\n');
        else html=html.replace(/\n\];\n(\/\*JP_START\*\/[\s\S]*?\/\*JP_END\*\/\n)?const TRIALS=/,'\n'+line+'\n];\n'+infoJs+'const TRIALS=');
        if(hasRace)html=html.replace(/\/\*JP_START\*\/[\s\S]*?\/\*JP_END\*\/\n/,()=>infoJs);
        changed=true;console.log('日本盃出賽表',nos.length,'隻');
      }else console.log('出賽表只有 '+nos.length+' 隻，唔更新');
    }catch(err){console.log('出賽表失敗：'+err.message)}
  }
  // ---- 賠率 ----
  if(!started){
    try{
      const o1=await oddsApi(1);await sleep(400);const o5=await oddsApi(5);await sleep(400);const o4=await oddsApi(4);
      const win={},pla={};
      for(const [k,v] of Object.entries(o1&&o1['1']||{})){const x=num(v[0]);if(x>1)win[+k]=x}
      for(const [k,v] of Object.entries(o1&&o1['2']||{})){const a=num(v[0]),b=num(v[1]);if(a)pla[+k]=Math.round(((a+(b||a))/2)*10)/10}
      const mk=(o,t)=>{const r={};for(const [k,v] of Object.entries(o&&o[t]||{})){const a=num(v[0]),b=num(v[1]);if(!a)continue;r[(+k.slice(0,2))+','+(+k.slice(2))]=Math.round(((a+(b||a))/2)*10)/10}return r};
      if(Object.keys(win).length>=8){
        if(d.SNAP_TIME&&d.SNAP_TIME!==hm&&d.SNAP_TIME<=hm&&d.SNAP[N]&&JSON.stringify(d.SNAP[N])!==JSON.stringify(win)){
          d.PRESET[N]=Object.assign({},d.PRESET[N]);if(!d.PRESET[N][d.SNAP_TIME])d.PRESET[N][d.SNAP_TIME]=d.SNAP[N];
        }
        d.SNAP[N]=win;d.PLACE_PRESET[N]=pla;
        d.POOL_ODDS[N]={QIN:mk(o4,'4'),QPL:mk(o5,'5'),updated:hm};
        d.SNAP_TIME=hm;changed=true;
        console.log(`日本盃賠率 WIN ${Object.keys(win).length} PLA ${Object.keys(pla).length} QPL ${Object.keys(d.POOL_ODDS[N].QPL).length}`);
      }else console.log('日本盃獨贏賠率未齊');
    }catch(err){console.log('賠率失敗：'+err.message)}
  }
  // ---- 賽果（開跑後 4 分鐘起讀）----
  if(Date.now()>=Date.parse(`${JP_DATE}T${JP_TIME}:00+08:00`)+4*60e3&&!(d.RESULTS[N]&&d.RESULTS[N].length>=4)){
    try{
      const rows=parseResult(await get(`https://race.netkeiba.com/race/result.html?race_id=${RACE_ID}`));
      if(rows.length>=4){d.RESULTS[N]=rows.slice(0,4).map(x=>x.no);changed=true;console.log('日本盃賽果 '+d.RESULTS[N].join('-'))}
      else console.log('日本盃賽果未出');
    }catch(err){console.log('賽果失敗：'+err.message)}
  }
  if(!changed){console.log('日本盃冇更新');return}
  const inner=KEYS.map(k=>`const ${k}=${JSON.stringify(d[k])};`).join('\n');
  const s2=html.indexOf('/*ODDS_START*/'),e2=html.indexOf('/*ODDS_END*/');
  html=html.slice(0,s2)+'/*ODDS_START*/\n'+inner+'\n/*ODDS_END*/'+html.slice(e2+12);
  fs.writeFileSync(HTML,html);
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)||process.env.FJ_RUN)main().catch(e=>{console.log("fetch_japan error: "+e.message)});
