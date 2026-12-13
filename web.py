"""Web dashboard and settings for Optiwave Tracker (stdlib only)."""
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

from database import connect, init_db  # noqa: E402
import push  # noqa: E402
from email_notifier import MAIL_FROM, SMTP_PASS, SMTP_USER, transport_name  # noqa: E402

HOST = os.getenv("WEB_HOST", "127.0.0.1")
PORT = int(os.getenv("WEB_PORT", "8502"))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
SECRET = (os.getenv("SECRET_KEY") or secrets.token_hex(32)).encode()
REPORT_SCHEDULE = os.getenv("REPORT_SCHEDULE_LABEL", "Every day at 08:00 (Algeria time)")
SESSION_DAYS = 14
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$")
e = html.escape

_login_fails = {}
_lock = threading.Lock()

ITEM_SQL = ("SELECT id, source_name, title, link, kind, published_at, timestamp AS detected_at "
            "FROM seen_items")


def fetch(sql, args=()):
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, args)]


def kind_of(item):
    if item.get("kind"):
        return item["kind"]
    src = (item.get("source_name") or "").lower()
    return "changelog" if "changelog" in src else "release" if "github" in src else "blog"


def link_of(item):
    if item.get("link"):
        return item["link"]
    return item["id"] if item["id"].startswith("http") else None


# slug, name, brand color, source-name prefixes, tagline
BRANDS = [
    ("wordpress", "WordPress", "#3858e9", ("WordPress Core",), "WordPress core releases and changelog"),
    ("wp-rocket", "WP Rocket", "#f56f46", ("WP Rocket",), "Blog posts and plugin changelog"),
    ("flyingpress", "FlyingPress", "#4d4dff", ("FlyingPress",), "Blog posts and plugin changelog"),
    ("litespeed", "LiteSpeed Cache", "#e8890c", ("LiteSpeed",), "Blog and WordPress.org releases"),
    ("nitropack", "NitroPack", "#5b2bd6", ("NitroPack",), "WordPress.org releases"),
    ("perfmatters", "Perfmatters", "#4a89dd", ("Perfmatters",), "Plugin changelog"),
    ("siteground", "SiteGround Optimizer", "#0d9488", ("SiteGround",), "WordPress.org releases"),
    ("w3-total-cache", "W3 Total Cache", "#16a34a", ("W3 Total Cache",), "GitHub releases"),
    ("wp-fastest-cache", "WP Fastest Cache", "#dc2626", ("WP Fastest Cache",), "WordPress.org releases"),
]
BRAND_BY_SLUG = {b[0]: b for b in BRANDS}


def brand_of(item):
    src = item.get("source_name") or ""
    for slug, _, _, prefixes, _ in BRANDS:
        if src.startswith(prefixes):
            return slug
    return "other"


def mix(hex_color, other, amount):
    a = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def accent_vars(color):
    return (f"--blue:{color};--blue-d:{mix(color, '#000000', .22)};--blue-l:{mix(color, '#ffffff', .9)};"
            f"--blue-m:{mix(color, '#ffffff', .65)}")


def accent_vars_dark(color):
    return (f"--blue:{mix(color, '#ffffff', .45)};--blue-d:{mix(color, '#000000', .22)};"
            f"--blue-l:{mix(color, '#161e2e', .78)};--blue-m:{mix(color, '#161e2e', .5)};--fill:{color}")


def all_items():
    items = fetch(ITEM_SQL + " ORDER BY timestamp DESC, COALESCE(published_at, '') DESC LIMIT 1000")
    for it in items:
        it["kind"] = kind_of(it)
        it["link"] = link_of(it)
        it["brand"] = brand_of(it)
    return items


# ---------- auth ----------

def make_session():
    exp = str(int(time.time()) + SESSION_DAYS * 86400)
    sig = hmac.new(SECRET, exp.encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def valid_session(token):
    try:
        exp, sig = token.split(".", 1)
        good = hmac.new(SECRET, exp.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and int(exp) > time.time()
    except (ValueError, AttributeError):
        return False


# ---------- page shell ----------

CSS = """
:root{--blue:#2457d6;--blue-d:#1a45b0;--blue-l:#e9f0fe;--ink:#0f1b33;--mut:#5b6780;--line:#e3e8f2;
--bg:#f3f6fb;--card:#fff;--green:#0f8a5f;--green-l:#e3f6ee;--amber:#a15c00;--amber-l:#fdf1dc;--red:#d93838;
--fill:var(--blue);--red-l:#fde8e8;--unread:#f7f9ff;--green-b:#bfe6d4;--tint:#fff}
.side a{--bctext:var(--bc)}
html[data-theme=dark]{--ink:#e6ebf5;--mut:#9aa7bf;--line:#2a3550;--bg:#0d1320;--card:#161e2e;--green:#4fd1a0;--green-l:#12352b;
--amber:#f0b45c;--amber-l:#3a2a10;--red:#ff8080;--red-l:#3d1c22;--unread:#1b2640;--green-b:#1f5a47;--tint:#161e2e;DARK_ACCENT}
html[data-theme=dark] .side a{--bctext:color-mix(in srgb,var(--bc) 50%,#fff)}
*{box-sizing:border-box}html{color-scheme:light}html[data-theme=dark]{color-scheme:dark}
#theme .sun,html[data-theme=dark] #theme .moon{display:none}html[data-theme=dark] #theme .sun{display:block}
body{margin:0;font:15px/1.5 "Inter",system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink)}
a{color:var(--blue)}
header{background:var(--card);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:20}
.bar{max-width:1400px;margin:0 auto;padding:0 20px;height:62px;display:flex;align-items:center;gap:28px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:17px;color:var(--ink);text-decoration:none}
.logo{width:30px;height:30px;border-radius:4px;background:var(--fill);display:grid;place-items:center;color:#fff}
nav{display:flex;gap:4px}nav a{padding:8px 12px;border-radius:4px;color:var(--mut);text-decoration:none;font-weight:500;font-size:14px}
nav a.on{color:var(--blue);background:var(--blue-l)}nav a:hover{color:var(--ink)}
.right{margin-left:auto;display:flex;align-items:center;gap:10px;position:relative}
.iconbtn{position:relative;width:40px;height:40px;border:1px solid var(--line);background:var(--card);border-radius:4px;
display:grid;place-items:center;cursor:pointer;color:var(--ink)}.iconbtn:hover{border-color:var(--blue);color:var(--blue)}
.badge{position:absolute;top:-6px;right:-6px;min-width:19px;height:19px;padding:0 5px;border-radius:10px;background:#d93838;
color:#fff;font-size:11px;font-weight:700;display:grid;place-items:center;border:2px solid var(--card)}
.panel{position:absolute;right:0;top:50px;width:380px;max-width:calc(100vw - 24px);background:var(--card);border:1px solid var(--line);
border-radius:4px;box-shadow:0 12px 32px rgba(15,27,51,.14);display:none}.panel.open{display:block}
.panel-h{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;border-bottom:1px solid var(--line);font-weight:600}
.panel-h button{border:0;background:none;color:var(--blue);font:inherit;font-size:13px;cursor:pointer}
.plist{max-height:420px;overflow:auto}.pitem{display:block;padding:11px 14px;border-bottom:1px solid var(--line);text-decoration:none;color:var(--ink)}
.pitem:hover{background:var(--bg)}.pitem .s{font-size:12px;color:var(--blue);font-weight:600}.pitem .t{font-size:14px;font-weight:500}
.pitem .d{font-size:12px;color:var(--mut)}.pitem.unread{background:var(--unread);box-shadow:inset 3px 0 0 var(--blue)}
.pempty{padding:28px 14px;text-align:center;color:var(--mut);font-size:14px}
.panel-f{padding:10px 14px;font-size:13px;display:flex;justify-content:space-between;align-items:center}
.panel-f button{border:1px solid var(--line);background:var(--card);border-radius:4px;padding:5px 10px;font:inherit;font-size:12px;cursor:pointer;color:var(--ink)}
.pushmsg{padding:0 14px 12px;font-size:12px;color:var(--mut)}
main{max-width:1180px;margin:0 auto;padding:28px 20px 60px}
main.wide{max-width:1400px}.layout{display:grid;grid-template-columns:250px minmax(0,1fr) 300px;gap:24px;align-items:start}
.side{position:sticky;top:86px;background:var(--card);border:1px solid var(--line);border-radius:4px;padding:10px}
.side h4{margin:8px 10px 8px;font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.08em}
.side a{display:flex;align-items:center;gap:10px;padding:9px 10px;border-radius:4px;text-decoration:none;color:var(--ink);
font-size:14px;font-weight:500;border-left:3px solid transparent}
.side a:hover{background:var(--bg)}.side a.on{background:color-mix(in srgb,var(--bc) 10%,var(--tint));border-left-color:var(--bc);color:var(--bctext);font-weight:600}
.side .mk{width:24px;height:24px;border-radius:4px;background:var(--bc);color:#fff;display:grid;place-items:center;font-size:12px;font-weight:700;flex:none}
.side .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.side .nw{font-size:10px;font-weight:700;background:var(--bc);color:#fff;border-radius:3px;padding:1px 5px}
.side hr{border:0;border-top:1px solid var(--line);margin:8px 4px}
.bdot{width:8px;height:8px;border-radius:2px;background:var(--bc);display:inline-block}
.recent{grid-column:3;grid-row:1}.content{min-width:0}
.phead h1{margin:0 0 14px;font-size:20px;letter-spacing:-.01em}
.recent{position:sticky;top:86px;background:var(--card);border:1px solid var(--line);border-radius:4px;max-height:calc(100vh - 106px);overflow:auto}
.recent h2{margin:0;padding:16px 18px;font-size:15px;border-bottom:1px solid var(--line)}
.recent ol{list-style:none;margin:0;padding:0 18px}.recent li{padding:14px 0}.recent li+li{border-top:1px solid var(--line)}
.recent .t{display:block;font-size:14px;font-weight:600;line-height:1.4;color:var(--ink);text-decoration:none;overflow-wrap:anywhere}
.recent a.t:hover{color:var(--blue);text-decoration:underline}
.recent .m{margin-top:5px;font-size:12px;line-height:1.5;color:var(--mut)}
.toolbar{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:10px 12px;margin-bottom:14px;display:grid;grid-template-columns:minmax(0,1fr);gap:10px}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.lbl{font-size:12px;color:var(--mut);font-weight:600;
text-transform:uppercase;letter-spacing:.06em;margin-right:6px;min-width:62px}
.chip{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:3px;padding:5px 10px;font:inherit;font-size:13px;
cursor:pointer;display:inline-flex;gap:6px;align-items:center}.chip:hover{border-color:var(--blue)}
.chip.on{background:var(--fill);border-color:var(--fill);color:#fff}
.search{flex:1;min-width:200px;border:1px solid var(--line);border-radius:4px;padding:8px 12px;font:inherit;font-size:14px;background:var(--card);color:var(--ink)}
.search:focus,.inp:focus{outline:2px solid var(--blue-l);border-color:var(--blue)}
select.sort{border:1px solid var(--line);border-radius:4px;padding:8px 10px;font:inherit;font-size:14px;background:var(--card)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:10px 12px;display:flex;flex-direction:column;gap:6px;
transition:border-color .15s,box-shadow .15s}.card:hover{border-color:#c4d3f3;box-shadow:0 4px 14px rgba(36,87,214,.08)}
.card.new{border-left:3px solid var(--blue)}
.ctop{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.tag{font-size:11px;font-weight:600;padding:3px 7px;border-radius:3px;text-transform:uppercase;letter-spacing:.04em}
.tag.blog{background:var(--blue-l);color:var(--blue)}.tag.changelog{background:var(--amber-l);color:var(--amber)}
.tag.release{background:var(--green-l);color:var(--green)}.tag.newtag{background:var(--fill);color:#fff}
.src{font-size:13px;color:var(--mut);font-weight:500}
.card h3{margin:0;font-size:14px;line-height:1.35;overflow-wrap:anywhere;font-weight:600}.card h3 a{color:var(--ink);text-decoration:none}
.card h3 a:hover{color:var(--blue)}
.card .src{font-size:12px}.card .tag{font-size:10px;padding:2px 5px}
.card .when{margin-top:auto;font-size:12px;color:var(--mut);font-variant-numeric:tabular-nums}
.empty{text-align:center;color:var(--mut);padding:50px;background:var(--card);border:1px dashed var(--line);border-radius:4px}
.box{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:20px 22px;margin-bottom:18px}
.box h2{margin:0 0 4px;font-size:17px}.box .sub{color:var(--mut);font-size:14px;margin:0 0 16px}
table.t{width:100%;border-collapse:collapse;font-size:14px}table.t th{text-align:left;font-size:12px;color:var(--mut);text-transform:uppercase;
letter-spacing:.05em;font-weight:600;padding:8px 10px;border-bottom:1px solid var(--line)}table.t td{padding:10px;border-bottom:1px solid var(--line)}
.inp{border:1px solid var(--line);border-radius:4px;padding:9px 12px;font:inherit;font-size:14px;min-width:260px;background:var(--card);color:var(--ink)}
.btn{background:var(--fill);color:#fff;border:0;border-radius:4px;padding:9px 16px;font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.btn:hover{background:var(--blue-d)}.btn.ghost{background:var(--card);color:var(--ink);border:1px solid var(--line)}
.btn.ghost:hover{border-color:var(--blue);color:var(--blue)}.btn.danger{background:none;color:var(--red);border:1px solid var(--line);padding:6px 10px;font-size:13px}
.tog{border:1px solid var(--line);background:var(--card);border-radius:3px;padding:4px 10px;font:inherit;font-size:12px;font-weight:600;cursor:pointer;color:var(--mut)}
.tog.on{background:var(--green-l);color:var(--green);border-color:var(--green-b)}
.flash{padding:11px 14px;border-radius:4px;margin-bottom:16px;font-size:14px;background:var(--green-l);color:var(--green)}
.flash.err{background:var(--red-l);color:var(--red)}
.kv{display:grid;grid-template-columns:180px 1fr;gap:8px 16px;font-size:14px}.kv div:nth-child(odd){color:var(--mut)}
.login{max-width:380px;margin:60px auto}.login .inp{width:100%;min-width:0;margin:6px 0 14px}
.cols{display:grid;grid-template-columns:1.4fr 1fr;gap:18px}.inline{display:inline}
.card,.card.new{border:1px solid var(--line);border-top:3px solid var(--bc,var(--blue))}
.card:hover{border-color:var(--bc,var(--blue))}
@media (max-width:1180px){.layout{grid-template-columns:250px minmax(0,1fr)}.side{grid-row:1/3}.recent{position:static;max-height:none;grid-column:2;grid-row:1}
.recent li:nth-child(n+4){display:none}}
@media (max-width:900px){.side,.recent{grid-column:1;grid-row:auto}.layout{gap:16px}.cols{grid-template-columns:1fr}.layout{grid-template-columns:minmax(0,1fr)}.side{position:static;display:flex;overflow-x:auto;gap:4px}.side h4,.side hr{display:none}.side a{flex:none;border-left:0;border-bottom:3px solid transparent}.side a.on{border-bottom-color:var(--bc)}}
@media (max-width:560px){#sources{flex-wrap:nowrap;overflow-x:auto;min-width:0;max-width:100%}#sources .chip{flex:none}nav a{padding:8px 6px;font-size:13px;white-space:nowrap}.bar{gap:8px;padding:0 12px}.right{gap:6px}.iconbtn{width:36px;height:36px}.brand .bt{display:none}.grid{grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}.kv{grid-template-columns:1fr}}
""".replace("DARK_ACCENT", accent_vars_dark("#2457d6"))

# Runs in <head> before the first paint so dark pages never flash white.
THEME_JS = r"""
(()=>{const K='opti.theme',mq=matchMedia('(prefers-color-scheme: dark)'),root=document.documentElement;
let saved=null;try{saved=localStorage.getItem(K)}catch(err){}
function apply(){
 const dark=saved?saved==='dark':mq.matches;root.dataset.theme=dark?'dark':'light';
 const b=document.getElementById('theme');if(b)b.title=b.ariaLabel=dark?'Switch to light mode':'Switch to dark mode'}
apply();
mq.addEventListener('change',apply);
addEventListener('storage',ev=>{if(ev.key===K){saved=ev.newValue;apply()}});
document.addEventListener('DOMContentLoaded',()=>{apply();
 document.getElementById('theme').addEventListener('click',()=>{
  saved=root.dataset.theme==='dark'?'light':'dark';try{localStorage.setItem(K,saved)}catch(err){}apply()})});
})();
"""

_ICON = ('<svg class="{}" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
         'stroke-linecap="round" stroke-linejoin="round">{}</svg>')
THEME_SVG = (_ICON.format("moon", '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>')
             + _ICON.format("sun", '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4'
                                   'M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'))

BELL_SVG = ('<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/>'
            '<path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>')
LOGO_SVG = ('<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
            'stroke-linecap="round"><path d="M2 12c2.5-5 5-5 7.5 0s5 5 7.5 0 3.5-3 5-2"/></svg>')

SHELL_JS = r"""
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const LS='opti.lastSeen';
function parseTs(ts){return ts?new Date(ts.replace(' ','T')+(ts.length>10?'Z':'T00:00:00')):null}
function fmtDate(ts){const d=parseTs(ts);return d?d.toLocaleDateString(undefined,{day:'2-digit',month:'short',year:'numeric'}):''}
function fmtDT(ts){const d=parseTs(ts);return d?d.toLocaleString(undefined,{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}):''}
function ago(ts){const s=(Date.now()-parseTs(ts))/1000;if(s<3600)return Math.max(1,Math.round(s/60))+' min ago';
 if(s<86400)return Math.round(s/3600)+' h ago';return Math.round(s/86400)+' d ago'}
function esc(s){return (s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
if(!localStorage.getItem(LS)){localStorage.setItem(LS,new Date(Date.now()-86400000).toISOString())}
let ITEMS=[];
function lastSeen(){return new Date(localStorage.getItem(LS))}
function isUnread(it){return parseTs(it.detected_at)>lastSeen()}
function renderBell(){
 const unread=ITEMS.filter(isUnread), b=$('#badge');
 b.textContent=unread.length>99?'99+':unread.length; b.style.display=unread.length?'grid':'none';
 const list=(unread.length?unread:ITEMS.slice(0,8)).slice(0,30);
 $('#plabel').textContent=unread.length?unread.length+' unread':'Latest updates';
 $('#plist').innerHTML=list.length?list.map(it=>`<a class="pitem ${isUnread(it)?'unread':''}" href="${esc(it.link||'#')}" target="_blank" rel="noopener">
  <div class="s">${esc(it.source_name)}</div><div class="t">${esc(it.title)}</div>
  <div class="d">${it.published_at?'Published '+fmtDate(it.published_at):'Found '+ago(it.detected_at)}</div></a>`).join('')
  :'<div class="pempty">No updates yet.</div>';
}
async function loadItems(){
 const r=await fetch('/api/items',{cache:'no-store'}); if(!r.ok) return;
 ITEMS=await r.json(); renderBell(); if(window.onItems) window.onItems(ITEMS);
}
const PUSH_OK='serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window;
function pushLabel(text,disabled){const b=$('#notifperm');b.textContent=text;b.disabled=!!disabled}
function pushMsg(text){const m=$('#pushmsg');m.textContent=text;m.style.display=text?'block':'none'}
async function post(url,data){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 if(!r.ok) throw new Error(await r.text());}
function keyBytes(k){const s=atob((k+'='.repeat((4-k.length%4)%4)).replace(/-/g,'+').replace(/_/g,'/'));return Uint8Array.from(s,c=>c.charCodeAt(0))}
async function initPush(){
 if(!PUSH_OK){
  pushLabel('Not available',true);
  pushMsg(/iPhone|iPad/.test(navigator.userAgent)?'On iPhone: tap Share, then Add to Home Screen, and open Optiwave from there.':'This browser does not support notifications.');
  return}
 const reg=await navigator.serviceWorker.register('/sw.js');
 const sub=await reg.pushManager.getSubscription();
 if(sub&&Notification.permission==='granted'){pushLabel('Turn off notifications');post('/api/push/subscribe',{subscription:sub}).catch(()=>{})}
 else pushLabel('Turn on notifications');
}
async function togglePush(){
 pushMsg('');
 // Ask before any other await: some browsers require the prompt to follow the click directly.
 const perm=await Notification.requestPermission();
 const reg=await navigator.serviceWorker.ready, old=await reg.pushManager.getSubscription();
 if(old&&perm==='granted'){
  await post('/api/push/unsubscribe',{endpoint:old.endpoint});await old.unsubscribe();pushLabel('Turn on notifications');return}
 if(perm!=='granted'){pushMsg('Notifications are blocked. Allow them for this site in your browser settings.');return}
 pushLabel('Turning on…',true);
 const key=await (await fetch('/api/push/key')).text();
 const sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:keyBytes(key)});
 try{await post('/api/push/subscribe',{subscription:sub,welcome:true})}catch(err){await sub.unsubscribe();throw err}
 pushLabel('Turn off notifications');pushMsg('This device will be alerted when something new is published.');
}
document.addEventListener('DOMContentLoaded',()=>{
 $('#bell').addEventListener('click',ev=>{ev.stopPropagation();$('#panel').classList.toggle('open')});
 $('#panel').addEventListener('click',ev=>ev.stopPropagation());
 document.addEventListener('click',()=>$('#panel').classList.remove('open'));
 $('#markread').addEventListener('click',()=>{localStorage.setItem(LS,new Date().toISOString());renderBell();if(window.onItems)window.onItems(ITEMS)});
 $('#notifperm').addEventListener('click',()=>togglePush().catch(err=>{pushLabel('Turn on notifications');pushMsg('Could not change notifications: '+err.message)}));
 initPush().catch(()=>pushLabel('Not available',true));
 loadItems(); setInterval(loadItems,5*60*1000);
});
"""


def page(title, active, body, extra_js="", accent=None, wide=False):
    def nav(href, label, key):
        return f'<a href="{href}" class="{"on" if active == key else ""}">{label}</a>'
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<link rel="manifest" href="/manifest.json"><link rel="icon" href="/icon.svg">'
        f'<title>{e(title)} · Optiwave Tracker</title><script>{THEME_JS}</script><style>{CSS}'
        f'{":root{" + accent_vars(accent) + "}html[data-theme=dark]{" + accent_vars_dark(accent) + "}" if accent else ""}</style></head><body>'
        '<header><div class="bar">'
        f'<a class="brand" href="/"><span class="logo">{LOGO_SVG}</span><span class="bt">Optiwave Tracker</span></a>'
        f'<nav>{nav("/", "Dashboard", "dash")}{nav("/settings", "Email &amp; settings", "settings")}</nav>'
        '<div class="right">'
        f'<button class="iconbtn" id="theme" aria-label="Switch to dark mode">{THEME_SVG}</button>'
        f'<button class="iconbtn" id="bell" aria-label="Notifications" title="Notifications">{BELL_SVG}'
        '<span class="badge" id="badge" style="display:none">0</span></button>'
        '<div class="panel" id="panel"><div class="panel-h"><span id="plabel">Notifications</span>'
        '<button id="markread">Mark all as read</button></div><div class="plist" id="plist"></div>'
        '<div class="panel-f"><a href="/">View all</a><button id="notifperm">Turn on notifications</button></div>'
        '<div class="pushmsg" id="pushmsg" role="status" style="display:none"></div></div>'
        '</div></div></header>'
        f'<main class="{"wide" if wide else ""}">{body}</main><script>{SHELL_JS}{extra_js}</script></body></html>')


# ---------- dashboard ----------

DASH_JS = r"""
const state={source:'all',q:'',sort:'published'};
const BMAP=Object.fromEntries(BRANDS.map(b=>[b.slug,b]));
const colorOf=it=>(BMAP[it.brand]||{color:'#5b6780'}).color;
function card(it){
 const pub=fmtDate(it.published_at);
 const unread=isUnread(it);
 return `<article class="card ${unread?'new':''}" style="--bc:${colorOf(it)}">
  <div class="ctop"><span class="tag ${it.kind}">${it.kind}</span>${unread?'<span class="tag newtag" style="background:'+colorOf(it)+'">New</span>':''}
  <span class="src"><span class="bdot"></span> ${esc(it.source_name)}</span></div>
  <h3>${it.link?`<a href="${esc(it.link)}" target="_blank" rel="noopener">${esc(it.title)}</a>`:esc(it.title)}</h3>
  <div class="when">${pub?'Published '+pub:'Found '+fmtDate(it.detected_at)}</div>
 </article>`}
function chips(el,values,key){
 el.innerHTML=values.map(([v,label])=>`<button class="chip ${state[key]===v?'on':''}" data-v="${esc(v)}">${esc(label)}</button>`).join('');
 el.querySelectorAll('.chip').forEach(c=>c.onclick=()=>{state[key]=c.dataset.v;render()});
}
function sidebar(){
 const nw={};ITEMS.forEach(i=>{if(isUnread(i))nw[i.brand]=(nw[i.brand]||0)+1});
 const totalNew=ITEMS.filter(isUnread).length;
 const link=(href,on,color,mark,name,newN)=>`<a href="${href}" class="${on?'on':''}" style="--bc:${color}">
  <span class="mk">${mark}</span><span class="nm">${esc(name)}</span>${newN?`<span class="nw">${newN}</span>`:''}</a>`;
 $('#side').innerHTML='<h4>Overview</h4>'+link('/',!BRAND,'#2457d6','★','All updates',totalNew)+'<hr><h4>Brands</h4>'+
  BRANDS.map(b=>link('/brand/'+b.slug,BRAND===b.slug,b.color,esc(b.name[0]),b.name,nw[b.slug]||0)).join('');
 if(!window._sideScrolled&&innerWidth<=900){const on=$('#side a.on');if(on)$('#side').scrollLeft=on.offsetLeft-12;window._sideScrolled=true}
}
function render(){
 sidebar();
 const items=BRAND?ITEMS.filter(i=>i.brand===BRAND):ITEMS;
 const srcs=[...new Set(items.map(i=>i.source_name))].sort();
 if(!srcs.includes(state.source)) state.source='all';
 chips($('#sources'),[['all','All sources'],...srcs.map(s=>[s,s])],'source');
 const q=state.q.toLowerCase();
 const list=items.filter(i=>(state.source==='all'||i.source_name===state.source)&&(!q||(i.title+' '+i.source_name).toLowerCase().includes(q)));
 const P=i=>i.published_at||'', D=i=>i.detected_at||'';
 list.sort((a,b)=>P(b).localeCompare(P(a))||D(b).localeCompare(D(a)));
 $('#grid').innerHTML=list.map(card).join('');
 $('#empty').style.display=list.length?'none':'block';
 const recent=items.filter(i=>i.published_at).sort((a,b)=>P(b).localeCompare(P(a))).slice(0,8);
 $('#recent').innerHTML=recent.map(i=>`<li>${i.link?`<a class="t" href="${esc(i.link)}" target="_blank" rel="noopener">${esc(i.title)}</a>`:`<span class="t">${esc(i.title)}</span>`}
  <div class="m"><span class="bdot" style="--bc:${colorOf(i)}"></span> ${esc(i.source_name)}<br>${fmtDate(i.published_at)}</div></li>`).join('');
}
window.onItems=render;
document.addEventListener('DOMContentLoaded',()=>{
 $('#q').addEventListener('input',ev=>{state.q=ev.target.value;render()});
});
"""


def dashboard(brand=None):
    b = BRAND_BY_SLUG.get(brand)
    brands_json = json.dumps([{"slug": s, "name": n, "color": c} for s, n, c, _, _ in BRANDS])
    title, color = (b[1], b[2]) if b else ("Updates", None)
    body = f"""<div class="layout"><aside class="side" id="side"></aside>
<aside class="recent" aria-labelledby="recent-h"><h2 id="recent-h">Last published</h2><ol id="recent"></ol></aside>
<div class="content"><div class="phead"><h1>{e(title)}</h1></div>
<section class="toolbar">
<div class="row"><span class="lbl">Sources</span><span class="row" id="sources"></span></div>
<input class="search" id="q" placeholder="Search titles…" aria-label="Search titles" autocomplete="off">
</section>
<section class="grid" id="grid"></section>
<div class="empty" id="empty" style="display:none">No items match these filters.</div></div></div>"""
    js = f"const BRAND={json.dumps(b[0] if b else None)};const BRANDS={brands_json};" + DASH_JS
    return page(title, "dash", body, js, accent=color, wide=True)



# ---------- push notifications ----------

SW_JS = r"""
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',ev=>ev.waitUntil(clients.claim()));
self.addEventListener('push',ev=>{
 let d={};try{d=ev.data.json()}catch(err){}
 ev.waitUntil(self.registration.showNotification(d.title||'Optiwave Tracker',{body:d.body||'',icon:'/icon.svg',data:{url:d.url||'/'}}));
});
self.addEventListener('notificationclick',ev=>{ev.notification.close();ev.waitUntil(clients.openWindow(ev.notification.data.url))});
"""

ICON_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="8" fill="#2457d6"/>'
            '<path transform="translate(9 12)" d="M2 12c3.8-8 7.5-8 11.3 0s7.5 8 11.3 0 4-4 5.4-3" fill="none" stroke="#fff" '
            'stroke-width="3.4" stroke-linecap="round"/></svg>')
MANIFEST = json.dumps({
    "name": "Optiwave Tracker", "short_name": "Optiwave", "start_url": "/", "display": "standalone",
    "background_color": "#f3f6fb", "theme_color": "#2457d6",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]})


# ---------- settings ----------

def timer_info():
    try:
        out = subprocess.run(["systemctl", "show", "opti-report.timer", "-p", "NextElapseUSecRealtime",
                              "-p", "LastTriggerUSec", "-p", "ActiveState"],
                             capture_output=True, text=True, timeout=5).stdout
        info = dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)
        return info
    except Exception:
        return {}


def settings_page(flash=None, error=False):
    recips = fetch("SELECT * FROM recipients ORDER BY added_at, email")
    logs = fetch("SELECT * FROM email_log ORDER BY id DESC LIMIT 15")
    t = timer_info()

    def tog(email, field, val, label):
        return (f'<form method="post" action="/settings/recipient" class="inline">'
                f'<input type="hidden" name="email" value="{e(email, True)}">'
                f'<input type="hidden" name="action" value="toggle_{field}">'
                f'<button class="tog {"on" if val else ""}" title="{label}">{"On" if val else "Off"}</button></form>')

    rows = "".join(
        f'<tr><td><b>{e(r["email"])}</b></td><td>{tog(r["email"], "daily", r["daily"], "Daily")}</td>'
        f'<td>{tog(r["email"], "instant", r["instant"], "Instant")}</td>'
        f'<td>{tog(r["email"], "enabled", r["enabled"], "Active")}</td>'
        f'<td style="text-align:right"><form method="post" action="/settings/recipient" class="inline" '
        f'onsubmit="return confirm(\'Remove {e(r["email"], True)}?\')">'
        f'<input type="hidden" name="email" value="{e(r["email"], True)}"><input type="hidden" name="action" value="remove">'
        f'<button class="btn danger">Remove</button></form></td></tr>' for r in recips) or \
        '<tr><td colspan="5" style="color:var(--mut)">No recipients yet — add one below.</td></tr>'

    log_rows = "".join(
        f'<tr><td class="ts" data-ts="{e(l["sent_at"])}">{e(l["sent_at"])}</td><td>{e(l["kind"])}</td>'
        f'<td>{e(l["recipients"])}</td><td>{l["items"]}</td>'
        f'<td style="color:{"var(--red)" if l["status"].startswith("failed") else "var(--green)"}">{e(l["status"])}</td></tr>'
        for l in logs) or '<tr><td colspan="5" style="color:var(--mut)">No emails sent yet.</td></tr>'

    flash_html = f'<div class="flash {"err" if error else ""}">{e(flash)}</div>' if flash else ""
    smtp_warn = "" if (SMTP_USER and SMTP_PASS) else (
        '<div class="flash err">Gmail App Password not set: emails are sent from this server directly and may land '
        'in spam. Add SMTP_USER and SMTP_PASS to the server <code>.env</code> for reliable delivery.</div>')
    body = f"""
{flash_html}{smtp_warn}
<div class="cols"><div>
<section class="box"><h2>Email recipients</h2>
<p class="sub">Choose who receives the <b>daily full report</b> and the <b>instant alerts</b> sent when the scraper finds something new.</p>
<table class="t"><tr><th>Email</th><th>Daily report</th><th>Instant alerts</th><th>Status</th><th></th></tr>{rows}</table>
<form method="post" action="/settings/recipient" class="row" style="margin-top:16px">
<input type="hidden" name="action" value="add"><input class="inp" type="email" name="email" placeholder="name@example.com" required>
<button class="btn">Add recipient</button></form></section>
<section class="box"><h2>Recent emails</h2><p class="sub">Last 15 sends.</p>
<table class="t"><tr><th>Sent</th><th>Type</th><th>To</th><th>New items</th><th>Status</th></tr>{log_rows}</table></section>
</div><div>
<section class="box"><h2>Daily report</h2><p class="sub">A full summary: everything new in the last 24 hours plus the last item published by each source, with links to read them.</p>
<div class="kv"><div>Schedule</div><div>{e(REPORT_SCHEDULE)}</div>
<div>Timer</div><div>{e(t.get("ActiveState", "unknown"))}</div>
<div>Next run</div><div>{e(t.get("NextElapseUSecRealtime") or "—")}</div>
<div>Last run</div><div>{e(t.get("LastTriggerUSec") or "never")}</div>
<div>Sent with</div><div>{e(transport_name())}</div><div>From</div><div>{e(MAIL_FROM)}</div></div>
<form method="post" action="/settings/send" style="margin-top:18px">
<input type="hidden" name="what" value="report"><button class="btn">Send report now to all daily recipients</button></form>
<form method="post" action="/settings/send" class="row" style="margin-top:12px">
<input type="hidden" name="what" value="test"><input class="inp" type="email" name="email" placeholder="Send a test to…" required style="min-width:0;flex:1">
<button class="btn ghost">Send test</button></form></section>
<section class="box"><h2>Session</h2><form method="post" action="/logout"><button class="btn ghost">Log out</button></form></section>
</div></div>"""
    js = "document.querySelectorAll('.ts').forEach(td=>td.textContent=fmtDT(td.dataset.ts));"
    return page("Settings", "settings", body, js)


def login_page(error=None):
    msg = f'<div class="flash err">{e(error)}</div>' if error else ""
    if not ADMIN_PASSWORD:
        msg = '<div class="flash err">ADMIN_PASSWORD is not set on the server.</div>'
    body = f"""<div class="login box"><h2>Settings login</h2>
<p class="sub">Managing email recipients requires the admin password.</p>{msg}
<form method="post" action="/login"><label>Password<input class="inp" type="password" name="password" autofocus required></label>
<button class="btn" style="width:100%">Log in</button></form></div>"""
    return page("Login", "settings", body)


# ---------- HTTP ----------

class Handler(BaseHTTPRequestHandler):
    server_version = "Optiwave"

    def client_ip(self):
        return (self.headers.get("X-Real-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                or self.client_address[0])

    def authed(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "opti_session" and valid_session(v):
                return True
        return False

    def same_origin(self):
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        host = self.headers.get("Host", "")
        return bool(origin) and urlparse(origin).netloc == host

    def form(self):
        n = min(int(self.headers.get("Content-Length") or 0), 10000)
        data = parse_qs(self.rfile.read(n).decode("utf-8", "replace"))
        return {k: v[0].strip() for k, v in data.items()}

    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path == "/":
                self._send(200, "text/html; charset=utf-8", dashboard())
            elif u.path.startswith("/brand/") and u.path[7:].strip("/") in BRAND_BY_SLUG:
                self._send(200, "text/html; charset=utf-8", dashboard(u.path[7:].strip("/")))
            elif u.path == "/api/items":
                self._send(200, "application/json", json.dumps(all_items()))
            elif u.path == "/settings":
                q = parse_qs(u.query)
                if not self.authed():
                    self._send(200, "text/html; charset=utf-8", login_page())
                else:
                    self._send(200, "text/html; charset=utf-8",
                               settings_page(q.get("msg", [None])[0], "err" in q))
            elif u.path == "/sw.js":
                self._send(200, "text/javascript; charset=utf-8", SW_JS)
            elif u.path == "/manifest.json":
                self._send(200, "application/manifest+json", MANIFEST)
            elif u.path == "/icon.svg":
                self._send(200, "image/svg+xml", ICON_SVG)
            elif u.path == "/api/push/key":
                self._send(200, "text/plain", push.public_key())
            elif u.path == "/healthz":
                self._send(200, "text/plain", "ok")
            else:
                self._send(404, "text/plain", "Not found")
        except Exception as ex:
            print(f"GET {u.path} failed: {ex!r}", flush=True)
            self._send(500, "text/plain", "Internal error")

    def do_POST(self):
        u = urlparse(self.path)
        try:
            if not self.same_origin():
                return self._send(403, "text/plain", "Bad origin")
            if u.path.startswith("/api/push/"):
                return self.push_action(u.path)
            f = self.form()
            if u.path == "/login":
                return self.login(f)
            if u.path == "/logout":
                return self._redirect("/settings", "opti_session=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict")
            if not self.authed():
                return self._redirect("/settings")
            if u.path == "/settings/recipient":
                return self._redirect(self.recipient_action(f))
            if u.path == "/settings/send":
                return self._redirect(self.send_action(f))
            self._send(404, "text/plain", "Not found")
        except Exception as ex:
            print(f"POST {u.path} failed: {ex!r}", flush=True)
            self._send(500, "text/plain", "Internal error")

    def push_action(self, path):
        n = min(int(self.headers.get("Content-Length") or 0), 10000)
        try:
            data = json.loads(self.rfile.read(n))
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return self._send(400, "text/plain", "Invalid request")
        if path == "/api/push/subscribe":
            error = push.subscribe(data.get("subscription"))
            if error:
                return self._send(400, "text/plain", error)
            if data.get("welcome"):
                push.send_welcome(data["subscription"]["endpoint"])
            return self._send(200, "text/plain", "ok")
        if path == "/api/push/unsubscribe":
            push.unsubscribe(str(data.get("endpoint") or ""))
            return self._send(200, "text/plain", "ok")
        self._send(404, "text/plain", "Not found")

    def login(self, f):
        ip = self.client_ip()
        with _lock:
            fails = [t for t in _login_fails.get(ip, []) if t > time.time() - 900]
            _login_fails[ip] = fails
        if len(fails) >= 8:
            return self._send(429, "text/html; charset=utf-8", login_page("Too many attempts. Try again in 15 minutes."))
        if ADMIN_PASSWORD and hmac.compare_digest(f.get("password", "").encode(), ADMIN_PASSWORD.encode()):
            cookie = f"opti_session={make_session()}; Max-Age={SESSION_DAYS * 86400}; Path=/; HttpOnly; Secure; SameSite=Strict"
            return self._redirect("/settings", cookie)
        with _lock:
            _login_fails.setdefault(ip, []).append(time.time())
        self._send(401, "text/html; charset=utf-8", login_page("Wrong password."))

    def recipient_action(self, f):
        email, action = f.get("email", "").lower(), f.get("action")
        from urllib.parse import quote
        if action == "add":
            if not EMAIL_RE.match(email):
                return "/settings?err=1&msg=" + quote("That doesn't look like a valid email address.")
            with connect() as conn:
                conn.execute("INSERT OR IGNORE INTO recipients (email) VALUES (?)", (email,))
            return "/settings?msg=" + quote(f"Added {email}.")
        with connect() as conn:
            if action == "remove":
                conn.execute("DELETE FROM recipients WHERE email = ?", (email,))
                return "/settings?msg=" + quote(f"Removed {email}.")
            field = {"toggle_daily": "daily", "toggle_instant": "instant", "toggle_enabled": "enabled"}.get(action)
            if field:
                conn.execute(f"UPDATE recipients SET {field} = 1 - {field} WHERE email = ?", (email,))
        return "/settings"

    def send_action(self, f):
        from urllib.parse import quote
        from report import send_report
        if f.get("what") == "test":
            email = f.get("email", "").lower()
            if not EMAIL_RE.match(email):
                return "/settings?err=1&msg=" + quote("Enter a valid email for the test.")
            ok, status = send_report([email], kind="test")
            target = email
        else:
            ok, status = send_report(None, kind="manual")
            target = "all daily recipients"
        msg = f"Report sent to {target} ({status})." if ok else f"Sending failed: {status}"
        return ("/settings?msg=" if ok else "/settings?err=1&msg=") + quote(msg)

    def _redirect(self, location, cookie=None):
        self.send_response(303)
        self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, code, ctype, text):
        data = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    init_db()
    print(f"Dashboard on http://{HOST}:{PORT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
