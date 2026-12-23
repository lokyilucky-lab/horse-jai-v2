#!/usr/bin/env python3
"""讀 GPT 柱形圖 + 步速圖（webp），用 tesseract OCR + 賽事排位表（名／檔／磅）對返馬號，輸出 JSON：
{ "5": {"pace":"中等偏快步速","rank":[馬號…],"mk":{"1":"DT+++"},"fr":[前→後馬號…],"top":[頭名%,第2名%]} }
用法：parse_gpt.py <img 目錄> <races.json> [只做某幾場 例如 5,6]"""
import sys,re,json,subprocess,os,tempfile
import numpy as np
from PIL import Image,ImageOps
TMP=tempfile.mkdtemp()
def ocr(im,lang='chi_tra+eng',psm=7,wl=None):
    p=os.path.join(TMP,'o.png');im.save(p)
    c=['tesseract',p,'-','-l',lang,'--psm',str(psm)]
    if wl:c+=['-c','tessedit_char_whitelist='+wl]
    return subprocess.run(c,capture_output=True,text=True).stdout.strip()
def load(path):
    im=Image.open(path).convert('RGB');return im,np.array(im).astype(int)
NONW=lambda p:p.sum()<745
def overlap(a,b):
    return sum(1 for ch in set(a) if ch in b and not ch.isascii())
def assign(score):  # 全域貪心：由最高分開始逐對鎖定
    n=len(score);cols=len(score[0]) if n else 0
    cand=sorted(((score[i][j],i,j) for i in range(n) for j in range(cols)),key=lambda z:-z[0])
    ri=set();cj=set();res=[None]*n
    for sc,i,j in cand:
        if i in ri or j in cj:continue
        res[i]=j;ri.add(i);cj.add(j)
    return res if all(r is not None for r in res) else None
def parse_bar(path,runners):
    im,a=load(path);H,W,_=a.shape
    col=(a.sum(2)<120).sum(0);ax=[x for x in range(W) if col[x]>H*.5]
    x0,x1=ax[0],ax[-1]
    ys=[y for y in range(H) if NONW(a[y,x0+3])];rows=[];s=None;pr=None
    for y in ys+[10**6]:
        if s is None:s=pr=y;continue
        if y==pr+1:pr=y;continue
        rows.append((s,pr));s=pr=y
    hs=sorted(r[1]-r[0] for r in rows if r[1]-r[0]>=5)
    med=hs[len(hs)//2] if hs else 0
    rows=[r for r in rows if r[1]-r[0]>=max(5,.7*med)]
    info=[]
    for (y1,y2) in rows:
        ym=(y1+y2)//2;xe=x0;gap=0
        for x in range(x0+1,x1-1):
            p=a[ym,x]
            if NONW(p):xe=x;gap=0
            else:
                gap+=1
                if gap>3:break
        pct=(xe-x0)/(x1-x0)*40
        lab=im.crop((0,max(0,y1-4),x0-2,y2+4));lab=lab.resize((lab.width*3,lab.height*3),Image.LANCZOS)
        la=np.array(lab).astype(int)
        mA=Image.fromarray(np.where(la.sum(2)<330,0,255).astype('uint8'))      # 深色字（淺色底）
        mB=Image.fromarray(np.where(la.min(2)>190,0,255).astype('uint8'))      # 白色字（深色／紅色底）
        g=ImageOps.autocontrast(lab.convert('L'));t1=ocr(g);t2=ocr(mB);t3=ocr(mA)
        info.append((pct,t1+' || '+t3,t2))
    # 每行對每隻馬打分
    sc=[]
    for pct,t1,t2 in info:
        row=[]
        for r in runners:
            s=0;txt=t1+' '+t2
            s+=overlap(r['name'],txt)*2
            if re.search(r'\(\s*%d\s*[\)\]]'%r['draw'],txt) or re.search(r'[\(\[]\s*%d\s*[\)\]]\s*[\(\[]'%r['draw'],txt):s+=1
            if str(r['lb']) in txt:s+=2
            if re.search(r'(^|[^\d])%d\s+%s'%(r['num'],re.escape(r['name'][:1])),txt) or re.search(r'(^|[^\d])%d(?=\D)'%r['num'],t1):s+=1
            row.append(s)
        sc.append(row)
    pick=assign(sc) if sc else []
    rank=[];mk={};tops=[]
    for (pct,t1,t2),j in zip(info,pick or []):
        num=runners[j]['num'];rank.append(num);tops.append(round(pct,1))
        best=''
        for t in (t1,t2):
            m=re.match(r'^\W*([NDJCTI\s+\-—_]*?)\s*%d(?!\d)'%num,t.replace('｜','|'))
            if m:
                letters=''.join('T' if ch=='I' else ch for ch in m.group(1) if ch in 'NDJCTI');pm=''.join(ch for ch in m.group(1) if ch in '+-—_')
                pm=pm.replace('—','-').replace('_','-')
                cand=letters+pm
                if len(cand)>len(best):best=cand
        if best:mk[num]=best
    return rank,mk,tops,len(rows)
def parse_pace(path,runners):
    im,a=load(path);H,W,_=a.shape
    # 藍色三角形 (約 44,167,201)
    m=(abs(a[:,:,0]-44)<40)&(abs(a[:,:,1]-167)<40)&(abs(a[:,:,2]-201)<40)
    seen=np.zeros_like(m);comps=[]
    for y in range(H):
        for x in range(W):
            if m[y,x] and not seen[y,x]:
                st=[(y,x)];seen[y,x]=1;pts=[]
                while st:
                    cy,cx=st.pop();pts.append((cy,cx))
                    for dy,dx in((1,0),(-1,0),(0,1),(0,-1)):
                        ny,nx=cy+dy,cx+dx
                        if 0<=ny<H and 0<=nx<W and m[ny,nx] and not seen[ny,nx]:seen[ny,nx]=1;st.append((ny,nx))
                if len(pts)>40:comps.append((np.mean([p[1] for p in pts]),np.mean([p[0] for p in pts]),max(p[1] for p in pts)))
    items=[]
    for cx,cy,xr in comps:
        crop=im.crop((int(xr)+1,int(cy)-16,min(W,int(xr)+95),int(cy)+4));crop=crop.resize((crop.width*3,crop.height*3),Image.LANCZOS)
        t=ocr(ImageOps.autocontrast(crop.convert('L')))
        sc=[]
        for r in runners:
            s=overlap(r['name'],t)*2
            if re.match(r'^\W*%d\D'%r['num'],t) or re.match(r'^\W*%d$'%r['num'],t):s+=3
            sc.append(s)
        items.append((cx,cy,t,sc))
    pick=assign([it[3] for it in items]) if items else []
    pairs=[(it[0],runners[j]['num']) for it,j in zip(items,pick or [])]
    fr=[n for _,n in sorted(pairs,key=lambda z:-z[0])]
    title=ocr(ImageOps.autocontrast(im.crop((0,0,W,60)).resize((W*3,180),Image.LANCZOS).convert('L')))
    pm=re.search(r'[（(]\s*(超?[快慢]步速|中等偏?[快慢]?步速|[快慢]步速|中等步速)',title.replace(' ',''))
    return fr,(pm.group(1) if pm else None),len(comps),title
if __name__=='__main__':
    d,rj=sys.argv[1],json.load(open(sys.argv[2]));only=set(sys.argv[3].split(',')) if len(sys.argv)>3 else None
    out={}
    for n,runners in rj.items():
        if only and n not in only:continue
        try:
            rank,mk,tops,nr=parse_bar(f'{d}/bar{n}.webp',runners)
            fr,pace,nc,title=parse_pace(f'{d}/pacing{n}.webp',runners)
            ok=len(rank)==len(runners)==len(set(rank)) and len(fr)==len(runners)==len(set(fr)) and pace
            out[n]={'pace':pace,'rank':rank,'mk':mk,'fr':fr,'top':tops[:2],'ok':bool(ok),'rows':nr,'tri':nc}
        except Exception as e:
            out[n]={'ok':False,'err':str(e)}
    print(json.dumps(out,ensure_ascii=False))
