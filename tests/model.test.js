const src=require('./extract_model.js');
const assert=require('assert');
const pkg=require('../package.json');
assert.strictEqual(pkg.name,'libby-horsejai');
const api=new Function(src+`;return {RACES,DEFAULTS,JOCKEY_PRIOR,SNAP,modelRace,drawEffect,parseOdds,raceMs,hk,cardJson,parseRegression,officialCold}`)();
const {RACES,DEFAULTS,JOCKEY_PRIOR,SNAP,modelRace,drawEffect,parseOdds,raceMs,hk,cardJson,parseRegression,officialCold}=api;
assert.strictEqual(DEFAULTS.bReg,0);
// 1. 每場勝率總和為 1（有／無賠率）
const odds={};RACES.forEach(r=>Object.entries(SNAP[r.n]).forEach(([k,v])=>odds[r.n+'-'+k]=v));
for(const o of [{},odds])RACES.forEach(r=>{
  const m=modelRace(r,{...DEFAULTS},{...JOCKEY_PRIOR},o,{});
  assert(Math.abs(m.rows.reduce((a,x)=>a+x.p,0)-1)<1e-9,'R'+r.n+' prob sum');
});
// 2. 檔位統計落在合理範圍
assert.strictEqual(drawEffect(4,1),null);// 跑馬地檔位表未載入，用通用檔位公式
// 3. T-6 / T-2 時間
assert.strictEqual(hk(raceMs('12:30')-360000),'12:24');
assert.strictEqual(hk(raceMs('12:30')-120000),'12:28');
// 4. 貼上賠率解析
const p=parseOdds('第 5 場\n1 劍飛聲 8 135 楊明綸 告東尼 30 7.9\n5 睿智多寶 6 125 周俊樂 (-2) 黎昭昇 12 4.9');
assert.strictEqual(p.race,5);
// 5. 排位匯出同迴歸三甲載入。權重 0 唔改勝率；其他場次唔受影響。
const card=cardJson();
assert.strictEqual(card.model,'libby-horsejai-card');
assert.strictEqual(card.venue,'ST');
assert.strictEqual(card.date,'2026-11-14');
assert.strictEqual(card.races.length,11);
assert.strictEqual(card.races[0].runners.length,RACES[0].R.length);
assert.strictEqual(card.races[0].runners[0].name,'全能勇士');
assert.strictEqual(card.races[0].runners[0].odds,SNAP[1][1]);
assert.strictEqual(card.races[2].runners.find(h=>h.no===10).name,'不勞而獲');
assert.strictEqual(officialCold(2,5).name,'籐王駒');
assert.strictEqual(officialCold(2,5).rule,7);
assert.strictEqual(officialCold(4,6).name,'喜豐年');
assert.strictEqual(officialCold(4,6).rule,4);
assert.ok(officialCold(4,6).reason.includes('減至54分新低'));
assert.strictEqual(officialCold(11,2).name,'仁心星');
assert.strictEqual(officialCold(11,2).rule,1);
assert.ok(officialCold(11,2).reason.includes('友瑩仁'));
assert.strictEqual(officialCold(2,1),null);
assert.strictEqual(card.races[7].race,8);
assert.strictEqual(card.races[7].cls,4);
const custom=cardJson({'1-1':99});
assert.strictEqual(custom.races[0].runners[0].odds,99);
const cleared=cardJson({'1-2':5.7});
assert.strictEqual(cleared.races[0].runners[0].odds,null);
assert.strictEqual(cleared.races[0].runners[1].odds,5.7);
const reg=parseRegression({model:'libby-horsejai-logistic-top3',races:[{race:1,runners:[{no:1,p_top3:0.62,pm:1.4},{no:2,p_top3:0.2}]}]});
assert.strictEqual(reg[1][1],0.62);
const flat=parseRegression({races:{'3':{'4':0.3,'5':0.1}}});
assert.strictEqual(flat[3][4],0.3);
assert.throws(()=>parseRegression({}),/races/);
assert.throws(()=>parseRegression({races:[]}),/p_top3/);
const base1=modelRace(RACES[0],{...DEFAULTS},{...JOCKEY_PRIOR},odds,{});
const zero1=modelRace(RACES[0],{...DEFAULTS},{...JOCKEY_PRIOR},odds,{},reg);
assert(Math.abs(base1.rows[0].p-zero1.rows[0].p)<1e-12,'bReg 0 leaves win probs');
assert.strictEqual(zero1.rows.find(r=>r.num===1).pTop3,0.62);
assert.strictEqual(zero1.hasReg,true);
const tilt=modelRace(RACES[0],{...DEFAULTS,bReg:0.8},{...JOCKEY_PRIOR},odds,{},reg);
assert(Math.abs(tilt.rows.reduce((a,x)=>a+x.p,0)-1)<1e-9,'reg prob sum');
assert(tilt.rows.find(r=>r.num===1).p>base1.rows.find(r=>r.num===1).p,'higher top3 lifts win prob');
const r2a=modelRace(RACES[1],{...DEFAULTS},{...JOCKEY_PRIOR},odds,{});
const r2b=modelRace(RACES[1],{...DEFAULTS,bReg:0.8},{...JOCKEY_PRIOR},odds,{},reg);
assert(Math.abs(r2a.rows[0].p-r2b.rows[0].p)<1e-12,'other races stay put');
assert.strictEqual(r2b.hasReg,false);
console.log('all tests passed');
