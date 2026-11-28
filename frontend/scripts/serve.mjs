#!/usr/bin/env node
// Tiny static server WITH HTTP Range support (needed for video scrubbing). Usage: node scripts/serve.mjs <dir> [port]
import http from "node:http";import fs from "node:fs";import path from "node:path";
const root=path.resolve(process.argv[2]||"."),port=+(process.argv[3]||8080);
const T={".html":"text/html",".mp4":"video/mp4",".webm":"video/webm",".webp":"image/webp",".png":"image/png",".json":"application/json",".js":"text/javascript",".css":"text/css"};
http.createServer((q,r)=>{const u=decodeURIComponent(q.url.split("?")[0]);let f=path.join(root,u==="/"?"index.html":u);
 if(!f.startsWith(root)||!fs.existsSync(f)||fs.statSync(f).isDirectory()){r.writeHead(404);return r.end("not found")}
 const n=fs.statSync(f).size,h={"Content-Type":T[path.extname(f)]||"application/octet-stream","Accept-Ranges":"bytes"},m=/^bytes=(\d*)-(\d*)$/.exec(q.headers.range||"");
 if(m){let a=m[1]===""?n-+m[2]:+m[1],b=m[1]===""||m[2]===""?n-1:Math.min(+m[2],n-1);
  if(a>b||a>=n){r.writeHead(416,{"Content-Range":`bytes */${n}`});return r.end()}
  r.writeHead(206,{...h,"Content-Range":`bytes ${a}-${b}/${n}`,"Content-Length":b-a+1});return fs.createReadStream(f,{start:a,end:b}).pipe(r)}
 r.writeHead(200,{...h,"Content-Length":n});fs.createReadStream(f).pipe(r)}).listen(port,()=>console.log("serving",root,"on",port));
