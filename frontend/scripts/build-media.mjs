#!/usr/bin/env node
// Optimise ./reference media for the story page (ffmpeg + ffprobe only, no npm deps).
// Usage: node scripts/build-media.mjs [--ref reference] [--out public/media] [--inject dist/index.html] [--max-mb 10]
// Inputs (exact names; other files such as duplicates are ignored):
//   takeoff.<video>  scrub clip      runway.<video>  idle loop      night.<video|image>   day.<video|image>   aircraft.<png|webp>
// Missing inputs are skipped silently. Fails (exit 1) if ffmpeg is missing while work exists, or any output > --max-mb.
import {spawnSync} from "node:child_process";import fs from "node:fs";import path from "node:path";
const arg=(k,d)=>{const i=process.argv.indexOf(k);return i>0?process.argv[i+1]:d};
const REF=arg("--ref","reference"),OUT=arg("--out","public/media"),HTML=arg("--inject",""),MAX=+arg("--max-mb","10")*1048576,MB=1048576;
const files=fs.existsSync(REF)?fs.readdirSync(REF):[];
const find=(n,ext)=>files.find(f=>new RegExp(`^${n}\\.(${ext})$`,"i").test(f));
const VID="mp4|mov|m4v|webm|mkv",IMG="jpe?g|png|webp|avif",src={};
for(const n of["takeoff","runway"])src[n]=find(n,VID);
for(const n of["day","night"])src[n]=find(n,VID)||find(n,IMG);
src.aircraft=find("aircraft","png|webp");
const work=Object.entries(src).filter(([,v])=>v);
if(work.length&&(spawnSync("ffmpeg",["-version"]).status!==0||spawnSync("ffprobe",["-version"]).status!==0)){
 console.error("build-media: ffmpeg/ffprobe not found on PATH. Install ffmpeg and re-run (Windows: winget install Gyan.FFmpeg | macOS: brew install ffmpeg | Linux: apt install ffmpeg).");process.exit(1)}
fs.mkdirSync(OUT,{recursive:true});
const outs=[],man={},rel=f=>"media/"+path.basename(f),dst=n=>{const f=path.join(OUT,n);outs.push(f);return f};
const enc=a=>{const r=spawnSync("ffmpeg",["-y","-v","error",...a],{encoding:"utf8"});if(r.status!==0){console.error("ffmpeg failed:\n"+r.stderr);process.exit(1)}return r.status===0};
const ok=a=>spawnSync("ffmpeg",["-y","-v","error",...a]).status===0;
const probe=f=>{const j=JSON.parse(spawnSync("ffprobe",["-v","error","-select_streams","v:0","-show_entries","stream=avg_frame_rate:format=duration","-of","json",f],{encoding:"utf8"}).stdout);const[a,b]=j.streams[0].avg_frame_rate.split("/").map(Number);return{duration:+(+j.format.duration).toFixed(3),fps:+(a/b).toFixed(3)}};
const vf=h=>h==1080?"scale='min(1920,iw)':-2":"scale=-2:720";
const h264=(i,o,h,crf,scrub)=>enc(["-i",i,"-an","-vf",vf(h),"-c:v","libx264","-crf",""+crf,...(scrub?["-g","5","-keyint_min","5","-sc_threshold","0"]:[]),"-pix_fmt","yuv420p","-movflags","+faststart",o]);
const vp9=(i,o,crf,scrub)=>enc(["-i",i,"-an","-vf",vf(720),"-c:v","libvpx-vp9","-b:v","0","-crf",""+crf,"-row-mt","1",...(scrub?["-g","5","-keyint_min","5"]:[]),o]);
const poster=(i,o,ss)=>enc([...(ss<0?["-sseof",""+ss]:["-ss",""+ss]),"-i",i,"-frames:v","1","-vf",vf(1080),"-c:v","libwebp","-quality","80",o]);
function clip(n,file,scrub){const i=path.join(REF,file),m={...probe(i),poster:rel(dst(n+"-poster.webp")),mp4:{},webm:{}};
 poster(i,path.join(OUT,n+"-poster.webp"),scrub?0:.5);
 if(scrub){m.posterEnd=rel(dst(n+"-end-poster.webp"));poster(i,path.join(OUT,n+"-end-poster.webp"),-.3)}
 for(const h of[1080,720]){const o=dst(`${n}-${h}.mp4`);h264(i,o,h,scrub?24:26,scrub);m.mp4[h]=rel(o)}
 const w=dst(`${n}-720.webm`);vp9(i,w,scrub?34:36,scrub);m.webm[720]=rel(w);man[n]=m}
function genVideo(n,file){const i=path.join(REF,file),o=dst(n+".mp4"),w=dst(n+".webm"),p=dst(n+"-poster.webp");
 h264(i,o,1080,26,false);vp9(i,w,36,false);poster(i,p,.5);man[n]={type:"video",mp4:rel(o),webm:rel(w),poster:rel(p)}}
function genImage(n,file){const i=path.join(REF,file),v="scale='min(2560,iw)':-2",w=dst(n+".webp"),j=dst(n+".jpg"),a=path.join(OUT,n+".avif");
 enc(["-i",i,"-vf",v,"-c:v","libwebp","-quality","82",w]);enc(["-i",i,"-vf",v,"-q:v","4",j]);
 const o={type:"image",webp:rel(w),jpg:rel(j)};if(ok(["-i",i,"-vf",v,"-c:v","libaom-av1","-crf","32","-still-picture","1",a])&&fs.existsSync(a)){outs.push(a);o.avif=rel(a)}man[n]=o}
function aircraft(file){const i=path.join(REF,file),v="scale='min(1600,iw)':-2",w=dst("aircraft.webp"),p=dst("aircraft.png");
 enc(["-i",i,"-vf",v,"-c:v","libwebp","-quality","90",w]);enc(["-i",i,"-vf",v,"-compression_level","9",p]);man.aircraft={webp:rel(w),png:rel(p)}}
if(src.takeoff)clip("takeoff",src.takeoff,true);
if(src.runway)clip("runway",src.runway,false);
for(const n of["day","night"])if(src[n])(new RegExp(`\\.(${VID})$`,"i").test(src[n])?genVideo:genImage)(n,src[n]);
if(src.aircraft)aircraft(src.aircraft);
if(!work.length)console.log(`build-media: no media in ${REF}, wrote an empty manifest`);
let total=0,bad=0;
for(const f of outs){const s=fs.statSync(f).size;total+=s;const big=s>MAX;if(big)bad++;console.log(`${(s/MB).toFixed(2).padStart(7)} MB  ${path.basename(f)}${big?"  <-- EXCEEDS "+(MAX/MB)+" MB":""}`)}
if(outs.length)console.log(`${(total/MB).toFixed(2).padStart(7)} MB  total`);
if(bad){console.error(`build-media: FAILED, ${bad} file(s) over the limit`);process.exit(1)}
const json=JSON.stringify(man);fs.writeFileSync(path.join(OUT,"manifest.json"),json);
if(HTML){const h=fs.readFileSync(HTML,"utf8"),re=/(<script id="media-manifest" type="application\/json">)[\s\S]*?(<\/script>)/;
 if(!re.test(h)){console.error("build-media: media-manifest script tag not found in "+HTML);process.exit(1)}fs.writeFileSync(HTML,h.replace(re,(m,a,b)=>a+json+b))}
console.log("manifest written"+(HTML?" and injected into "+HTML:""));
