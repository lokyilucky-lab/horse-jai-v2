# betsdb 馬匹紀錄覆蓋

只做 GET `/?type=code&search=<CODE>`。冇 POST、冇 fetch.php、冇 update_／training／keyword。

- hist：`data/hist.csv`，1481 個馬匹編號
- 已處理：1481；狀態 {'ok': 1481}
- 行數：13144
- 接合 date+venue+race+hcode：hist 11583/11583 （100.00%）；betsdb 行 11583/13144 （88.12%）；至少對上一次嘅馬 1481/1481
- `regression/` 未讀呢啲欄。`hist.csv` 冇被改寫。

## 點解 betsdb 行多過 hist

對唔上 hist 嘅 betsdb 行：1561。早過 hist 第一日 100，遲過 hist 最後一日 786，日子喺範圍內但該場唔喺 hist 675，其他 0。

## 失敗或被擋

冇。
