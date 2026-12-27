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
const failures=[];
for(const [label,check] of Object.entries({
customer:async()=>{await size(430,850);await nav('http://127.0.0.1:8871/','Search this shop');await wait('Assam Tea');await wait('Out of stock');const prices=await content();if(prices.includes('115.00')||prices.includes('160.00'))throw Error('Old MRP still rendered');await shot('customer-products-mobile');await size(1200,850);await shot('customer-storefront-desktop');await tap('Offers');await wait('Weekend pantry promotion');await wait('Confirm terms and availability at the shop');await shot('customer-offers');await tap('Reviews');await wait('Thank you for visiting our shop.');await shot('customer-reviews');await tap('About shop');await wait('Business hours');await shot('customer-about');},
owner:async()=>{await size(430,850);await nav('http://127.0.0.1:8872/','Cover banner');await shot('owner-banner-mobile');await size(1180,850);await shot('owner-manage-storefront');await nav('http://127.0.0.1:8872/?screen=offers','Offer title');await shot('owner-offer-management');await nav('http://127.0.0.1:8872/?screen=reviews','Easy to find and helpful staff.');await shot('owner-customer-reviews');},
admin:async()=>{await size(1280,860);await nav('http://127.0.0.1:8873/sys-ops-x9q7','Storefront Moderation');await tap('Storefront Moderation');await wait('Isolated moderation fixture');await shot('admin-change-requests-and-moderation');
await ev("document.querySelector('input[aria-label=\"Decision reason\"]').focus()");
await send('Input.insertText',{text:'Verified in the isolated Chrome preview'});
await tap('hide');await wait('Hidden');await shot('admin-review-hidden');
await ev("document.querySelector('input[aria-label=\"Decision reason\"]').focus()");
await send('Input.insertText',{text:'Restore isolated fixture'});
await tap('restore');await wait('Visible');console.log('Chrome moderation hide and restore verified');}
})){try{await check();}catch(e){failures.push(label);console.log(label+': '+e.message);}}
if(failures.length)process.exitCode=1;
}finally{if(ws)ws.close();chrome.kill();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
