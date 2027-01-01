"""Local simulation API. No client-controlled dates or scheduler HTTP endpoint."""
import csv
import json
from reconcile import analyze
import logging
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from engine import Engine

HOME = r'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Money desk · Local simulation</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6f5ef;color:#193b35;font:16px/1.5 system-ui,sans-serif}main{max-width:1130px;margin:auto;padding:30px 4%}header,form,nav,.line{display:flex;align-items:center;gap:9px;flex-wrap:wrap}header,.line{justify-content:space-between}header{padding-bottom:18px;border-bottom:1px solid #dcded4}strong{font-size:22px}strong:before{content:"◈";color:#b17c1b;margin-right:9px}h1{font:normal clamp(36px,5vw,56px) Georgia;margin:25px 0 5px;letter-spacing:-1.5px}p{margin:0 0 20px;color:#506960}article,aside{background:white;border:1px solid #dedfd7;border-radius:20px;padding:20px;min-width:0}section{display:grid;grid-template-columns:1.35fr 1fr;gap:18px}button,input{border-radius:10px;border:1px solid #ccd6cd;padding:10px 13px;font:inherit;color:inherit;min-width:0}button{cursor:pointer;background:white;font-size:14px;font-weight:600}button:hover{background:#f8eed4}button.primary,[aria-pressed=true]{background:#153f37;color:white;border-color:#153f37}button:disabled{opacity:.6}#chat{height:320px;overflow:auto;padding:10px 0}#chat div{border-radius:15px 15px 15px 3px;background:#eff3ef;margin:10px 0;max-width:92%;width:fit-content;padding:12px 16px;overflow-wrap:anywhere;white-space:pre-wrap}#chat .me{background:#153f37;color:white;margin-left:auto;border-radius:15px 15px 3px}#msg{flex:1}#quick{margin:12px 0}#quick button{font-weight:500;padding:6px 10px}#user{width:115px}#actions{margin-bottom:10px}#actions button:first-child{background:#f1c66a}#records{max-height:450px;overflow:auto}#records>div{border-top:1px solid #e6ebe4;padding:15px 0;margin-top:12px;overflow-wrap:anywhere}small{display:block;color:#506960;margin:6px 0}pre{font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere}summary{cursor:pointer}#status{color:#994915}@media(max-width:800px){section{grid-template-columns:1fr}main{padding:16px}#chat{height:245px}article,aside{padding:14px}}
#review{margin-top:18px}textarea{display:block;width:100%;border:1px solid #ccd6cd;border-radius:12px;padding:14px;box-sizing:border-box;background:#fafbf9;white-space:pre;overflow:auto;margin:14px 0;color:#193b35}#report>div{padding:12px 0;border-top:1px solid #ddd}#report{margin-top:16px;overflow-wrap:anywhere}#voice{background:#fff4d6}#voice.live{background:#f8dbd4}#tabs{gap:5px}#tabs button{padding:7px 9px}#file{max-width:100%}#report pre{margin:6px 0}#review h2{margin:0 0 6px}
</style>
<main>
<header><strong>Money desk</strong><form id="switcher"><label for="user">Demo user</label><input id="user" value="demo" required pattern="[A-Za-z0-9_\-]{1,64}" maxlength="64"><button>Switch</button></form></header>
<h1>Gold &amp; expenses</h1><p>Local simulation · No real money moves. Review each order before confirming.</p>
<section>
<article><b id="name">Chat</b><div id="chat" aria-live="polite"></div>
<nav id="actions"></nav><nav id="quick"></nav>
<nav><button id="voice" type="button">🎙 Speak</button><small id="voiceStatus" role="status">English (India) · Review the transcript before sending.</small></nav>
<small>Speech may be processed by your browser’s voice provider. Use demo data.</small>
<form id="compose"><input id="msg" maxlength="1000" autocomplete="off" placeholder="Try “spent 250 on food”" aria-label="Message" required><button class="primary">Send</button></form></article>
<aside><nav id="tabs"></nav><small id="status" role="status"></small><div id="records"></div></aside>
</section>
<article id="review"><h2>Reconcile payments</h2>
<p>Check a complete transaction log for duplicate events, double charges and missing confirmations. This read-only check covers every user in the file.</p>
<nav><button id="sample">Load example</button><input id="file" aria-label="Choose a CSV or JSON log" type="file" accept=".csv,.json"></nav>
<textarea id="log" rows="7" spellcheck="false" aria-label="Transaction log" placeholder="Paste CSV or a JSON array here"></textarea>
<nav><button class="primary" id="run">Check log</button><button id="download" disabled>Save report</button><button id="clear">Clear</button></nav>
<small>UTF-8 CSV or JSON · 1 MiB maximum · Row numbers start at 1 after the header.</small>
<div id="report" aria-live="polite"></div></article></main>
<script>
const el=id=>document.getElementById(id)
let user='demo',view='ledger',busy=false,version=0
function add(parent,tag,text,cls=''){
 const n=document.createElement(tag); n.textContent=text;n.className=cls;parent.append(n);return n
}
function button(parent,title,fn){
 const b=add(parent,'button',title);b.type='button';b.onclick=fn;return b
}
function say(text,cls){
 const chat=el('chat');add(chat,'div',text,cls);chat.scrollTop=chat.scrollHeight
}
function welcome(){
 el('name').textContent='Chat · '+user
 el('actions').replaceChildren();el('chat').replaceChildren()
 say('How can I help? Ask for a gold quote, set up a SIP or track spending. Try “I spent 250 on lunch” and then “show expenses today”.')
 refresh()
}
async function refresh(){
 const ticket=++version, box=el('records')
 for(const b of el('tabs').children)b.setAttribute('aria-pressed',b.dataset.view===view)
 try{
  const res=await fetch('/'+view,{headers:{'X-User':user}})
  const rows=await res.json()
  if(ticket!==version)return
  if(!res.ok)throw Error(rows.error)
  el('status').textContent='';box.replaceChildren()
  if(!rows.length)add(box,'div',({expenses:'No expenses yet. Record your first expense in chat.',ledger:'Confirmed purchases will appear here.',plans:'No SIPs yet. Try a daily, weekly or monthly plan.',trace:'Send a message to start the audit trail.'})[view])
  for(const r of rows.reverse()){
   const item=add(box,'div','')
   if(view==='ledger'){
    add(item,'b','₹'+r.inr+' · '+r.grams+' g')
    add(item,'small','#'+r.id+' · '+r.booked+' · '+(r.plan?'SIP #'+r.plan:'One-time')+' · ₹'+r.rate_inr+'/g')
   }else if(view==='expenses'){
    add(item,'b','₹'+r.inr+' · '+r.category)
    add(item,'small','Expense #'+r.id+' · '+r.booked)
   }else if(view==='plans'){
    add(item,'b','SIP #'+r.id+' · ₹'+r.inr+' '+r.frequency)
    add(item,'small',r.state+(r.state==='active'?' · Next due '+r.due:''))
    if(r.state!=='cancelled'){
     const nav=add(item,'nav','')
     for(const op of [r.state==='active'?'Pause':'Resume','Cancel'])button(nav,op,()=>send(op+' SIP '+r.id))
    }
   }else{
    const d=add(item,'details','')
    add(d,'summary','#'+r.seq+' · '+r.day+' · '+(r.replay?'replay':r.output.intent))
    add(d,'pre',JSON.stringify(r,null,2))
   }
  }
 }catch(e){if(ticket===version)el('status').textContent='Cannot load records. Check the server and refresh.'}
}
function tab(key){view=key;el('records').replaceChildren();refresh()}
async function send(message,key=crypto.randomUUID()){
 if(busy||!message.trim())return
 busy=true;el('compose').querySelector('button').disabled=true
 const actions=el('actions');actions.replaceChildren();say(message,'me')
 try{
  const res=await fetch('/chat',{method:'POST',headers:{'Content-Type':'application/json','X-User':user,'Idempotency-Key':key},body:JSON.stringify({message})})
  const data=await res.json()
  say((data.specialist?data.specialist.toUpperCase()+'\n':'')+(data.reply||data.error)+(data.order?'\n₹'+data.inr+' · '+data.grams+' g':''))
  if(data.confirm){
   button(actions,'Confirm',()=>send(data.confirm))
   button(actions,'Discard',()=>send('discard'))
  }
  if(res.status===503)button(actions,'Retry',()=>send(message,key))
  if(data.specialist==='expenses')tab('expenses')
  else if(['created','updated','plans'].includes(data.intent)||data.items)tab(data.intent==='ledger'?'ledger':'plans')
  else if(['receipt','ledger'].includes(data.intent))tab('ledger')
  else refresh()
 }catch(e){say('Connection interrupted. Retry with the same request ID.');button(actions,'Retry',()=>send(message,key))}
 finally{busy=false;el('compose').querySelector('button').disabled=false}
}
for(const [key,label] of Object.entries({ledger:'Ledger',plans:'SIPs',expenses:'Expenses',trace:'Audit log'}))button(el('tabs'),label,()=>tab(key)).dataset.view=key
button(el('tabs'),'Refresh',refresh)
for(const [label,msg] of [['Spent ₹250','Spent 250 on food'],['My expenses','Show expenses this month'],['Quote ₹500','How much gold can I buy for 500 rupees?'],['Buy ₹333.33','Buy gold worth 333.33 rupees'],['Monthly SIP','Start a SIP of Rs 500 in gold every month from the 31st']])button(el('quick'),label,()=>send(msg))
el('compose').onsubmit=e=>{e.preventDefault();if(!busy){send(el('msg').value);el('msg').value=''}}
el('switcher').onsubmit=e=>{e.preventDefault();if(!busy){stopVoice();resetLog();el('log').value='';el('file').value='';user=el('user').value;el('records').replaceChildren();el('msg').value='';welcome()}}
welcome()
setInterval(()=>{if(view!=='trace'&&!busy&&!document.hidden)refresh()},10000)

const Speech=window.SpeechRecognition||window.webkitSpeechRecognition
let mic=null
function stopVoice(){
 const old=mic
 mic=null
 if(old)old.abort()
 el('voice').textContent='🎙 Speak'
 el('voice').className=''
 el('voiceStatus').textContent='English (India) · Review the transcript before sending.'
}
if(!Speech){
 el('voice').disabled=true
 el('voiceStatus').textContent='Speech unavailable. Try Chrome on localhost or use keyboard dictation.'
}
el('voice').onclick=()=>{
 if(mic){stopVoice();return}
 if(busy||!Speech)return
 const r=new Speech()
 mic=r
 r.lang='en-IN';r.interimResults=false;r.continuous=false
 el('voiceStatus').textContent='Listening…'
 el('voice').textContent='Stop';el('voice').className='live'
 r.onresult=e=>{
  if(mic!==r)return
  const text=e.results[0][0].transcript.trim()
  stopVoice()
  el('msg').value=text
  el('msg').focus()
  el('voiceStatus').textContent='Check the amount and press Send.'
 }
 r.onerror=e=>{
  if(mic!==r)return
  stopVoice()
  el('voiceStatus').textContent='Voice unavailable ('+e.error+'). Check microphone permissions and connectivity.'
 }
 r.onend=()=>{if(mic===r)stopVoice()}
 try{r.start()}catch(e){stopVoice();el('voiceStatus').textContent='Could not start the microphone.'}
}
const sample="event_id,user,order_id,charge_id,type,inr\ne1,demo,A,c1,charge,500.00\ne1,demo,A,c1,charge,500.00\ne2,demo,A,c1,confirm,500.00\ne3,demo,B,c2,charge,333.33\ne4,demo,B,c3,charge,333.33\ne5,demo,B,c2,confirm,333.33\ne6,demo,B,c3,confirm,333.33\ne7,demo,C,c4,charge,120.50\n"
let report=null, runId=0
function resetLog(){
 runId++
 el('report').replaceChildren()
 el('download').disabled=true
 report=null
}
el('sample').onclick=()=>{resetLog();el('log').value=sample;el('file').value=''}
el('clear').onclick=()=>{resetLog();el('log').value='';el('file').value=''}
el('log').oninput=resetLog
el('file').onchange=async()=>{
 resetLog()
 const id=runId,file=el('file').files[0]
 el('log').value=''
 if(!file)return
 if(file.size>1048576){el('report').textContent='Maximum file size is 1 MiB.';return}
 try{const text=await file.text();if(id===runId)el('log').value=text}
 catch(e){if(id===runId)el('report').textContent='Cannot read file.'}
}
el('run').onclick=async()=>{
 resetLog()
 const box=el('report'),id=runId
 try{
  const res=await fetch('/reconcile',{method:'POST',headers:{'X-User':user,'Content-Type':'text/plain'},body:el('log').value})
  const data=await res.json()
  if(id!==runId)return
  if(!res.ok)throw Error(data.error)
  report=data
  el('download').disabled=false
  add(box,'b',data.rows+' rows · '+data.unique_charges+' distinct charges · '+data.anomalies.length+' findings')
  for(const issue of data.anomalies){
   const {kind,rows,...info}=issue
   const card=add(box,'div','')
   add(card,'b',kind.replaceAll('_',' ').toUpperCase()+' · Rows '+rows.join(', '))
   add(card,'pre',JSON.stringify(info,null,2))
  }
 }catch(e){if(id===runId)box.textContent=e.message}
}
el('download').onclick=()=>{
 if(!report)return
 const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}))
 const link=document.createElement('a');link.href=url;link.download='reconciliation.json';link.click()
 setTimeout(()=>URL.revokeObjectURL(url),2000)
}
</script></html>
'''.encode('utf-8')

IST = timezone(timedelta(hours=5, minutes=30))


def clock():
    if os.getenv("DEMO_CLOCK"):
        return date.fromisoformat(Path(os.environ["DEMO_CLOCK"]).read_text().strip())
    return datetime.now(IST).date()


def source():
    if os.getenv("PRICE_FILE"):
        return Path(os.environ["PRICE_FILE"]).read_text()
    return "8000.00"


def worker(app, stop):
    while not stop.is_set():
        try:
            app.tick()
        except Exception:
            logging.exception("Sweep rolled back. Retrying next sweep.")
        stop.wait(0.25 if os.getenv("DEMO_CLOCK") else 10)


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, data):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        try:
            self.dispatch()
        except (ValueError, UnicodeError, RecursionError):
            self.send_json(400, {"error": "Invalid request or date."})
        except (OSError, sqlite3.Error):
            logging.exception("Storage unavailable")
            self.send_json(503, {"error": "Retry with the same key."})

    do_POST = do_GET

    def dispatch(self):
        path = urlsplit(self.path).path
        app = self.server.app
        if self.command == "GET" and path == "/health":
            return self.send_json(200, dict(day=str(app.clock()), mode="simulation"))
        if self.command == "GET" and path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(HOME)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(HOME)
            return
        user = self.headers.get("X-User", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user):
            return self.send_json(400, {"error": "Supply X-User."})
        if self.command == "GET" and path in ("/ledger", "/plans", "/trace", "/expenses"):
            return self.send_json(200, app.read(user, path[1:]))
        if self.command == "POST" and path == "/reconcile":
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 1048576:
                return self.send_json(413, {"error": "Upload a nonempty file up to 1 MiB."})
            try:
                result = analyze(self.rfile.read(size).decode("utf-8-sig"))
            except (ValueError, csv.Error) as error:
                return self.send_json(422, {"error": str(error)})
            return self.send_json(200, result)
        if self.command != "POST" or path != "/chat":
            return self.send_json(404, {"error": "Unknown route."})
        key = self.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", key):
            return self.send_json(400, {"error": "Supply Idempotency-Key."})
        size = int(self.headers.get("Content-Length", 0))
        if not 0 < size <= 8192:
            return self.send_json(400, {"error": "Expected 1–8192 bytes."})
        body = json.loads(self.rfile.read(size))
        if not isinstance(body, dict) or set(body) != {"message"} or not isinstance(body["message"], str):
            return self.send_json(400, {"error": "Expected a message string only."})
        body["message"].encode()
        self.send_json(*app.request(user, key, body["message"]))


if __name__ == "__main__":
    stop = threading.Event()
    with ThreadingHTTPServer((os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8000"))), Handler) as server:
        server.app = Engine(os.getenv("DB", "gold.db"), clock, source)
        thread = threading.Thread(target=worker, args=(server.app, stop), daemon=True)
        thread.start()
        print(f"Gold API listening on {server.server_address} | simulation | scheduler ready", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            thread.join()
