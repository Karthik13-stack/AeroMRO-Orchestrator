# Extra checks: WebM fallback path (H.264 blocked), reduced-motion + mobile combined, and frame-time baselines.
import sys,re,json,statistics
from playwright.sync_api import sync_playwright
BASE=sys.argv[1];FONT=re.compile(r"https://fonts\.(googleapis|gstatic)\.com/.*");out={}
def ctxp(b,vp,reduced=False,noh264=False):
    c=b.new_context(viewport=vp,reduced_motion="reduce" if reduced else "no-preference");p=c.new_page();L={"console":[],"reqs":[],"failed":[]}
    p.route(FONT,lambda r:r.fulfill(status=200,content_type="text/css",body=""))
    p.on("console",lambda m:m.type=="error" and L["console"].append(m.text));p.on("pageerror",lambda e:L["console"].append(str(e)))
    p.on("request",lambda r:L["reqs"].append(r.url));p.on("response",lambda r:r.status>=400 and L["failed"].append(r.url))
    if noh264:p.add_init_script("const o=HTMLMediaElement.prototype.canPlayType;HTMLMediaElement.prototype.canPlayType=function(t){return /avc1|mp4/.test(t)?'':o.call(this,t)}")
    return c,p,L
FPS="window.__fd=[];(function(){let l=0;requestAnimationFrame(function f(t){if(l)window.__fd.push(t-l);l=t;requestAnimationFrame(f)})})()"
def perf(p,tot):
    p.evaluate(FPS);p.mouse.move(700,450)
    for _ in range(int(tot/110)+1):p.mouse.wheel(0,110);p.wait_for_timeout(22)
    p.wait_for_timeout(400);fd=sorted(p.evaluate("window.__fd"));return {"frames":len(fd),"median_ms":round(statistics.median(fd),1),"p95_ms":round(fd[int(len(fd)*.95)],1),"max_ms":round(fd[-1],1),">50ms":sum(1 for x in fd if x>50)}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    c,p,L=ctxp(b,{"width":1440,"height":900},noh264=True);p.goto(BASE+"/",wait_until="load");p.wait_for_function("document.getElementById('vT').readyState>=1",timeout=15000)
    tot=p.evaluate("document.documentElement.scrollHeight-innerHeight");cts=[]
    for i in range(0,21):p.evaluate(f"scrollTo(0,{tot*i/20})");p.wait_for_timeout(1500);cts.append(round(p.evaluate("document.getElementById('vT').currentTime"),2))
    out["webm_fallback_h264_blocked"]={"takeoff_source":p.evaluate("document.getElementById('vT').currentSrc.split('/').pop()"),"monotonic":all(b2>=a-.001 for a,b2 in zip(cts,cts[1:])),"final_currentTime":cts[-1],"duration":round(p.evaluate("document.getElementById('vT').duration"),2),"console_errors":L["console"],"failed":L["failed"]};c.close()
    c,p,L=ctxp(b,{"width":390,"height":844},reduced=True);p.goto(BASE+"/",wait_until="load");p.wait_for_timeout(1500)
    out["reduced_motion_AND_mobile_390"]={"video_requests":sorted({u.split('/')[-1] for u in L["reqs"] if re.search(r"/media/.*\.(mp4|webm)$",u)}),"console_errors":L["console"],"failed":L["failed"]};c.close()
    c,p,L=ctxp(b,{"width":1440,"height":900});p.set_content("<body style='margin:0;height:14000px;background:linear-gradient(#123,#fed)'></body>");out["baseline_blank_page_scroll"]=perf(p,13000);c.close()
    c,p,L=ctxp(b,{"width":1440,"height":900},reduced=True);p.goto(BASE+"/",wait_until="load");p.wait_for_timeout(1500);tot=p.evaluate("document.documentElement.scrollHeight-innerHeight");out["footage_page_posters_only_scroll"]=perf(p,tot);c.close()
    c,p,L=ctxp(b,{"width":1440,"height":900});p.goto(BASE+"/",wait_until="load");p.wait_for_timeout(2500);p.add_style_tag(content=".fx,#tint,#desat{display:none!important}");out["footage_page_no_overlays_scroll"]=perf(p,tot);c.close()
    b.close()
print(json.dumps(out,indent=1))
