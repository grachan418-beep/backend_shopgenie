const fs=require('node:fs'),path=require('node:path'),{spawn}=require('node:child_process');
const sleep=t=>new Promise(r=>setTimeout(r,t));
(async()=>{
const folder=path.join(process.env.LOCALAPPDATA,'ShopGenie','storefront-preview-pg'), tokens=JSON.parse(fs.readFileSync(path.join(folder,'sessions.json')));
const profile=fs.mkdtempSync(path.join(folder,'chrome-'));
const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',['--headless=new','--no-first-run','--disable-background-networking','--disable-extensions','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore',windowsHide:true});
let ws;
try{
const portFile=path.join(profile,'DevToolsActivePort');
for(let i=0;i<100&&!fs.existsSync(portFile);i++)await sleep(200);
const port=fs.readFileSync(portFile,'utf8').split(/\r?\n/)[0];
const tabs=await(await fetch('http://127.0.0.1:'+port+'/json/list')).json();ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
await new Promise(r=>ws.onopen=r);let id=0;const jobs=new Map();
ws.onmessage=e=>{const m=JSON.parse(e.data);if(jobs.has(m.id)){jobs.get(m.id)(m);jobs.delete(m.id);}};
const send=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;jobs.set(n,m=>m.error?reject(Error(m.error.message)):resolve(m.result));ws.send(JSON.stringify({id:n,method,params}));});
const ev=async expression=>(await send('Runtime.evaluate',{expression,returnByValue:true})).result.value;
await send('Page.enable');
await send('Page.addScriptToEvaluateOnNewDocument',{source:`if(location.origin==='http://127.0.0.1:8872')sessionStorage.setItem('preview_owner',${JSON.stringify(tokens.owner)});if(location.origin==='http://127.0.0.1:8873')sessionStorage.setItem('shopgenie_dev_access_token',${JSON.stringify(tokens.admin)});`});
const content=()=>ev("document.body.innerText+' '+[...document.querySelectorAll('[aria-label]')].map(x=>x.getAttribute('aria-label')).join(' ')");
async function wait(s){for(let n=0;n<45;n++){if((await content()||'').includes(s))return;await sleep(400);}throw Error('Missing '+s+'; visible: '+String(await content()).slice(0,350));}
const size=(width,height)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
async function nav(url,label){await send('Page.navigate',{url});await wait(label);}
async function tap(label){
const pos=await ev(`(()=>{const e=[...document.querySelectorAll('button,flt-semantics,[role=button],span')].find(x=>x.textContent.trim()===${JSON.stringify(label)}||x.getAttribute('aria-label')===${JSON.stringify(label)});if(!e)return null;const b=e.getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2}})()`);
if(!pos)throw Error('No control '+label);
for(const type of ['mousePressed','mouseReleased'])await send('Input.dispatchMouseEvent',{...pos,type,button:'left',clickCount:1});}
const output=path.join(__dirname,'populated-screenshots');fs.mkdirSync(output,{recursive:true});
async function shot(name){await sleep(450);const {data}=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});fs.writeFileSync(path.join(output,name+'.png'),Buffer.from(data,'base64'));console.log('Captured '+name);}
await size(430,850);
await send('Page.navigate',{url:'http://127.0.0.1:8766/'});
await sleep(6500);
async function click(x,y){for(const type of ['mousePressed','mouseReleased'])await send('Input.dispatchMouseEvent',{x,y,type,button:'left',clickCount:1});}
await click(385,27);
await sleep(3000);
await shot('live-reference-entry');
for(const [label,x] of [['home',42],['map',128],['ai-scan',215],['search',301],['smart-bag',389]]){
 await click(x,812); await sleep(1600); await shot('live-reference-'+label);
}
}finally{if(ws)ws.close();chrome.kill();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
