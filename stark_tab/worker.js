importScripts("page.js");
let session;
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));

// Only a return to the original tab matters. A background page can miss a
// visibility event, so do not rely on the document alone for stale approvals.
chrome.tabs.onActivated.addListener(({tabId})=>{
  if (session && tabId===session.tab) session.activation++;
});

async function target(s) {
  if (session!==s || Date.now()>s.until) throw Error();
  const tab=await chrome.tabs.get(s.tab);
  if (!tab.active || !tab.url || new URL(tab.url).origin!==s.origin || tab.incognito) throw Error();
  return tab;
}

async function run(s,request) {
  const activation=s.activation;
  await target(s);
  if (request.origin!==s.origin || session!==s || activation!==s.activation) throw Error();
  const prefix=activation+":";
  if (request.op!=="observe") {
    if (!request.gen?.startsWith(prefix)) throw Error();
    request={...request,gen:request.gen.slice(prefix.length)};
  }
  // No eval, all-frames, tab creation or tab activation. Each invocation names
  // the exact originally shared tab, and the page rechecks visibility and identity.
  const [{result}]=await chrome.scripting.executeScript({
    target:{tabId:s.tab,frameIds:[0]},func:starkPage,args:[request],world:"ISOLATED"
  });
  if (session!==s || activation!==s.activation) throw Error();
  if (request.op==="observe" && result?.gen) result.gen=prefix+result.gen;
  if (request.op==="navigate" && result?.sent) {
    for(let i=0;i<100;i++) {
      const tab=await target(s);
      if(tab.status==="complete" && tab.url===request.dest) return result;
      await sleep(100);
    }
    throw Error();
  }
  return result;
}

async function pair(msg,respond) {
  let replied=false;
  const [port,key]=msg.code.split("-");
  const s={tab:msg.tab,activation:0,origin:new URL(msg.url).origin,until:Date.now()+600000,abort:new AbortController()};
  session?.abort.abort();
  session=s;
  try {
    if ((await target(s)).url!==msg.url) throw Error();
    let data={start:true,url:msg.url};
    while (session===s && Date.now()<s.until) {
      const r=await fetch("http://127.0.0.1:"+port+"/stark",{
        method:"POST",headers:{"Content-Type":"application/json"},cache:"no-store",
        credentials:"omit",redirect:"error",signal:s.abort.signal,
        body:JSON.stringify({key,tab:s.tab,...data})
      });
      if (!r.ok) break;
      const next=await r.json();
      if (next.end || session!==s) break;
      if (!replied) {respond(true);replied=true;}
      data={};
      if (next.request) {
        let reply;
        try {reply=await run(s,next.request);} catch {reply={error:"changed"};}
        data={seq:next.seq,reply:reply || {error:"unknown"}};
      }
    }
  } finally {
    if (!replied) respond(false);
    if (session===s) session=null;
  }
}

chrome.runtime.onMessage.addListener((msg,sender,respond)=>{
  if (sender.id!==chrome.runtime.id || sender.url!==chrome.runtime.getURL("popup.html")) return;
  if (msg.end) {
    session?.abort.abort();
    session=null;
    respond(true);
    return;
  }
  if (!/^\d{4,5}-[a-f0-9]{32}$/.test(msg.code)) return;
  pair(msg,respond).catch(()=>{});
  return true;
});
