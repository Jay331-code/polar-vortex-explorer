#!/usr/bin/env python3
"""Compare Polar Vortex Explorer v1.13.1 with the previous v1.13.0 build."""
import os, sys, json, threading, subprocess, tempfile, argparse
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import unquote, urlparse
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
ap=argparse.ArgumentParser()
ap.add_argument("--baseline",default="2395031",help="Baseline git revision")
ap.add_argument("--screenshots",default=str(ROOT/"verify-shots"))
args=ap.parse_args()
SHOTS=Path(args.screenshots); SHOTS.mkdir(parents=True,exist_ok=True)
old=subprocess.check_output(["git","-C",str(ROOT),"show",args.baseline+":index.html"])

class H(SimpleHTTPRequestHandler):
 def __init__(self,*a,**k): super().__init__(*a,directory=str(ROOT),**k)
 def log_message(self,*a): pass
 def do_GET(self):
  p=unquote(urlparse(self.path).path)
  if p=="/__before.html":
   self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
   self.send_header("Content-Length",str(len(old)));self.end_headers();self.wfile.write(old);return
  super().do_GET()

srv=ThreadingHTTPServer(("127.0.0.1",0),H)
threading.Thread(target=srv.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{srv.server_address[1]}/"
results=[]
def check(name,ok,detail=""):
 results.append((name,bool(ok),detail))
 print(("[PASS] " if ok else "[FAIL] ")+name+((" — "+str(detail)) if detail!="" else ""),flush=True)

SNAP=r"""() => {
 const ids=['vortexMaps','globeCard','mapStage','globePair','globeHolderA','globeHolderB','mapTitleA','mapTitleB','compareCaption','mapViewNote','globeOverlayNote','hist3dCard','windCard','aboutData'];
 const out={};
 for(const id of ids){const e=document.getElementById(id);if(!e)continue;const r=e.getBoundingClientRect(),c=getComputedStyle(e);
 out[id]={r:[r.left,r.top,r.width,r.height].map(x=>Math.round(x*10)/10),bg:c.backgroundColor,image:c.backgroundImage,
 border:c.borderTopColor,bw:c.borderTopWidth,shadow:c.boxShadow,blur:c.backdropFilter};}
 const vm=document.getElementById('vortexMaps'),v=vm.getBoundingClientRect();
 // position of everything in the main section relative to that section
 out.relative={};
 for(const id of ids){if(out[id]&&vm.contains(document.getElementById(id)))out.relative[id]=[out[id].r[0]-v.left,out[id].r[1]-v.top,out[id].r[2],out[id].r[3]];}
 const c=document.getElementById('globeSources');
 if(c){const r=c.getBoundingClientRect(),s=getComputedStyle(c);
 const prev=[...vm.children].filter(e=>e!==c&&e.getBoundingClientRect().height>0&&getComputedStyle(e).display!=='none'&&e!==c &&
   !e.classList.contains('pv-focus-btn'));
 let bottom=-Infinity,last='';
 for(const e of prev){const b=e.getBoundingClientRect().bottom;if(b>bottom){bottom=b;last=e.id||e.className;}}
 // Existing captions inside the globe card must also be above the credit.
 for(const id of ['mapStage','compareCaption','globeCard']){
  const e=document.getElementById(id);
  if(e && c.parentElement!==e){const b=e.getBoundingClientRect().bottom;if(b>bottom){bottom=b;last=id;}}
 }
 out.credit={text:c.textContent.trim(),visible:r.width>0&&r.height>0,count:document.querySelectorAll('#globeSources').length,
 color:s.color,size:s.fontSize,transform:s.textTransform,spacing:s.letterSpacing,align:s.textAlign,
 bg:s.backgroundColor,border:s.borderTopWidth,animation:s.animationName,transition:s.transitionDuration,
 gap:r.top-bottom,last,overflow:c.scrollWidth>c.clientWidth+1,parent:c.parentElement.id,
 rect:[r.left,r.top,r.right,r.bottom]};
 }
 const d=vm.closest('.pv-focus-dialog');
 if(d){const s=getComputedStyle(d);out.dialog={bg:s.backgroundColor,border:s.borderTopColor,shadow:s.boxShadow};}
 return out;
}"""

def click(pg,id):
 pg.evaluate("(id)=>document.getElementById(id).click()",id)
 pg.wait_for_timeout(180)

EXPECT={
 "btnModelGfs":"Sources: NOAA GFS · Coastlines © Natural Earth",
 "btnModelEcmwf":"Sources: ECMWF IFS · Coastlines © Natural Earth",
 "btnModelAifs":"Sources: ECMWF AIFS · Coastlines © Natural Earth",
 "btnModelCompare":"Sources: ECMWF IFS · NOAA GFS · Coastlines © Natural Earth"}
TRANSPARENT=("transparent","rgba(0, 0, 0, 0)")

with sync_playwright() as p:
 b=p.chromium.launch()
 for w,h in [(1440,1000),(1024,768),(768,1024),(390,844)]:
  pages={};contexts=[];errors={"before":[],"after":[]}
  for kind,file in [("before","__before.html"),("after","index.html")]:
   ctx=b.new_context(viewport={"width":w,"height":h},device_scale_factor=1,reduced_motion="reduce",
                     has_touch=w<1440,is_mobile=w==390)
   pg=ctx.new_page()
   pg.on("pageerror",lambda e,k=kind:errors[k].append(str(e)))
   pg.goto(base+file,wait_until="domcontentloaded")
   pg.wait_for_timeout(1200)
   pages[kind]=pg;contexts.append(ctx)
  for focused in [False,True]:
   mode="focus" if focused else "normal"
   if focused:
    for pg in pages.values():
     pg.evaluate("()=>document.querySelector('#vortexMaps > .pv-focus-btn').click()")
     pg.wait_for_timeout(900)
   for pg in pages.values():
    pg.evaluate("()=>{const s=document.getElementById(window.scrollY>=0?'globeCard':'globeCard');s.scrollIntoView({block:'start'});}")
   pages["before"].wait_for_timeout(300)
   o=pages["before"].evaluate(SNAP);n=pages["after"].evaluate(SNAP)
   tag=f"{w}x{h} {mode}"
   v=n["vortexMaps"]
   check(f"{tag}: main globe frame removed",v["bg"] in TRANSPARENT and v["image"]=="none" and v["border"] in TRANSPARENT
         and v["shadow"]=="none" and v["blur"] in ("none",""),{k:v[k] for k in ("bg","border","shadow","blur")})
   if focused:
    pagebg="#08090A"
    bg=pages["after"].evaluate("()=>getComputedStyle(document.body).backgroundColor")
    d=n.get("dialog",{})
    check(f"{tag}: focus backdrop is opaque page background and borderless",
          d.get("bg")=="rgb(8, 9, 10)" and d.get("border") in TRANSPARENT and d.get("shadow")=="none",d)

   diffs=[]
   for id,a in o["relative"].items():
    z=n["relative"].get(id)
    # Hidden panels have no visible layout. The outer section grows only by the added credit line.
    if a[2]==0 and a[3]==0:
      continue
    if id=="vortexMaps" and z is not None:
      credit_height=n["credit"]["rect"][3]-n["credit"]["rect"][1]
      added=z[3]-a[3]
      if not (0 <= added <= credit_height+16):
        diffs.append({id:{"before":a,"after":z}})
      a=a[:3];z=z[:3]
    if z is None or any(abs(x-y)>1 for x,y in zip(a,z)):
      diffs.append({id:{"before":a,"after":z}})
   check(f"{tag}: globe and its controls keep their positions and sizes",not diffs,diffs[:5] if diffs else "")
   if not focused:
    check(f"{tag}: main globe panel keeps its position",all(abs(o["vortexMaps"]["r"][i]-n["vortexMaps"]["r"][i])<=1 for i in range(3)),
          {"before":o["vortexMaps"]["r"],"after":n["vortexMaps"]["r"]})
   check(f"{tag}: historical globe and other cards unchanged",
         all({k:o[id][k] for k in ("bg","image","border","bw","shadow","blur")}==
             {k:n[id][k] for k in ("bg","image","border","bw","shadow","blur")}
             for id in ("hist3dCard","windCard","aboutData") if id in o and id in n))
   cr=n["credit"]
   check(f"{tag}: one credit below globe and captions",cr["visible"] and cr["count"]==1 and cr["gap"]>=-1 and not cr["overflow"]
         and cr["text"]==EXPECT["btnModelGfs"] and cr["color"]=="rgb(139, 146, 154)" and cr["size"]=="11px"
         and cr["transform"]=="uppercase" and cr["align"]=="center",cr)
   if w in (1440,1024,390):
    for kind,pg in pages.items():
     pg.evaluate("""(kind)=>{const e=document.getElementById(kind==='after'?'globeSources':'globeCard');
       e.scrollIntoView({block:'end'});if(document.activeElement)document.activeElement.blur();}""",kind)
     pg.wait_for_timeout(300)
     pg.screenshot(path=str(SHOTS/f"v1131-{w}x{h}-{mode}-{kind}.png"))

  # Leave focus mode
  for pg in pages.values():
   pg.evaluate("()=>window.PVFocus && PVFocus.close()")

  pg=pages["after"]
  if w==1440:
   last_painted=[None,None]
   names={"gfs":"NOAA GFS","ifs":"ECMWF IFS","aifs":"ECMWF AIFS"}
   for model,expected in EXPECT.items():
    click(pg,"btnLev10");click(pg,model)
    seen=[]
    for level in ("btnLev10","btnLev50","btnLevBoth","btnLevSfc"):
     click(pg,level)
     s=pg.evaluate(SNAP)
     actual=pg.evaluate("""() => [document.getElementById('mapCanvas').dataset.pvShownModel||null,
        document.getElementById('mapPanelB').hidden ? null : (document.getElementById('mapCanvasB').dataset.pvShownModel||null)]""")
     unavailable=pg.evaluate("""() => [...document.querySelectorAll('#mapTitleA,#mapTitleB')].some(e=>e.textContent.startsWith('Unavailable'))""")
     parts=[]
     for m in actual:
       if m and names[m] not in parts:parts.append(names[m])
     retained="Sources: "+" · ".join(parts+["Coastlines © Natural Earth"])
     shown=s["credit"]["text"]
     missing_local=(level=="btnLevSfc" and shown!=expected) or (model=="btnModelCompare" and shown!=expected)
     ok=shown==expected or (missing_local and shown==retained)
     seen.append({"level":level,"credit":shown,"ok":ok and s["credit"]["visible"] and s["credit"]["count"]==1 and s["credit"]["gap"]>=-1,
                  "gap":round(s["credit"]["gap"],1)})
    check(f"credit follows {model} across available and retained local views",all(x["ok"] for x in seen) and
          any(x["credit"]==expected for x in seen) if model!="btnModelCompare" else all(x["ok"] for x in seen),seen)
   click(pg,"btnLev10");click(pg,"btnWind")
   click(pg,"btnModelGfs")
   s=pg.evaluate(SNAP)
   check("credit remains below optional wind caption",s["credit"]["gap"]>=-1,s["credit"])
   click(pg,"btnTmp")

   pg.evaluate("()=>document.getElementById('btnTheme').click()");pg.wait_for_timeout(400)
   s=pg.evaluate(SNAP)
   check("light theme: cream/light page, dark muted credit, no frame",
         s["credit"]["color"]=="rgb(93, 99, 108)" and s["vortexMaps"]["bg"] in TRANSPARENT,s["credit"])
   pg.evaluate("()=>document.getElementById('globeSources').scrollIntoView({block:'end'})")
   pg.screenshot(path=str(SHOTS/"v1131-1440x1000-light-after.png"))
   pg.evaluate("()=>document.getElementById('btnTheme').click()");pg.wait_for_timeout(400)

   pg.locator("#globeCard").evaluate("e=>e.focus()")
   pg.keyboard.press("Tab");pg.keyboard.press("Shift+Tab")
   focus=pg.evaluate("""()=>{const e=document.getElementById('globeCard');return {active:document.activeElement===e,
      focus:e.matches(':focus-visible'),shadow:getComputedStyle(e).boxShadow};}""")
   check("keyboard focus ring remains on globe",focus["active"] and focus["focus"] and focus["shadow"]!="none",focus)

   pg.evaluate("()=>{document.activeElement.blur();document.getElementById('globeCard').classList.add('is-pseudo-fs');}")
   pg.wait_for_timeout(250)
   fs=pg.evaluate("""()=>{const g=document.getElementById('globeCard'),s=getComputedStyle(g),c=document.getElementById('globeSources');
      return {bg:s.backgroundColor,border:s.borderTopWidth,borderColor:s.borderTopColor,parent:c.parentElement.id};}""")
   check("fullscreen globe keeps opaque borderless page background",fs["bg"]=="rgb(8, 9, 10)" and
         (fs["border"]=="0px" or fs["borderColor"] in TRANSPARENT) and fs["parent"]=="globeCard",fs)
   pg.evaluate("()=>document.getElementById('globeCard').classList.remove('is-pseudo-fs')")
   pg.wait_for_timeout(250)
   check("credit returns after fullscreen",pg.evaluate("()=>document.getElementById('globeSources').parentElement.id")=="vortexMaps")

  pg.evaluate("()=>document.getElementById('aboutDetails').open=false")
  pg.evaluate("()=>document.getElementById('globeSources').click()")
  pg.wait_for_timeout(400)
  about=pg.evaluate("""()=>{const d=document.getElementById('aboutDetails'),r=document.getElementById('aboutData').getBoundingClientRect();
     return {open:d.open,top:r.top,bottom:r.bottom,focus:window.PVFocus.isOpen()};}""")
  check(f"{w}x{h}: credit opens About this data",about["open"] and about["top"]<h and about["bottom"]>0,about)
  if w==1440:
   pg.reload(wait_until="domcontentloaded");pg.wait_for_timeout(1200)
   check("credit after page reload",pg.evaluate("()=>document.getElementById('globeSources').textContent")==EXPECT["btnModelGfs"])
   pg.evaluate("()=>document.querySelector('#vortexMaps > .pv-focus-btn').click()");pg.wait_for_timeout(700)
   click(pg,"btnModelAifs")
   check("focus mode credit follows model",pg.evaluate("()=>document.getElementById('globeSources').textContent")==EXPECT["btnModelAifs"])
   pg.evaluate("()=>document.getElementById('aboutDetails').open=false")
   pg.evaluate("()=>document.getElementById('globeSources').click()");pg.wait_for_timeout(400)
   check("focus mode credit closes focus and opens About this data",
         pg.evaluate("()=>!window.PVFocus.isOpen() && document.getElementById('aboutDetails').open"))
  new_errors=[e for e in errors["after"] if e not in errors["before"]]
  check(f"{w}x{h}: no new page errors",not new_errors,errors)
  for ctx in contexts:ctx.close()
 b.close()
srv.shutdown()
passed=sum(ok for _,ok,_ in results)
print(f"=== VERIFY PVE v1.13.1 SUMMARY: {passed}/{len(results)} PASSED ===")
sys.exit(0 if passed==len(results) else 1)
