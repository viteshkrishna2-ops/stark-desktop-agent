"""Offline acceptance fixture. Run with a sandbox-capable local Playwright browser."""
from threading import Event
from dynamic_draft import Scope, View, Control, DraftReview, check

SCOPE = Scope("https://catalog.invalid/items","Blue Orchid","blue-2","Check light levels.")
HTML = """<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<input type=search aria-label="Find items" autocomplete=off>
<section></section><article></article>
<script>
const search=document.querySelector('input'), list=document.querySelector('section'),
      detail=document.querySelector('article');
search.oninput=()=>{
  list.replaceChildren(); detail.replaceChildren();
  for(const [name,key] of [['Blue Orchid Mini','blue-1'],['Blue Orchid','blue-2'],['Fern','fern'],['Mira Sample Two','test-2'],['Mira Sample','test-1']]){
    if(!name.includes(search.value))continue;
    const b=document.createElement('button');
    b.type='button'; b.dataset.key=key; b.textContent=name;
    b.onclick=()=>{
      const h=document.createElement('h2'), t=document.createElement('textarea');
      h.textContent=name; h.dataset.key=t.dataset.key=key;
      t.setAttribute('aria-label','Local draft');
      detail.replaceChildren(h,t);
    };
    list.append(b);
  }
};
</script>"""

# Private handle bound to one document. The site never supplies script or selectors.
BRIDGE = r"""() => {
  const ids=new WeakMap(), doc=crypto.randomUUID();
  let next=0, revision=0, last='';
  function snapshot(){
    if(document.querySelector('form,iframe,dialog,[contenteditable],a,input:not([type=search])'))
      throw Error('unexpected control');
    const nodes=Array.from(document.querySelectorAll('input,button,h2,textarea'));
    if(nodes.length>40)throw Error('limit');
    const controls=nodes.map(n=>{
      if(!n.isConnected || n.disabled || n.readOnly || n.form || n.closest('[inert],[hidden]') ||
         !n.getClientRects().length || getComputedStyle(n).visibility!=='visible')
        throw Error('unavailable');
      if(!ids.has(n))ids.set(n,++next);
      const role={INPUT:'searchbox',BUTTON:'button',H2:'heading',TEXTAREA:'textbox'}[n.tagName];
      return [ids.get(n),role,n.getAttribute('aria-label')||n.innerText,n.dataset.key||'',n.value||''];
    });
    const stamp=JSON.stringify(controls);
    if(stamp!==last){revision++;last=stamp}
    return {nodes,view:[location.href,doc,revision,controls]};
  }
  return request=>{
    const {nodes,view}=snapshot();
    if(!request)return view;
    const [expected,token,action,value]=request;
    if(JSON.stringify(expected)!==JSON.stringify(view))throw Error('changed');
    const n=nodes.find(e=>ids.get(e)===token);
    if(!n)throw Error('detached');
    if(action==='detail' && n.tagName==='BUTTON' && n.type==='button' && value===''){
      n.click();return;
    }
    if(!((action==='search' && n.tagName==='INPUT' && n.type==='search') ||
         (action==='draft' && n.tagName==='TEXTAREA')) || n.value)throw Error('blocked');
    n.value=value;
    n.dispatchEvent(new Event('input',{bubbles:true}));
  };
}"""


class FixturePort:
    def __init__(self,page,violations):
        self.page,self.violations = page,violations
        self.bridge = page.evaluate_handle(BRIDGE)

    def guard(self):
        check(not self.violations and self.page.context.pages==[self.page]
              and len(self.page.frames)==1 and self.page.url==SCOPE.url)

    def observe(self):
        self.guard()
        url,doc,rev,nodes = self.bridge.evaluate("fn=>fn(null)")
        return View(url,doc,rev,tuple(Control(*n) for n in nodes))

    def apply(self,expected,target,action,value):
        self.guard()
        rows = [[c.token,c.role,c.name,c.key,c.value] for c in expected.controls]
        self.bridge.evaluate("(fn,args)=>fn(args)",[
            [expected.url,expected.document,expected.revision,rows],target.token,action,value])
        self.guard()


def synthetic_scope(command):
    # Test data only. Never resolve a real contact or send anything.
    import re
    match = re.fullmatch(r"(?:open (?:web whatsapp|whatsapp web) and )?message (.+)",command,re.I)
    check(match is not None)
    directory = (("Mira Sample","test-1"),("Mira Sample Two","test-2"))
    hits = [(name,key) for name,key in directory
            if match[1].lower().startswith(name.lower()+" ")]
    check(len(hits)==1)
    name,key = hits[0]
    scope = Scope(SCOPE.url,name,key,match[1][len(name)+1:])
    scope.validate()
    return scope


def acceptance(cancel=False,scope=SCOPE):
    check(scope.url==SCOPE.url)
    from practice_browser import browser_path
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, chromium_sandbox=True,
                                    executable_path=str(browser_path()))
        try:
            ctx = browser.new_context(offline=True,accept_downloads=False,
                                      service_workers="block",permissions=[])
            page = ctx.new_page()
            violations = []
            opened = []
            def route(r):
                req = r.request
                if (not opened and req.url==scope.url and req.method=="GET"
                        and req.is_navigation_request() and req.frame==page.main_frame):
                    opened.append(True)
                    r.fulfill(status=200,content_type="text/html",body=HTML)
                else:
                    violations.append(True)
                    r.abort()
            ctx.route("**/*",route)
            ctx.on("page",lambda _:violations.append(True))
            page.on("download",lambda _:violations.append(True))
            page.on("dialog",lambda d:(violations.append(True),d.dismiss()))
            page.goto(scope.url,timeout=5000)
            port = FixturePort(page,violations)
            stop = Event()
            review = DraftReview(scope,port,stop)
            def progress(action):
                if cancel and action=="draft":
                    stop.set()
            result = review.run(scope,progress)
            steps = ("search","detail") if cancel else ("search","detail","draft")
            check(result.verified==steps and not violations and opened==[True])
            heading = page.get_by_role("heading",name=scope.item,exact=True)
            draft = page.get_by_role("textbox",name="Local draft",exact=True)
            check(heading.get_attribute("data-key")==draft.get_attribute("data-key")==scope.key)
            check(draft.input_value()==("" if cancel else scope.draft))
            check(not violations and page.locator("form").count()==0)
            print("Exact detail and draft verified",steps)
            print(result.status)
        finally:
            browser.close()


if __name__=="__main__":
    acceptance()
    acceptance(True)
    acceptance(scope=synthetic_scope("open web WhatsApp and message Mira Sample hi"))
