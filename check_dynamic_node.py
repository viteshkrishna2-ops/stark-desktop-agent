"""Exercise fixed fixture JS and browser bridge in Node with a minimal DOM double."""
import subprocess
from check_dynamic_draft import HTML, BRIDGE

DOM = """
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const location = {href:'https://catalog.invalid/items'};
const getComputedStyle = ()=>({visibility:'visible'});
function element(tag){
  return {tagName:tag.toUpperCase(),dataset:{},innerText:'',value:'',attrs:{},
    set textContent(v){this.innerText=v}, children:[],isConnected:true,
    getAttribute(k){return this.attrs[k]},setAttribute(k,v){this.attrs[k]=v},
    append(n){this.children.push(n)},replaceChildren(...xs){this.children=xs},
    getClientRects(){return [1]},closest(){return null},click(){this.onclick()},
    dispatchEvent(){if(this.oninput)this.oninput()}};
}
const input=element('input'), section=element('section'), article=element('article');
input.type='search'; input.setAttribute('aria-label','Find items');
const document={querySelector:s=>({input,section,article})[s]||null,
  createElement:element,querySelectorAll:()=>[input,...section.children,...article.children]};
"""
CHECK = """
let v = act(null);
act([v,v[3][0][0],'search','Blue Orchid']);
assert.throws(()=>act([v,v[3][0][0],'search','Blue Orchid']));
v=act(null);
assert.equal(v[3].length,3);
const target=v[3].find(r=>r[2]==='Blue Orchid' && r[3]==='blue-2');
assert.throws(()=>act([v,target[0],'send','']));
act([v,target[0],'detail','']);
v=act(null);
assert.equal(v[3].at(-2)[2],'Blue Orchid');
const draft=v[3].at(-1);
assert.equal(draft[3],'blue-2');
act([v,draft[0],'draft','Check light levels.']);
v=act(null);
assert.equal(v[3].at(-1)[4],'Check light levels.');
assert.throws(()=>act([v,draft[0],'draft','Overwrite']));
article.children[1]={...article.children[1]};
assert.throws(()=>act([v,target[0],'detail','']));
console.log('Fixture JS and DOM bridge verified with Node doubles, no browser.');
"""

if __name__=="__main__":
    source = HTML.split("<script>")[1].split("</script>")[0]
    subprocess.run(["node","-"],input=DOM+source+"const act=("+BRIDGE+")();"+CHECK,
                   text=True,check=True,timeout=10)
