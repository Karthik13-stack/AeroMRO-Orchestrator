# Screenshot every chapter centre (desktop 1440x900) plus 3 mobile chapters. Usage: python tests/chapter_shots.py <base_url> <out_dir>
import sys,re
from playwright.sync_api import sync_playwright
BASE,OUT=sys.argv[1],sys.argv[2];FONT=re.compile(r"https://fonts\.(googleapis|gstatic)\.com/.*")
IDS=["s1","s2","s3","s4","s5","s6","s7","s8","sim","cta"];errs=[]
with sync_playwright() as pw:
    b=pw.chromium.launch()
    for tag,vp,ids in(("d",{"width":1440,"height":900},IDS),("m",{"width":390,"height":844},["s1","s3","s7"])):
        c=b.new_context(viewport=vp);p=c.new_page();p.route(FONT,lambda r:r.fulfill(status=200,content_type="text/css",body=""))
        p.on("console",lambda m:m.type=="error" and errs.append(m.text));p.on("pageerror",lambda e:errs.append(str(e)))
        p.goto(BASE+"/",wait_until="load");p.wait_for_function("document.getElementById('vT').readyState>=1");p.wait_for_timeout(800)
        for i in ids:
            y=p.evaluate(f"()=>{{const r=document.getElementById('{i}').getBoundingClientRect();return scrollY+r.top+r.height/2-innerHeight/2}}")
            p.evaluate(f"scrollTo(0,{y})");p.wait_for_timeout(3500)
            t=p.evaluate("document.getElementById('vT').currentTime");p.screenshot(path=f"{OUT}/{tag}-{IDS.index(i):02d}-{i}.png");print(tag,i,"takeoff currentTime",round(t,2))
        c.close()
    b.close()
print("console errors:",errs)
