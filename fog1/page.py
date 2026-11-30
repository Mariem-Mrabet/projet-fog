"""Petite interface web servie par Fog 1 sur http://<ip-fog1>:8001/"""

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Fog RAG – Fog 1</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#1d2433;background:#f6f7f9}
 h1{font-size:22px;margin-bottom:4px} .sub{color:#667;margin-top:0}
 textarea{width:100%;min-height:90px;padding:10px;font-size:15px;border:1px solid #ccd;border-radius:8px;box-sizing:border-box}
 button{padding:9px 18px;font-size:15px;border:0;border-radius:8px;background:#0b6b4f;color:#fff;cursor:pointer;margin-top:8px}
 button:disabled{opacity:.5} .card{background:#fff;border:1px solid #e1e4ea;border-radius:10px;padding:14px 16px;margin-top:16px}
 .badge{display:inline-block;padding:2px 10px;border-radius:12px;font-size:13px;margin-right:6px;color:#fff}
 .cache{background:#6b7280}.local{background:#0b6b4f}.local_verifie{background:#2f855a}.cloud{background:#4c3d99}
 .degrade{background:#b7791f}.erreur{background:#c53030}
 .src{font-size:13px;color:#556;border-left:3px solid #dde;padding-left:8px;margin:6px 0}
 pre{white-space:pre-wrap;font-size:13px;background:#f0f2f5;padding:10px;border-radius:8px}
 .ans{white-space:pre-wrap;line-height:1.5}
 .sub a{color:#0b6b4f;font-weight:600;margin-right:10px}
</style></head><body>
<h1>Système Fog : questions-réponses</h1>
<p class="sub">Fog 1 (entrée) → Fog 2 (recherche et score) → Fog 3 (LLM local) ou Cloud (validé par Fog 3)</p>
<p class="sub">Tableaux de bord en direct : __LIENS__</p>
<textarea id="q" placeholder="Pose ta question…"></textarea>
<button id="b" onclick="poser()">Envoyer</button>
<div id="r"></div>
<div class="card"><b>Indicateurs</b> <button onclick="stats()" style="margin:0 0 0 8px;padding:4px 10px;font-size:13px">Actualiser</button>
<button onclick="statut()" style="margin:0 0 0 4px;padding:4px 10px;font-size:13px;background:#4c3d99">État des nœuds</button>
<pre id="s">…</pre></div>
<script>
function esc(t){return (t||"").replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]))}
async function poser(){
 const q=document.getElementById("q").value.trim(); if(!q) return;
 const b=document.getElementById("b"); b.disabled=true; b.textContent="En cours…";
 try{
  const r=await fetch("/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({query:q})});
  const d=await r.json();
  let h=`<div class="card"><span class="badge ${d.route}">${d.route}</span>`+
   `<span class="badge ${d.validated?'local':'erreur'}">${d.validated?'validée':'non validée'}</span>`+
   ` score ${d.score??'-'} · ${d.latence_ms} ms<p class="ans">${esc(d.answer)}</p>`;
  (d.sources||[]).slice(0,4).forEach(s=>{h+=`<div class="src">[${s.origine||'fog'}] ${esc(s.source)} (${s.score})<br>${esc((s.texte||'').slice(0,220))}…</div>`});
  h+=`<details><summary>Détails</summary><pre>${esc(JSON.stringify(d.details,null,2))}</pre></details></div>`;
  document.getElementById("r").innerHTML=h+document.getElementById("r").innerHTML;
  stats();
 }catch(e){alert("Erreur : "+e)} b.disabled=false; b.textContent="Envoyer";
}
async function stats(){const r=await fetch("/stats");document.getElementById("s").textContent=JSON.stringify(await r.json(),null,2)}
async function statut(){document.getElementById("s").textContent="Interrogation des nœuds…";const r=await fetch("/status");document.getElementById("s").textContent=JSON.stringify(await r.json(),null,2)}
document.getElementById("q").addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.ctrlKey||e.metaKey))poser()});
stats();
</script></body></html>"""
