/** Suzent's policy for agent-written HTML: inline code runs, nothing is loaded or sent. */
const CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'";

const BASE = `<style>
:root{--fg:#18181b;--mute:#52525b;--line:#d4d4d8;--soft:#f5f5f5;--blue:#2563eb;color-scheme:light}
:root[data-theme=dark]{--fg:#f4f4f5;--mute:#a1a1aa;--line:#3f3f46;--soft:#27272a;--blue:#93c5fd;color-scheme:dark}
*{box-sizing:border-box}body{margin:0;padding:18px;color:var(--fg);font:14px/1.5 system-ui,sans-serif}
.row{display:grid;grid-template-columns:100px 1fr 64px;gap:12px;align-items:center;margin:8px 0}
.row b{text-align:right;font-variant-numeric:tabular-nums}input{width:100%;accent-color:var(--blue)}
.mute{color:var(--mute);font-size:12px}.big{font-size:28px;font-weight:700;font-variant-numeric:tabular-nums}
button{font:600 12px system-ui;padding:7px 12px;border:1px solid var(--line);background:var(--soft);color:var(--fg);cursor:pointer}
svg,canvas{display:block;width:100%}
</style>
<script>
addEventListener('message',e=>{if(e.data&&e.data.type==='a2ui:theme')document.documentElement.dataset.theme=e.data.theme});
const $=id=>document.getElementById(id);
const send=(action,context)=>parent.postMessage({type:'a2ui:action',action,context},'*');
addEventListener('load',()=>new ResizeObserver(()=>parent.postMessage({type:'a2ui:resize',height:Math.ceil(document.body.getBoundingClientRect().height)},'*')).observe(document.body));
</script>`;

const SAVINGS = `<div class="mute">Balance after <span id="after"></span> years</div><div class="big" id="total"></div>
<label class="row"><span>Per month</span><input id="m" type="range" min="50" max="1000" step="50" value="300"><b id="mv"></b></label>
<label class="row"><span>Yearly return</span><input id="r" type="range" min="0" max="10" step="0.5" value="5"><b id="rv"></b></label>
<label class="row"><span>Years</span><input id="y" type="range" min="5" max="40" value="20"><b id="yv"></b></label>
<svg viewBox="0 0 600 120" height="120" preserveAspectRatio="none"><path id="area" fill="var(--blue)" opacity=".18"/><path id="line" fill="none" stroke="var(--blue)" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg>
<p style="margin:12px 0 0"><button id="use">Use this plan</button></p>
<script>
let total=0;
function draw(){const m=+$('m').value,r=+$('r').value/1200,y=+$('y').value,v=[0];let b=0;
for(let i=1;i<=y*12;i++){b=b*(1+r)+m;if(i%12===0)v.push(b)}total=Math.round(b);
$('total').textContent='€'+total.toLocaleString('en');$('after').textContent=$('yv').textContent=y;$('mv').textContent='€'+m;$('rv').textContent=$('r').value+'%';
const d=v.map((q,i)=>(i?'L':'M')+(i/y*600)+' '+(118-q/b*110)).join('');$('line').setAttribute('d',d);$('area').setAttribute('d',d+'L600 120L0 120Z')}
document.querySelectorAll('input').forEach(i=>i.oninput=draw);draw();
$('use').onclick=()=>send('use_plan',{per_month:+$('m').value,years:+$('y').value,balance:total});
</script>`;

const ORBITS = `<canvas id="c" height="240"></canvas>
<label class="row"><span>Launch speed</span><input id="v" type="range" min="40" max="135" value="88"><b id="vv"></b></label>
<div class="mute" id="note"></div>
<script>
const c=$('c'),g=c.getContext('2d'),still=matchMedia('(prefers-reduced-motion: reduce)').matches;
let p,trail,state;
function reset(){const s=+$('v').value/100;p={x:0,y:-80,vx:s*1.9,vy:0};trail=[];state='';$('vv').textContent=$('v').value+'%'}
function step(){if(state)return;for(let i=0;i<4;i++){const d=Math.hypot(p.x,p.y);if(d<17){state='It hits the planet. Try a faster launch.';return}if(d>420){state='It escapes. Slow it down to keep it in orbit.';return}
const a=-288.8/(d*d*d);p.vx+=p.x*a*.25;p.vy+=p.y*a*.25;p.x+=p.vx*.25;p.y+=p.vy*.25}trail.push([p.x,p.y]);if(trail.length>420)trail.shift()}
function draw(){const w=c.clientWidth,q=devicePixelRatio||1;if(c.width!==w*q){c.width=w*q;c.height=240*q;c.style.height='240px'}
const css=getComputedStyle(document.documentElement),blue=css.getPropertyValue('--blue'),fg=css.getPropertyValue('--fg');
g.setTransform(q,0,0,q,0,0);g.clearRect(0,0,w,240);g.translate(w/2,120);g.scale(.8,.8);
g.strokeStyle=blue;g.lineWidth=2;for(let i=1;i<trail.length;i++){g.globalAlpha=i/trail.length*.7;g.beginPath();g.moveTo(...trail[i-1]);g.lineTo(...trail[i]);g.stroke()}
g.globalAlpha=1;g.fillStyle=fg;g.beginPath();g.arc(0,0,15,0,7);g.fill();g.fillStyle=blue;g.beginPath();g.arc(p.x,p.y,6,0,7);g.fill();
$('note').textContent=state||'100% gives a circle. Slower falls inward, faster swings wide.'}
function settle(){for(let i=0;i<400;i++)step();draw()}
$('v').oninput=()=>{reset();if(still)settle()};reset();
if(still)settle();else(function loop(){step();draw();requestAnimationFrame(loop)})();
</script>`;

const PHONE_HOME = `<p style="margin:0 0 12px">This page wants to send something out. Let it try.</p>
<button id="go">Try all three</button>
<div id="log" style="margin-top:14px;min-height:96px"></div>
<script>
const row=(what,result)=>{const d=document.createElement('div');d.className='row';d.style.gridTemplateColumns='1fr auto';d.innerHTML='<span></span><b></b>';d.children[0].textContent=what;d.children[1].textContent=result;$('log').append(d)};
const image=()=>new Promise(done=>{const i=new Image();i.onload=()=>done('Loaded');i.onerror=()=>done('Blocked');i.src='https://suzent.com/img/logo.svg?'+Date.now()});
$('go').onclick=async()=>{$('log').textContent='';
let r;try{await fetch('https://suzent.com/',{mode:'no-cors'});r='Sent'}catch{r='Blocked'}row('Fetch a web address',r);
row('Load a remote image',await image());
try{parent.document.title;r='Read'}catch{r='Blocked'}row('Read the page around it',r)};
</script>`;

export const PAGES: readonly { name: string; html: string }[] = [
  { name: "Savings", html: SAVINGS },
  { name: "Orbits", html: ORBITS },
  { name: "Phone home", html: PHONE_HOME },
];

export function sealedDocument(html: string): string {
  return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}">${BASE}</head><body>${html}</body></html>`;
}
