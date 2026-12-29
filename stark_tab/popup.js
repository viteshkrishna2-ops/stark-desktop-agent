const el=id=>document.getElementById(id);
(async()=>{
  // Only the active tab in the window where the user invoked the extension.
  const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
  if (!tab?.url?.startsWith("https://") || tab.incognito) {
    el("site").textContent="Select a public HTTPS tab in a normal window.";
    return;
  }
  const url=new URL(tab.url);
  if (url.search || url.username || url.password) {
    el("site").textContent="Start from a public page without query parameters.";
    return;
  }
  el("site").textContent=url.origin+url.pathname;
  el("share").disabled=false;
  el("share").onclick=async()=>{
    const code=el("code").value.trim();
    if (!/^\d{4,5}-[a-f0-9]{32}$/.test(code)) {
      el("status").textContent="Paste the full one-time code from Stark.";
      return;
    }
    el("code").value="";
    el("status").textContent="Pairing…";
    const ok=await chrome.runtime.sendMessage({tab:tab.id,url:tab.url,code});
    el("status").textContent=ok?"Connected. Approve reading and scrolling together in Stark. Review other actions separately.":"Could not pair. Check the code and active tab.";
  };
})();
el("end").onclick=async()=>{
  await chrome.runtime.sendMessage({end:true});
  el("status").textContent="Sharing stopped.";
};
