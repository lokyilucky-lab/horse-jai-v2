// 手動更新海外（澳洲）賽事快照：node scripts/os_update.mjs <場次n> <HH:MM> '<win json>' '<pla json>' ['<results json>']
// 舊快照入 OS.PRESET[n][舊時間]，新快照做現時。只改 /*OS_START*/…/*OS_END*/ 區塊。
import fs from 'node:fs';
const [n,hm,wj,pj,rj]=process.argv.slice(2);
let h=fs.readFileSync('index.html','utf8');
const a=h.indexOf('/*OS_START*/'),b=h.indexOf('/*OS_END*/');
const code=h.slice(a+12,b);
const D=new Function(code+';return {OSDATE,OS}')();
const {OSDATE,OS}=D;
OS.T=OS.T||{};if(OS.SNAP[n]&&!OS.T[n])OS.T[n]='16:35';
if(wj&&wj!=='-'){
  const w=JSON.parse(wj),p=JSON.parse(pj);
  if(OS.SNAP[n]&&OS.T[n]&&OS.T[n]!==hm){OS.PRESET[n]=OS.PRESET[n]||{};OS.PRESET[n][OS.T[n]]=OS.SNAP[n]}
  OS.SNAP[n]=w;OS.PLA[n]=p;OS.T[n]=hm;
}
if(rj)OS.RESULTS[n]=JSON.parse(rj);
h=h.slice(0,a+12)+`const OSDATE=${JSON.stringify(OSDATE)};const OS=${JSON.stringify(OS)};`+h.slice(b);
fs.writeFileSync('index.html',h);console.log('OS updated',n,hm);
