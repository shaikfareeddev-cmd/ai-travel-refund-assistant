"""OCR configuration ablation: Tesseract page-segmentation modes x classic pre-processing
(upscale, median despeckle, Otsu binarisation) across scan-degradation levels.
Metric: share of receipts whose total amount is extracted exactly.

    python -m eval.ocr_ablation            # ~5 min

Result on 28 synthetic receipts (Dec 2026): pre-processing did not help and hurt on degraded
scans (level 2: raw psm6 7/28 vs up+median psm6 1/28) -> default OCR_PREPROCESS=0, OCR_PSM=6.
"""
import glob, io, json, time
from pathlib import Path
from PIL import Image, ImageFilter, ImageOps
import pytesseract
from eval.degrade import render
from app.extraction.rule_based import extract
files = sorted(glob.glob('eval/data/trip_00[0-5]/*.txt'))
def pre(img, up, med, bin_):
    img = img.convert("L")
    if up:
        f = 2.0; img = img.resize((int(img.width*f), int(img.height*f)), 3)
    if med: img = img.filter(ImageFilter.MedianFilter(3))
    img = ImageOps.autocontrast(img, cutoff=1)
    if bin_:
        import numpy as np
        a = np.asarray(img)
        # Otsu
        hist = np.bincount(a.ravel(), minlength=256); tot=a.size; sum_t=(hist*np.arange(256)).sum()
        wb=0; sb=0; best=0; thr=128
        for t in range(256):
            wb+=hist[t]
            if wb==0: continue
            wf=tot-wb
            if wf==0: break
            sb+=t*hist[t]; mb=sb/wb; mf=(sum_t-sb)/wf; v=wb*wf*(mb-mf)**2
            if v>best: best=v; thr=t
        img = Image.fromarray(((a>thr)*255).astype('uint8'))
    return img
truth = {}
for f in files:
    gt = json.loads(Path(f.rsplit('/',1)[0]+'/ground_truth.json').read_text())['receipts'][f.rsplit('/',1)[1]]
    truth[f] = gt['amount']
variants = {"raw psm3":(0,0,0,3),"raw psm6":(0,0,0,6),"up+med psm6":(1,1,0,6),"up psm6":(1,0,0,6),"up+med+otsu psm6":(1,1,1,6),"up+med psm4":(1,1,0,4),"up+med psm3":(1,1,0,3)}
for lv in (0,1,2,3):
    imgs = {f: Image.open(io.BytesIO(render(Path(f).read_text(), lv, sum(map(ord,f))))) for f in files}
    row=[]
    for name,(up,med,b,psm) in variants.items():
        ok=0; t=time.time()
        for f,img in imgs.items():
            im = img if not (up or med or b) else pre(img,up,med,b)
            txt = pytesseract.image_to_string(im, lang='deu+eng', config=f'--psm {psm}')
            a = extract(txt).get('amount',{}).get('value')
            ok += a is not None and abs(a-truth[f])<0.01
        row.append(f"{name}: {ok}/{len(files)} ({time.time()-t:.0f}s)")
    print("level",lv," | ".join(row), flush=True)
