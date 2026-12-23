/** Suzent's policy for agent-written HTML: inline code runs, nothing is loaded or sent. */
const CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'";

const BASE = `<style>
:root{--paper:#fbfaf7;--ink:#111110;--mid:#66645e;--rule:#dcd9d0;--hot:#ffe666;color-scheme:light}
:root[data-theme=dark]{--paper:#191b17;--ink:#f4f3ef;--mid:#a4a69c;--rule:#363b31;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;padding:clamp(20px,3.6vw,38px) clamp(18px,3.4vw,36px);background:var(--paper);color:var(--ink);font:15px/1.5 "Helvetica Neue",Inter,-apple-system,"Segoe UI",sans-serif}
label{display:grid;grid-template-columns:110px minmax(0,1fr) 62px;gap:16px;align-items:center;min-height:44px;border-top:1px solid var(--rule)}
label b{font-weight:500;text-align:right;font-variant-numeric:tabular-nums}
input{appearance:none;width:100%;height:24px;margin:0;background:radial-gradient(circle,var(--ink) 1.1px,transparent 1.4px) 0 50%/9px 9px repeat-x;cursor:pointer}
input::-webkit-slider-thumb{appearance:none;width:20px;height:20px;border:2px solid var(--ink);border-radius:50%;background:var(--hot)}
input::-moz-range-thumb{width:16px;height:16px;border:2px solid var(--ink);border-radius:50%;background:var(--hot)}
input:focus-visible,button:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.big{font-size:clamp(44px,8vw,72px);font-weight:500;line-height:1;letter-spacing:-.055em;font-variant-numeric:tabular-nums}
.mid{color:var(--mid)}.ask{margin:0;font-size:clamp(20px,2.7vw,27px);font-weight:500;line-height:1.2;letter-spacing:-.025em}
button{padding:11px 20px;border:1px solid var(--ink);border-radius:8px;background:var(--ink);color:var(--paper);font:500 15px inherit;font-family:inherit;cursor:pointer}
button:hover{background:var(--hot);color:#111110}
svg,canvas{display:block;width:100%}.i{fill:var(--ink)}.f{fill:var(--hot)}.d{fill:#111110}
</style>
<script>
addEventListener('message',e=>{if(e.data&&e.data.type==='a2ui:theme')document.documentElement.dataset.theme=e.data.theme});
const $=id=>document.getElementById(id);
const send=(action,context)=>parent.postMessage({type:'a2ui:action',action,context},'*');
addEventListener('load',()=>new ResizeObserver(()=>parent.postMessage({type:'a2ui:resize',height:Math.ceil(document.body.getBoundingClientRect().height)},'*')).observe(document.body));
</script>`;

const SAVINGS = `<style>.top{display:flex;flex-wrap:wrap;align-items:end;justify-content:space-between;gap:16px;margin-bottom:22px}.key{display:flex;gap:20px;margin:12px 0 20px;font-size:14px}.key span{display:flex;align-items:center;gap:8px}.key svg{width:12px;height:12px}</style>
<div class="top"><div><div class="mid" style="margin-bottom:8px">After <span id="after"></span> years you would have</div><div class="big" id="total"></div></div><button id="use">Use this plan</button></div>
<svg id="plot" viewBox="0 0 900 190" role="img" aria-label="Savings growing year by year"></svg>
<div class="key"><span><svg viewBox="0 0 12 12"><circle class="i" cx="6" cy="6" r="4.5"/></svg>What you put in</span><span><svg viewBox="0 0 12 12"><rect class="f" width="12" height="12"/><circle class="d" cx="6" cy="6" r="1.3"/></svg>What it earned</span></div>
<label>Per month<input id="m" type="range" min="50" max="1000" step="50" value="300"><b id="mv"></b></label>
<label>Yearly return<input id="r" type="range" min="0" max="10" step="0.5" value="5"><b id="rv"></b></label>
<label>Years<input id="y" type="range" min="5" max="40" value="20"><b id="yv"></b></label>
<script>
let total=0;
function draw(){const m=+$('m').value,r=+$('r').value/1200,y=+$('y').value;let b=0;const at=[0];
for(let i=1;i<=y*12;i++){b=b*(1+r)+m;at.push(b)}total=Math.round(b);
$('total').textContent='€'+total.toLocaleString('en');$('after').textContent=$('yv').textContent=y;$('mv').textContent='€'+m;$('rv').textContent=$('r').value+'%';
const w=$('plot').clientWidth||900,cols=Math.floor(w/11),rows=17;let dots='';$('plot').setAttribute('viewBox','0 0 '+cols*11+' 190');
for(let c=0;c<cols;c++){const month=Math.round((c+1)/cols*y*12),high=Math.round(at[month]/b*rows),paid=Math.min(high,Math.round(m*month/b*rows)),x=c*11;
if(high>paid)dots+='<rect class="f" x="'+x+'" y="'+(190-high*11)+'" width="11.4" height="'+(high-paid)*11+'"/>';
for(let k=0;k<high;k++)dots+='<circle class="'+(k<paid?'i':'d')+'" cx="'+(x+5.5)+'" cy="'+(184.5-k*11)+'" r="'+(k<paid?1.6+2.5*(k+1)/rows:1.1).toFixed(2)+'"/>'}
$('plot').innerHTML=dots}
document.querySelectorAll('input').forEach(i=>i.oninput=draw);draw();let width=innerWidth;addEventListener('resize',()=>{if(innerWidth!==width){width=innerWidth;draw()}});
$('use').onclick=()=>send('use_plan',{per_month:+$('m').value,years:+$('y').value,balance:total});
</script>`;

const ORBITS = `<style>body{padding-top:0}#c{height:360px;touch-action:pan-y}#note{min-height:46px;padding-top:12px}</style>
<canvas id="c"></canvas>
<label>Launch speed<input id="v" type="range" min="45" max="140" value="112"><b id="vv"></b></label>
<div class="mid" id="note" aria-live="polite"></div>
<script>
const c=$('c'),g=c.getContext('2d'),still=matchMedia('(prefers-reduced-motion: reduce)').matches,H=360;
const stars=Array.from({length:70},(_,i)=>[(i*.61803)%1,(i*.41421+.13)%1,.5+(i%5)*.28]);
let p,trail,state,said;
function reset(){const s=+$('v').value/100;p={x:0,y:-78,vx:s*1.9242,vy:0};trail=[];state='';$('vv').textContent=$('v').value+'%'}
function step(){if(state)return;for(let i=0;i<5;i++){const d=Math.hypot(p.x,p.y);
if(d<27){state='It hits the planet. Launch faster.';return}if(d>640){state='It got away. Launch slower to keep it.';return}
const a=-288.8/(d*d*d);p.vx+=p.x*a*.25;p.vy+=p.y*a*.25;p.x+=p.vx*.25;p.y+=p.vy*.25}
const last=trail[trail.length-1];if(!last||Math.hypot(last[0]-p.x,last[1]-p.y)>8)trail.push([p.x,p.y]);if(trail.length>130)trail.shift()}
function ringHalf(front){g.save();g.rotate(-.3);g.beginPath();g.ellipse(0,0,47,14,0,front?0:Math.PI,front?Math.PI:2*Math.PI);g.lineWidth=4.5;g.strokeStyle=ink;g.stroke();g.restore()}
let ink,paper,hot='#ffe666';
function draw(){const w=c.clientWidth,q=devicePixelRatio||1;if(c.width!==Math.round(w*q)){c.width=Math.round(w*q);c.height=H*q}
const css=getComputedStyle(document.documentElement);ink=css.getPropertyValue('--ink').trim();paper=css.getPropertyValue('--paper').trim();
g.setTransform(q,0,0,q,0,0);g.clearRect(0,0,w,H);g.fillStyle=ink;
for(const [x,y,r] of stars){g.globalAlpha=.28;g.beginPath();g.arc(x*w,y*H,r,0,7);g.fill()}
g.translate(w/2,H/2-20);g.scale(.95,.95);
trail.forEach(([x,y],i)=>{const k=i/trail.length;g.globalAlpha=.15+k*.85;g.beginPath();g.arc(x,y,.7+k*2.3,0,7);g.fill()});g.globalAlpha=1;
ringHalf(false);g.beginPath();g.arc(0,0,25,0,7);g.fillStyle=hot;g.fill();
g.save();g.clip();g.strokeStyle='#111110';g.lineWidth=1.5;for(let i=0;i<8;i++){g.beginPath();g.moveTo(-6+i*5,30);g.lineTo(16+i*5,-8);g.stroke()}g.restore();
g.beginPath();g.arc(0,0,25,0,7);g.strokeStyle=ink;g.lineWidth=3;g.stroke();ringHalf(true);
g.beginPath();g.arc(p.x,p.y,7,0,7);g.fillStyle=paper;g.fill();g.lineWidth=2.6;g.strokeStyle=ink;g.stroke();
const note=state||'At 100% the moon draws a circle. Slower drops it inward, faster swings it wide.';if(note!==said)$('note').textContent=said=note}
function settle(){for(let i=0;i<500;i++)step();draw()}
$('v').oninput=()=>{reset();if(still)settle()};reset();
if(still){settle();new MutationObserver(draw).observe(document.documentElement,{attributes:true})}else(function loop(){step();draw();requestAnimationFrame(loop)})();
</script>`;

const PHONE_HOME = `<style>
.top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px;margin-bottom:26px}
.try{display:grid;grid-template-columns:170px minmax(0,1fr) 74px;align-items:center;gap:18px;min-height:70px;border-top:1px solid var(--rule)}
.path{position:relative;height:34px;background:radial-gradient(circle,var(--ink) 1.1px,transparent 1.4px) 0 50%/9px 9px repeat-x;border-right:5px solid var(--ink)}
.path i{position:absolute;left:0;top:9px;width:16px;height:16px;border:2px solid var(--ink);border-radius:50%;background:var(--hot)}
.go .path i{animation:hit .9s cubic-bezier(.5,0,.6,1) both}.try b{font-weight:500;opacity:0;transition:opacity .2s .8s}.done b{opacity:1}
@keyframes hit{75%{left:calc(100% - 16px)}100%{left:calc(100% - 34px)}}
@media(max-width:520px){.try{grid-template-columns:minmax(0,1fr) 66px;gap:4px 14px;padding:14px 0}.try span{grid-column:1/-1}}
@media(prefers-reduced-motion:reduce){.go .path i{animation:none;left:calc(100% - 34px)}.try b{transition:none}}
</style>
<div class="top"><p class="ask">This page wants to send something out.</p><button id="go">Let it try</button></div>
<div id="log"><div class="try"><span>Fetch a web address</span><div class="path"><i></i></div><b></b></div>
<div class="try"><span>Load a remote image</span><div class="path"><i></i></div><b></b></div>
<div class="try"><span>Read the page around it</span><div class="path"><i></i></div><b></b></div></div>
<script>
const tests=[
async()=>{try{await fetch('https://suzent.com/',{mode:'no-cors'});return 'Sent'}catch{return 'Blocked'}},
()=>new Promise(done=>{const i=new Image();i.onload=()=>done('Loaded');i.onerror=()=>done('Blocked');i.src='https://suzent.com/img/logo.svg?'+Date.now()}),
async()=>{try{parent.document.title;return 'Read'}catch{return 'Blocked'}}];
$('go').onclick=()=>document.querySelectorAll('.try').forEach(async(row,i)=>{row.className='try';void row.offsetWidth;
row.querySelector('i').style.animationDelay=i*.15+'s';row.classList.add('go');row.querySelector('b').textContent=await tests[i]();row.classList.add('done')});
</script>`;

export const PAGES: readonly { name: string; html: string }[] = [
  { name: "Savings", html: SAVINGS },
  { name: "Orbits", html: ORBITS },
  { name: "Phone home", html: PHONE_HOME },
];

export function sealedDocument(html: string): string {
  return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}">${BASE}</head><body>${html}</body></html>`;
}
