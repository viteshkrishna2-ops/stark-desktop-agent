// The same fixed observer runs inside isolated Edge and the extension's isolated world.
// Arguments are data. No supplied code, selectors, existing field contents or cookies.
function starkPage(req) {
  const clean = (s, n = 120) => (s || "").replace(/\s+/g, " ").trim().slice(0,n);
  const visible = e => e.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
    e.getClientRects().length && !e.closest('[inert],[aria-hidden="true"]');
  const blocked = /password|passcode|credit|debit|card.number|cvc|cvv|credential|payment|checkout|billing|secret|token|one.time|address|e-?mail|phone|\botp\b|\bpin\b/i;
  const risky = /\b(submit|save|send|post|share|publish|delete|remove|purchase|buy|order|pay|cart|confirm|accept|agree|apply|billing|checkout|subscribe|unsubscribe|message|login|logout|sign in|sign up|register|download|upload|book|invite|grant|allow|authorize|transfer|donate|reset|reply|vote|follow|join)\b/i;
  if (location.protocol !== "https:" || window.top !== window || document.visibilityState !== "visible" ||
      (req.origin && location.origin !== req.origin)) return {error:"inactive"};
  if ([...document.querySelectorAll('dialog[open],[role=dialog][aria-modal=true],input[type=password]')]
      .some(visible)) return {error:"private"};
  let state=globalThis.__starkSeen;
  if (!state) {
    state=globalThis.__starkSeen={ids:new WeakMap(),next:1,generation:crypto.randomUUID()};
    // Switching away and back invalidates even an otherwise identical document.
    const invalidate=()=>{state.generation=crypto.randomUUID();};
    document.addEventListener("visibilitychange",invalidate,true);
    window.addEventListener("pagehide",invalidate,true);
  }
  const gen = state.generation;
  const url = location.href;
  const describe = e => {
    if (!visible(e) || e.matches(':disabled,[aria-disabled=true]') || e.closest('[contenteditable]')) return;
    const tag = e.tagName, type = e.type || "";
    let kind = tag==="A" ? "link" : tag==="SUMMARY" ? "expand" :
      tag==="TEXTAREA" || (tag==="INPUT" && ["text","search"].includes(type)) ? "fill" :
      tag==="BUTTON" || (tag==="INPUT" && ["submit","button","reset"].includes(type)) ||
      e.matches('[role=button],[role=tab]') ? "click" : "";
    if (!kind || (kind==="fill" && (e.readOnly || e.autocomplete && /cc-|password|address|email|tel|one-time/.test(e.autocomplete)))) return;
    const label = clean(e.getAttribute("aria-label") || e.labels?.[0]?.innerText ||
      (kind==="fill" ? e.placeholder : tag==="INPUT" ? e.value : e.innerText) ||
      e.title || e.querySelector('img')?.alt || e.name || e.id);
    if (!label || blocked.test([label,e.name,e.id,e.autocomplete].join(" "))) return;
    const address = raw => {
      try {
        const u=new URL(raw);
        return u.origin===location.origin && !u.username && !u.password && !u.search &&
          u.href.length<=500 ? u.href : "";
      } catch {return "";}
    };
    const href = kind==="link" ? address(e.href) : "";
    if (kind==="link" && !href) return;
    const form = e.form;
    let search = "", key = "";
    if (kind==="fill" && form && form.method==="get" && /^(q|s|query|search|term|keywords)$/i.test(e.name) &&
        (type==="search" || /search/i.test(label+" "+form.action+" "+form.getAttribute("role"))) &&
        ![...form.elements].some(x=>x!==e && x.name && !x.disabled && x.type!=="submit")) {
      search = address(form.action);
      key = e.name;
    }
    if (!state.ids.has(e)) state.ids.set(e,state.next++);
    const danger = risky.test(label) || (!!form && ["submit","reset"].includes(type)) ||
      e.hasAttribute("download") || (kind==="click" && !!form && type!=="button");
    const flag = tag==="SUMMARY" ? String(e.parentElement.open) :
      e.getAttribute("aria-expanded") ?? e.getAttribute("aria-pressed") ?? e.getAttribute("aria-selected") ?? "";
    return {id:state.ids.get(e),kind,label,href,search,key,flag,danger,occupied:kind==="fill" && !!e.value};
  };
  const els = document.querySelectorAll('a[href],summary,button,input,textarea,[role=button],[role=tab]');
  const items=[];
  let target;
  for (const e of Array.from(els).slice(0,1200)) {
    if (req.op!=="observe" && (!req.item?.id || state.ids.get(e)!==req.item.id)) continue;
    const item=describe(e);
    if (item) {
      items.push(item);
      if (req.item && item.id===req.item.id) target=e;
    }
  }
  const y=Math.round(scrollY), max=Math.max(0,document.documentElement.scrollHeight-innerHeight);
  if (req.op==="observe") {
    const phrase=clean(req.phrase).toLowerCase();
    let match="";
    if (phrase) {
      const rows=document.querySelectorAll("h1,h2,h3,h4,p,li,summary,dt,dd,caption,td,output,[role=status],article,main a");
      for (const row of Array.from(rows).slice(0,1500)) {
        if (!visible(row) || row.closest("form,[contenteditable]")) continue;
        const line=clean(row.innerText,600);
        const pos=line.toLowerCase().indexOf(phrase);
        if (pos>=0 && !blocked.test(line)) {
          const piece=line.slice(Math.max(0,pos-50),pos+phrase.length+90);
          if (!match || piece.length<match.length) match=piece;
        }
      }
    }
    return {url,gen,y,max,items,match,title:clean(document.title),limited:els.length>1200};
  }
  if (req.url!==url || req.gen!==gen || performance.timeOrigin>req.until ||
      Date.now()>req.until || !Number.isFinite(req.until)) return {error:"stale"};
  if (req.op==="scroll" && req.y===y && [-1,1].includes(req.direction)) {
    window.scrollBy({top:req.direction*Math.max(300,Math.round(innerHeight*.8)),behavior:"instant"});
    return {sent:true};
  }
  const now=target && describe(target);
  if (!now || !Object.keys(now).every(k=>now[k]===req.item[k]) || now.danger) return {error:"stale"};
  if (req.op==="fill" && now.kind==="fill" && !now.occupied && /^[a-z0-9][a-z0-9 _.,'?!-]{0,99}$/i.test(req.text)) {
    const proto=target.tagName==="TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    target.focus({preventScroll:true});
    if (!target.isConnected || target.value || !visible(target) || document.activeElement!==target ||
        !Object.keys(now).every(k=>describe(target)?.[k]===now[k])) return {error:"stale"};
    Object.getOwnPropertyDescriptor(proto,"value").set.call(target,req.text);
    target.dispatchEvent(new Event("input",{bubbles:true}));
    target.dispatchEvent(new Event("change",{bubbles:true}));
    return {sent:true};
  }
  if (req.op==="check" && now.kind==="fill") return {equal:target.value===req.text};
  if (req.op==="click" && ["click","expand"].includes(now.kind)) {
    target.click();
    return {sent:true};
  }
  if (req.op==="navigate") {
    const dest=new URL(req.dest);
    if (dest.origin!==location.origin || dest.username || dest.password) return {error:"outside"};
    if (now.kind==="link" && dest.href===now.href) {
      if (!req.direct && (!target.target || target.target==="_self")) target.click();
      else location.assign(dest.href);
      return {sent:true};
    }
    if (now.search && now.key && !now.occupied && /^[a-z0-9][a-z0-9 _.,'?!-]{0,99}$/i.test(req.text)) {
      const form=new URL(now.search);
      form.searchParams.set(now.key,req.text);
      if (form.href===dest.href) {
        location.assign(dest.href);
        return {sent:true};
      }
    }
  }
  return {error:"unsupported"};
}
