// 由 index.html 生成 api/latest.json，俾外部 bot（例如 Grok）讀取。
// 用法：node scripts/build_api.js
const fs=require('fs'),path=require('path');
const root=path.join(__dirname,'..');
const html=fs.readFileSync(path.join(root,'index.html'),'utf8');
const js=html.split('<script>')[1].split('</script>')[0];
const pre=js.split('/*UI*/')[0];const all=html.split('\n');
const s=all.findIndex(l=>l.startsWith('let state='));
const e=all.findIndex(l=>l.startsWith('// HKJC 騎練配對'));
const api=new Function(pre+'\n'+all.slice(s,e).join('\n')+
 ';return {RACES,DEFAULTS,JOCKEY_PRIOR,SNAP,SNAP_TIME,PRESET,PLACE_PRESET,BIGMONEY,RESULTS,MONEYDETAIL,ADVICE,POOL_ODDS,POOL_INV,COLD_OFFICIAL,COLD_RULES,officialCold,raceCold,modelRace,raceBets}')();
let REFLECT={};
const ri=html.indexOf('const REFLECT=');
if(ri>=0){const body=html.slice(ri+'const REFLECT='.length,html.indexOf('\n};',ri)+3);REFLECT=new Function('return '+body)()}
const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d\d-\d\d)T/)||[])[1];
const venue=(html.match(/venue:'(\w+)'/)||[])[1];
const pct=x=>Math.round(x*1000)/10;
const races=api.RACES.map(r=>{
  const snaps=Object.assign(api.SNAP[r.n]?{[api.SNAP_TIME]:api.SNAP[r.n]}:{},api.PRESET[r.n]||{});
  const sk=x=>(/^\d\d:\d\d$/.test(x)?'1':'0')+x;const keys=Object.keys(snaps).sort((a,b)=>sk(a)<sk(b)?-1:1);const k=keys[keys.length-1];const win=snaps[k]||{};
  const prev=keys.length>1?snaps[keys[keys.length-2]]:null;
  const odds={};Object.entries(win).forEach(([h,v])=>odds[r.n+'-'+h]=v);
  const m=api.modelRace(r,{...api.DEFAULTS},{...api.JOCKEY_PRIOR},odds,{});
  const cold=api.raceCold(m);
  const b=api.raceBets(m,{...api.DEFAULTS});
  const bm=api.BIGMONEY[r.n]||null;
  const moneyRank=bm?Object.entries(bm).sort((x,y)=>y[1]-x[1]).map(([h,v])=>({no:+h,amount_k:v})):null;
  const place=(api.PLACE_PRESET||{})[r.n]||{};
  const movers=prev?Object.keys(win).filter(h=>prev[h]&&win[h]).map(h=>({no:+h,from:prev[h],to:win[h],pct:Math.round((win[h]/prev[h]-1)*100)})).sort((x,y)=>Math.abs(y.pct)-Math.abs(x.pct)).slice(0,3):[];
  const res=api.RESULTS[r.n]||null;const rf=REFLECT[r.n]||null;
  const md=(api.MONEYDETAIL||{})[r.n]||null;
  const qpl=b.out.find(o=>/位置Q/.test(o.type)&&o.cost>0);
  const qin=b.out.find(o=>/^連贏/.test(o.type)&&o.cost>0);
  const adv=(api.ADVICE||{})[r.n]||(qpl||qin?{t:k,main:qpl?`${qpl.type} ${qpl.desc} · HK$${qpl.cost}`:'',extra:qin?`${qin.type} ${qin.desc} · HK$${qin.cost}`:'',why:'由最新賠率快照嘅模型組合產生，未經人手覆核'}:null);
  const wan=k=>k==null?'':(k/10).toFixed(1);
  const table=['| # | 馬號 | 馬名 | 騎師 | 獨贏 | 位置 | 模型% | 大飛(萬) | 獨贏飛 | 位置飛 |','|---|---|---|---|---|---|---|---|---|---|']
    .concat(m.top.map((x,i)=>`| ${i+1} | ${x.num} | ${x.name} | ${x.jock} | ${x.odds??''} | ${place[x.num]??''} | ${pct(x.p)} | ${wan(bm&&bm[x.num])} | ${wan(md&&md.w[x.num])} | ${wan(md&&md.p[x.num])} |`)).join('\n');
  return {race:r.n,time:r.time,dist:r.dist,cls:r.cls,
    advice:adv,
    money_detail:md?{as_of:md.t,win_k:md.w,place_k:md.p,latest_tickets:md.latest}:null,
    table_md:table,
    status:res?'finished':'upcoming',
    odds_snapshot:k,snapshots:keys,
    cold_horses:Object.entries(cold).map(([no,marks])=>({no:+no,name:(m.top.find(x=>x.num===+no)||{}).name||'',source:marks[0].source,rule:marks[0].rule,label:marks[0].label,reason:marks[0].reason})),
    runners:m.top.map((x,i)=>({rank:i+1,no:x.num,name:x.name,jockey:x.jock,trainer:x.trn,draw:x.draw,win_odds:x.odds??null,place_odds:place[x.num]??null,model_win_pct:pct(x.p),form_score:x.score,cold:(cold[x.num]||[])[0]||null})),
    biggest_movers:movers,
    big_money_rank:moneyRank,
    bets:b.out.filter(o=>!/^獨贏/.test(o.type)).sort((x,y)=>(/位置Q/.test(x.type)?0:/四連環/.test(x.type)?1:2)-(/位置Q/.test(y.type)?0:/四連環/.test(y.type)?1:2)).map(o=>({type:o.type,desc:o.desc,cost:o.cost,model_hit_pct:o.hit?pct(o.hit):null})),
    pool_investment:(api.POOL_INV||{})[r.n]||null,
    pool_odds:(api.POOL_ODDS||{})[r.n]||null,
    result:res,reflection:rf};
});
const out={app:'libby-horsejai',date,venue,generated_at:new Date().toISOString(),
  note:'模型勝率以市場賠率為底，900 場回測未證明贏到市場。只供參考，唔係投注建議。',races};
fs.writeFileSync(path.join(root,'api','latest.json'),JSON.stringify(out,null,1));
console.log('api/latest.json',races.length,'races; latest snapshot R'+races.filter(x=>x.snapshots.length>1).map(x=>x.race).join(','));
