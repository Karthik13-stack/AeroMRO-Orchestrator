# Playwright checks for the real-footage mode. Usage: python tests/footage_test.py <base_with_assets> <base_empty> [screens_dir]
import sys,re,json,time,statistics
from playwright.sync_api import sync_playwright
BASE,EMPTY=sys.argv[1],sys.argv[2];SHOTS=sys.argv[3] if len(sys.argv)>3 else "docs/screens"
FONT=re.compile(r"https://fonts\.(googleapis|gstatic)\.com/.*")
def new(b,vp,reduced=False):
    ctx=b.new_context(viewport=vp,reduced_motion="reduce" if reduced else "no-preference");p=ctx.new_page()
    L={"console":[],"failed":[],"reqs":[]}
    p.route(FONT,lambda r:r.fulfill(status=200,content_type="text/css",body=""))   # fonts stubbed: sandbox is offline
    p.on("console",lambda m:m.type=="error" and L["console"].append(m.text))
    p.on("pageerror",lambda e:L["console"].append("PAGEERROR "+str(e)))
    p.on("requestfailed",lambda r:L["failed"].append((r.url.split("/")[-1],str(r.failure))))
    p.on("response",lambda r:r.status>=400 and L["failed"].append((r.url.split("/")[-1],r.status)))
    p.on("request",lambda r:L["reqs"].append(r.url));return ctx,p,L
SAMPLE="""()=>{const g=id=>document.getElementById(id),o=id=>+getComputedStyle(g(id)).opacity,t=id=>getComputedStyle(g(id)).transform;
 return {ct:g('vT').currentTime,dur:g('vT').duration,tint:o('tint'),desat:o('desat'),vT:o('vT'),vA:o('vA'),pT:o('pT'),gr:o('gr'),hz2:o('hz2'),
  tf:[t('vT'),t('vA'),t('pT'),t('hz1'),t('hz2'),t('gr'),getComputedStyle(document.querySelector('.hero .copy')).transform].join('|'),ready:g('vT').readyState,src:(g('vT').currentSrc||'').split('/').pop()}}"""
def signoff_y(p):return p.evaluate("()=>{const r=document.getElementById('s7').getBoundingClientRect();return scrollY+r.top+r.height/2-innerHeight/2}")
def media_reqs(L):return sorted({u.split('/')[-1] for u in L["reqs"] if re.search(r"/media/.*\.(mp4|webm)$",u)})
res={}
with sync_playwright() as pw:
    b=pw.chromium.launch()
    # 1. desktop, all assets
    ctx,p,L=new(b,{"width":1440,"height":900});p.goto(BASE+"/",wait_until="load");p.wait_for_function("document.getElementById('vT').readyState>=1",timeout=15000)
    tot=p.evaluate("document.documentElement.scrollHeight-innerHeight");rows=[]
    for i in range(0,21):
        p.evaluate(f"window.scrollTo(0,{tot*i/20})");p.wait_for_timeout(1600);s=p.evaluate(SAMPLE);s["pct"]=i*5;rows.append(s)
    cts=[r["ct"] for r in rows];mono=all(b2>=a-0.001 for a,b2 in zip(cts,cts[1:]))
    p.evaluate(f"window.scrollTo(0,{signoff_y(p)})");p.wait_for_timeout(3500);so=p.evaluate(SAMPLE)
    res["desktop_assets"]={"page_height_px":tot+900,"currentTime_per_5pct":[round(c,2) for c in cts],"monotonic":mono,
      "at_signoff":{"currentTime":round(so["ct"],2),"duration":round(so["dur"],2),"gap_s":round(so["dur"]-so["ct"],2),"tint":round(so["tint"],2),"desat":round(so["desat"],2)},
      "tint_0pct_vs_100pct":[round(rows[0]["tint"],2),round(rows[-1]["tint"],2)],"runway_opacity_0_to_100":[round(rows[0]["vA"],2),round(rows[-1]["vA"],2)],
      "takeoff_opacity_0_to_100":[round(rows[0]["vT"],2),round(rows[-1]["vT"],2)],"grass_opacity_0_to_100":[round(rows[0]["gr"],2),round(rows[-1]["gr"],2)],
      "haze2_opacity_0_to_100":[round(rows[0]["hz2"],2),round(rows[-1]["hz2"],2)],"source_used":rows[0]["src"],"media_requested":media_reqs(L),
      "console_errors":L["console"],"failed_requests":L["failed"]}
    for pct in (0,25,50,75,100):
        p.evaluate(f"window.scrollTo(0,{tot*pct/100})");p.wait_for_timeout(2500);p.screenshot(path=f"{SHOTS}/scroll-{pct:03d}.png")
    ctx.close()
    # 2. same, reference empty
    ctx,p,L=new(b,{"width":1440,"height":900});p.goto(EMPTY+"/",wait_until="load");p.wait_for_timeout(800)
    for i in range(0,11):
        p.evaluate(f"window.scrollTo(0,{p.evaluate('document.documentElement.scrollHeight-innerHeight')*i/10})");p.wait_for_timeout(250)
    res["desktop_empty"]={"console_errors":L["console"],"failed_requests":L["failed"],"loader_dock_visible":p.evaluate("getComputedStyle(document.querySelector('.dock')).display!=='none'"),"media_requested":media_reqs(L)}
    ctx.close()
    # 3. reduced motion (desktop viewport)
    ctx,p,L=new(b,{"width":1440,"height":900},reduced=True);p.goto(BASE+"/",wait_until="load");p.wait_for_timeout(1000);tot=p.evaluate("document.documentElement.scrollHeight-innerHeight");tfs=set();ops=[]
    for i in range(0,21):
        p.evaluate(f"window.scrollTo(0,{tot*i/20})");p.wait_for_timeout(300);s=p.evaluate(SAMPLE);tfs.add(s["tf"]);ops.append(round(s["pT"],2))
    res["reduced_motion"]={"distinct_transform_states":len(tfs),"transforms":sorted(tfs),"video_requests":media_reqs(L),"vT_has_src":p.evaluate("!!document.getElementById('vT').getAttribute('src')"),
      "poster_requests":sorted({u.split('/')[-1] for u in L["reqs"] if u.endswith('.webp')}),"takeoff_poster_opacity_0_to_100":[ops[0],ops[-1]],"console_errors":L["console"],"failed_requests":L["failed"]}
    ctx.close()
    # 4. mobile 390x844
    ctx,p,L=new(b,{"width":390,"height":844});p.goto(BASE+"/",wait_until="load");p.wait_for_timeout(2500)
    p.evaluate("window.scrollTo(0,document.documentElement.scrollHeight/3)");p.wait_for_timeout(2000)
    res["mobile_390x844"]={"video_requests":media_reqs(L),"requested_1080":any("-1080" in u for u in L["reqs"]),"requested_720":any("-720" in u for u in L["reqs"]),
      "horizontal_scroll":p.evaluate("document.documentElement.scrollWidth>innerWidth"),"console_errors":L["console"],"failed_requests":L["failed"]}
    p.evaluate("window.scrollTo(0,0)");p.wait_for_timeout(1500);p.screenshot(path=f"{SHOTS}/mobile-000.png");ctx.close()
    # 5. scroll performance + page weight
    ctx,p,L=new(b,{"width":1440,"height":900});cdp=ctx.new_cdp_session(p);cdp.send("Network.enable");W={};U={}
    cdp.on("Network.requestWillBeSent",lambda e:U.__setitem__(e["requestId"],e["request"]["url"].split("/")[-1]))
    cdp.on("Network.loadingFinished",lambda e:W.__setitem__(U.get(e["requestId"],"?"),W.get(U.get(e["requestId"],"?"),0)+e["encodedDataLength"]))
    p.add_init_script("window.__fd=[];(function f(t){if(window.__l)window.__fd.push(t-window.__l);window.__l=t;requestAnimationFrame(f)})(0);requestAnimationFrame(function f(t){requestAnimationFrame(f)})")
    p.goto(BASE+"/",wait_until="load");p.wait_for_timeout(3000)
    res["first_load_weight_bytes_incl_3s_after_load"]={"total":sum(W.values()),"by_file":dict(sorted(W.items(),key=lambda kv:-kv[1])[:8])}
    p.evaluate("window.__fd.length=0");p.mouse.move(700,450)
    for _ in range(int(tot/110)+1):p.mouse.wheel(0,110);p.wait_for_timeout(22)
    p.wait_for_timeout(500);fd=p.evaluate("window.__fd");fd=sorted(fd)
    res["scroll_perf_desktop_headless"]={"frames":len(fd),"median_ms":round(statistics.median(fd),1),"p95_ms":round(fd[int(len(fd)*.95)],1),"max_ms":round(fd[-1],1),"frames_over_50ms":sum(1 for x in fd if x>50)}
    ctx.close();b.close()
print(json.dumps(res,indent=1))
