import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import https from 'node:https';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ENDPOINT = 'https://info.cld.hkjc.com/graphql/base/';

export const horseOddsQuery = `query racing($date: String, $venueCode: String, $oddsTypes: [OddsType], $raceNo: Int) {
  raceMeetings(date: $date, venueCode: $venueCode) {
    pmPools(oddsTypes: $oddsTypes, raceNo: $raceNo) {
      id
      status
      sellStatus
      oddsType
      lastUpdateTime
      guarantee
      minTicketCost
      name_en
      name_ch
      leg {
        number
        races
      }
      cWinSelections {
        composite
        name_ch
        name_en
        starters
      }
      oddsNodes {
        combString
        oddsValue
        hotFavourite
        oddsDropValue
        bankerOdds {
          combString
          oddsValue
        }
      }
    }
  }
}`;
export const horsePoolQuery = `query racing($date: String, $venueCode: String, $oddsTypes: [OddsType], $raceNo: Int) {
  raceMeetings(date: $date, venueCode: $venueCode) {
    totalInvestment
    poolInvs: pmPools(oddsTypes: $oddsTypes, raceNo: $raceNo) {
      id
      leg {
        number
        races
      }
      status
      sellStatus
      oddsType
      investment
      mergedPoolId
      lastUpdateTime
    }
  }
}`;
export const horseQuery = `fragment raceFragment on Race {
  id
  no
  status
  raceName_en
  raceName_ch
  postTime
  country_en
  country_ch
  distance
  wageringFieldSize
  go_en
  go_ch
  ratingType
  raceTrack {
    description_en
    description_ch
  }
  raceCourse {
    description_en
    description_ch
    displayCode
  }
  claCode
  raceClass_en
  raceClass_ch
  judgeSigns {
    value_en
  }
}

fragment racingBlockFragment on RaceMeeting {
  jpEsts: pmPools(
    oddsTypes: [WIN, PLA, TCE, TRI, FF, QTT, DT, TT, SixUP]
    filters: ["jackpot", "estimatedDividend"]
  ) {
    leg {
      number
      races
    }
    oddsType
    jackpot
    estimatedDividend
    mergedPoolId
  }
  poolInvs: pmPools(
    oddsTypes: [WIN, PLA, QIN, QPL, CWA, CWB, CWC, IWN, FCT, TCE, TRI, FF, QTT, DBL, TBL, DT, TT, SixUP]
  ) {
    id
    leg {
      races
    }
  }
  penetrometerReadings(filters: ["first"]) {
    reading
    readingTime
  }
  hammerReadings(filters: ["first"]) {
    reading
    readingTime
  }
  changeHistories(filters: ["top3"]) {
    type
    time
    raceNo
    runnerNo
    horseName_ch
    horseName_en
    jockeyName_ch
    jockeyName_en
    scratchHorseName_ch
    scratchHorseName_en
    handicapWeight
    scrResvIndicator
  }
}

query raceMeetings($date: String, $venueCode: String) {
  timeOffset {
    rc
  }
  activeMeetings: raceMeetings {
    id
    venueCode
    date
    status
    races {
      no
      postTime
      status
      wageringFieldSize
    }
  }
  raceMeetings(date: $date, venueCode: $venueCode) {
    id
    status
    venueCode
    date
    totalNumberOfRace
    currentNumberOfRace
    dateOfWeek
    meetingType
    totalInvestment
    country {
      code
      namech
      nameen
      seq
    }
    races {
      ...raceFragment
      runners {
        id
        no
        standbyNo
        status
        name_ch
        name_en
        horse {
          id
          code
        }
        color
        barrierDrawNumber
        handicapWeight
        currentWeight
        currentRating
        internationalRating
        gearInfo
        racingColorFileName
        allowance
        trainerPreference
        last6run
        saddleClothNo
        trumpCard
        priority
        finalPosition
        deadHeat
        winOdds
        jockey {
          code
          name_en
          name_ch
        }
        trainer {
          code
          name_en
          name_ch
        }
      }
    }
    obSt: pmPools(oddsTypes: [WIN, PLA]) {
      leg {
        races
      }
      oddsType
      comingleStatus
    }
    poolInvs: pmPools(
      oddsTypes: [WIN, PLA, QIN, QPL, CWA, CWB, CWC, IWN, FCT, TCE, TRI, FF, QTT, DBL, TBL, DT, TT, SixUP]
    ) {
      id
      leg {
        number
        races
      }
      status
      sellStatus
      oddsType
      investment
      mergedPoolId
      lastUpdateTime
    }
    ...racingBlockFragment
    pmPools(oddsTypes: []) {
      id
    }
    jkcInstNo: foPools(oddsTypes: [JKC], filters: ["top"]) {
      instNo
    }
    tncInstNo: foPools(oddsTypes: [TNC], filters: ["top"]) {
      instNo
    }
  }
}`;

function fail(msg){
  console.error(msg);
  process.exit(1);
}

function parseArgs(argv){
  const out={date:'', venue:'', html:path.join(ROOT,'index.html')};
  for(let i=2;i<argv.length;i++){
    const arg=argv[i];
    if(arg==='--date') out.date=argv[++i]||'';
    else if(arg==='--venue') out.venue=(argv[++i]||'').toUpperCase();
    else if(arg==='--html') out.html=path.resolve(argv[++i]||'');
    else fail('unknown argument '+arg);
  }
  if(!/^\d{4}-\d{2}-\d{2}$/.test(out.date)) fail('--date YYYY-MM-DD is required');
  if(out.venue!=='ST' && out.venue!=='HV') fail('--venue must be ST or HV');
  return out;
}

function post(query, variables){
  const body=JSON.stringify({query, variables});
  return new Promise((resolve, reject)=>{
    const req=https.request(ENDPOINT, {
      method:'POST',
      headers:{
        'Content-Type':'application/json',
        'Accept':'application/json',
        'Accept-Encoding':'gzip',
        'Content-Length':Buffer.byteLength(body),
        'User-Agent':'Mozilla/5.0 (compatible; libby-horsejai/1.0)',
        'Origin':'https://bet.hkjc.com',
        'Referer':'https://bet.hkjc.com/'
      }
    }, res=>{
      const chunks=[];
      res.on('data', chunk=>chunks.push(chunk));
      res.on('end', ()=>{
        try{
          let buf=Buffer.concat(chunks);
          const enc=String(res.headers['content-encoding']||'').toLowerCase();
          if(enc==='gzip' || (buf.length>2 && buf[0]===0x1f && buf[1]===0x8b)) buf=zlib.gunzipSync(buf);
          const text=buf.toString('utf8');
          if(res.statusCode!==200) reject(new Error('HTTP '+res.statusCode+' '+text.slice(0,240)));
          else resolve(JSON.parse(text));
        }catch(err){reject(err);}
      });
    });
    req.on('error', reject);
    req.setTimeout(40000, ()=>{req.destroy(new Error('timeout'));});
    req.write(body);
    req.end();
  });
}

function sleep(ms){return new Promise(resolve=>setTimeout(resolve, ms));}

function hktClock(){
  const parts=new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Hong_Kong', hour:'2-digit', minute:'2-digit', hourCycle:'h23'}).formatToParts(new Date());
  const hour=parts.find(part=>part.type==='hour').value;
  const minute=parts.find(part=>part.type==='minute').value;
  return `${hour}:${minute}`;
}

function raceMeta(html){
  const times={};
  const re=/\{n:(\d+),time:'(\d{2}:\d{2})'/g;
  let match; while((match=re.exec(html))) times[+match[1]]=match[2];
  const date=(html.match(/raceMs=t=>Date\.parse\('(\d{4}-\d{2}-\d{2})T/)||[])[1];
  const venue=(html.match(/venue:'(ST|HV)'/)||[])[1];
  return {times, date, venue};
}

function started(date, time){
  return Date.now()>=Date.parse(`${date}T${time}:00+08:00`);
}

function selectionOdds(nodes){
  const out={};
  for(const node of nodes||[]){
    const value=parseFloat(node.oddsValue);
    if(!(value>1)) continue;
    const key=String(node.combString||'').split(',').map(part=>String(parseInt(part,10))).join(',');
    if(!key || key.includes('NaN')) continue;
    out[key]=value;
  }
  return out;
}

function winMap(nodes){
  const out={};
  for(const [key, value] of Object.entries(selectionOdds(nodes))){
    if(!key.includes(',')) out[key]=value;
  }
  return out;
}

function readOdds(html){
  const start=html.indexOf('/*ODDS_START*/');
  const end=html.indexOf('/*ODDS_END*/');
  if(start<0||end<0) fail('index.html is missing /*ODDS_START*/ markers');
  const src=html.slice(start+'/*ODDS_START*/'.length, end);
  return new Function(src+'\nreturn {SNAP_TIME,SNAP,PLACE_PRESET,PRESET,POOL_ODDS,POOL_INV,BIGMONEY,MONEYDETAIL,ADVICE,RESULTS};')();
}

function writeOdds(html, data){
  const inner=[
    `const SNAP_TIME=${JSON.stringify(data.SNAP_TIME)};`,
    `const SNAP=${JSON.stringify(data.SNAP)};`,
    `const PLACE_PRESET=${JSON.stringify(data.PLACE_PRESET)};`,
    `const PRESET=${JSON.stringify(data.PRESET)};`,
    `const POOL_ODDS=${JSON.stringify(data.POOL_ODDS)};`,
    `const POOL_INV=${JSON.stringify(data.POOL_INV)};`,
    `const BIGMONEY=${JSON.stringify(data.BIGMONEY)};`,
    `const MONEYDETAIL=${JSON.stringify(data.MONEYDETAIL)};`,
    `const ADVICE=${JSON.stringify(data.ADVICE)};`,
    `const RESULTS=${JSON.stringify(data.RESULTS)};`
  ].join('\n');
  const start=html.indexOf('/*ODDS_START*/');
  const end=html.indexOf('/*ODDS_END*/');
  return html.slice(0, start)+'/*ODDS_START*/\n'+inner+'\n/*ODDS_END*/'+html.slice(end+'/*ODDS_END*/'.length);
}

async function main(){
  const args=parseArgs(process.argv);
  const htmlPath=args.html;
  const html=fs.readFileSync(htmlPath, 'utf8');
  const meta=raceMeta(html);
  if(meta.date!==args.date) fail(`page date is ${meta.date||'missing'}, argument is ${args.date}`);
  if(meta.venue!==args.venue) fail(`page venue is ${meta.venue||'missing'}, argument is ${args.venue}`);
  const raceNos=Object.keys(meta.times).map(Number).sort((a,b)=>a-b);
  if(!raceNos.length) fail('no races found in index.html');
  const prev=readOdds(html);
  const now=hktClock();
  const snap={...prev.SNAP};
  const place={...prev.PLACE_PRESET};
  const pools={...prev.POOL_ODDS};
  const inv={...prev.POOL_INV};
  const preset={...prev.PRESET};
  // 時間 key 冇日期：跨日（例如 23:43 → 10:54）會令舊日快照排喺後面，頁面「賠率截至」就錯晒。只保留最尾一段遞增時間（即今日）
  for(const r of Object.keys(preset)){
    const ks=Object.keys(preset[r]||{});let cut=0;
    for(let i=ks.length-1;i>0;i--){if(ks[i]<ks[i-1]){cut=i;break}}
    if(cut){const o={};ks.slice(cut).forEach(k=>o[k]=preset[r][k]);preset[r]=o}
  }
  const wrap=prev.SNAP_TIME&&prev.SNAP_TIME>now;   // 上次快照時間比而家大＝跨咗日，舊快照唔再入歷史
  if(prev.SNAP_TIME && prev.SNAP_TIME!==now && !wrap){
    for(const [race, odds] of Object.entries(prev.SNAP||{})){
      preset[race]=Object.assign({}, preset[race]);
      if(!preset[race][prev.SNAP_TIME]) preset[race][prev.SNAP_TIME]=odds;
    }
  }
  const skipped=[];
  const updated=[];
  for(const race of raceNos){
    const postTime=meta.times[race];
    if(started(args.date, postTime)){skipped.push(race); continue;}
    let oddsJson, poolJson;
    try{
      oddsJson=await post(horseOddsQuery, {date:args.date, venueCode:args.venue, oddsTypes:['WIN','PLA','QIN','QPL'], raceNo:race});
      await sleep(250);
      poolJson=await post(horsePoolQuery, {date:args.date, venueCode:args.venue, oddsTypes:['WIN','PLA','QIN','QPL'], raceNo:race});
      await sleep(250);
    }catch(err){
      fail(`R${race} request failed: ${err.message}`);
    }
    if(oddsJson.errors) fail(`R${race} odds error: ${JSON.stringify(oddsJson.errors).slice(0,400)}`);
    if(poolJson.errors) fail(`R${race} pool error: ${JSON.stringify(poolJson.errors).slice(0,400)}`);
    const meetings=oddsJson.data&&oddsJson.data.raceMeetings;
    if(!meetings||!meetings.length) fail(`R${race} returned no race meeting`);
    const byType={};
    for(const pool of meetings[0].pmPools||[]) byType[pool.oddsType]=pool;
    if(!byType.WIN||!byType.PLA) fail(`R${race} missing WIN or PLA pool`);
    const win=winMap(byType.WIN.oddsNodes);
    const pla=winMap(byType.PLA.oddsNodes);
    if(Object.keys(win).length<5) fail(`R${race} WIN odds too short (${Object.keys(win).length})`);
    snap[String(race)]=win;
    place[String(race)]=pla;
    pools[String(race)]={
      QIN:selectionOdds(byType.QIN&&byType.QIN.oddsNodes),
      QPL:selectionOdds(byType.QPL&&byType.QPL.oddsNodes),
      updated:byType.WIN.lastUpdateTime||''
    };
    const poolMeet=poolJson.data&&poolJson.data.raceMeetings&&poolJson.data.raceMeetings[0];
    const invs={};
    for(const row of (poolMeet&&poolMeet.poolInvs)||[]) invs[row.oddsType]=Number(row.investment)||0;
    if(poolMeet&&poolMeet.totalInvestment!=null) invs.total=Number(poolMeet.totalInvestment)||0;
    inv[String(race)]=invs;
    updated.push(race);
    console.log(`R${race} ${postTime} WIN ${Object.keys(win).length} PLA ${Object.keys(pla).length} QIN ${Object.keys(pools[String(race)].QIN).length} QPL ${Object.keys(pools[String(race)].QPL).length} investment ${JSON.stringify(invs)}`);
  }
  const results={...prev.RESULTS};
  try{
    const resultJson=await post(horseQuery, {date:args.date, venueCode:args.venue});
    if(resultJson.errors){
      console.log('results unavailable: '+(resultJson.errors[0]&&resultJson.errors[0].message||'error'));
    }else{
      const meeting=resultJson.data&&resultJson.data.raceMeetings&&resultJson.data.raceMeetings[0];
      let wrote=0;
      for(const race of (meeting&&meeting.races)||[]){
        if(!skipped.includes(race.no)) continue;
        const finished=(race.runners||[]).filter(runner=>Number(runner.finalPosition)>0).sort((a,b)=>Number(a.finalPosition)-Number(b.finalPosition));
        if(finished.length>=4){
          results[String(race.no)]=finished.slice(0,4).map(runner=>runner.no);
          wrote++;
        }
      }
      console.log(wrote?`recorded ${wrote} finished races`:'no finished results in the response');
    }
  }catch(err){
    console.log('results request failed: '+err.message);
  }
  const next={
    SNAP_TIME:updated.length?now:(prev.SNAP_TIME||now),
    SNAP:snap,
    PLACE_PRESET:place,
    PRESET:preset,
    POOL_ODDS:pools,
    POOL_INV:inv,
    BIGMONEY:prev.BIGMONEY||{},
    MONEYDETAIL:prev.MONEYDETAIL||{},
    ADVICE:prev.ADVICE||{},
    RESULTS:results
  };
  fs.writeFileSync(htmlPath, writeOdds(html, next));
  const built=spawnSync(process.execPath, [path.join(ROOT,'scripts','build_api.js')], {cwd:ROOT, encoding:'utf8'});
  if(built.status!==0){
    if(built.stdout) process.stderr.write(built.stdout);
    if(built.stderr) process.stderr.write(built.stderr);
    fail('build_api.js failed');
  }
  if(built.stdout) process.stdout.write(built.stdout);
  console.log(`snapshot ${next.SNAP_TIME}; updated ${updated.join(',')||'none'}; skipped started ${skipped.join(',')||'none'}`);
}

main().catch(err=>fail(err&&err.stack||String(err)));
