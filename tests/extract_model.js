// 由 index.html 抽出純模型部分（UI 之前），供測試用
const fs=require('fs'),path=require('path');
const html=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');
const js=html.split('<script>')[1].split('</script>')[0];
module.exports=js.split('/*UI*/')[0];
