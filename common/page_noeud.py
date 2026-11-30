"""Tableau de bord web commun à Fog 2, Fog 3 et au Cloud (servi sur GET /).

La page interroge le service toutes les 2 secondes (/activite et /health) et affiche
en direct l'état du nœud, ses compteurs et chaque événement : question reçue,
décision prise, contrôles effectués, synchronisation…
"""
import json
from html import escape

_GABARIT = r"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>__NOM__ – tableau de bord</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--c:__COULEUR__;--fond:#f4f5f7;--encre:#1d2433;--gris:#667085;--bord:#e3e6eb}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,"Segoe UI",Arial,sans-serif;background:var(--fond);color:var(--encre)}
header{background:var(--c);color:#fff;padding:18px 28px;display:flex;align-items:center;gap:18px;flex-wrap:wrap}
header h1{margin:0;font-size:24px}
header .role{opacity:.9;font-size:14px;margin-top:3px}
header .etat{margin-left:auto;display:flex;align-items:center;gap:8px;font-size:14px;background:rgba(255,255,255,.15);padding:6px 12px;border-radius:20px}
.pastille{width:10px;height:10px;border-radius:50%;background:#9ca3af}
.pastille.ok{background:#4ade80;box-shadow:0 0 0 3px rgba(74,222,128,.3)}
.pastille.ko{background:#f87171}
main{max-width:1150px;margin:0 auto;padding:20px 24px 40px}
.cartes{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.carte{background:#fff;border:1px solid var(--bord);border-radius:10px;padding:12px 14px}
.carte .l{font-size:12px;color:var(--gris);text-transform:uppercase;letter-spacing:.03em}
.carte .v{font-size:22px;font-weight:600;margin-top:4px;word-break:break-word}
.carte .v.petit{font-size:15px}
.jauge{height:6px;background:#eef0f3;border-radius:3px;margin-top:8px;overflow:hidden}
.jauge div{height:100%;background:var(--c);width:0;transition:width .5s}
.jauge div.haut{background:#dc2626}
h2{font-size:15px;margin:26px 0 10px;color:var(--gris);text-transform:uppercase;letter-spacing:.04em}
.compteurs{display:flex;flex-wrap:wrap;gap:8px}
.cpt{background:#fff;border:1px solid var(--bord);border-radius:18px;padding:5px 12px;font-size:13px}
.cpt b{margin-left:6px}
.barre{display:flex;gap:10px;align-items:center;margin:26px 0 10px}
.barre h2{margin:0}
.barre label{font-size:13px;color:var(--gris);margin-left:auto}
#flux{display:flex;flex-direction:column;gap:10px}
.ev{background:#fff;border:1px solid var(--bord);border-left:5px solid #9ca3af;border-radius:10px;padding:12px 16px;animation:arrivee .5s}
@keyframes arrivee{from{background:#fff8dc}to{background:#fff}}
.ev.vert{border-left-color:#0b6b4f}.ev.violet{border-left-color:#4c3d99}.ev.orange{border-left-color:#b7791f}
.ev.rouge{border-left-color:#c53030}.ev.bleu{border-left-color:#2563eb}
.tete{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.heure{font-size:12px;color:var(--gris);font-variant-numeric:tabular-nums}
.type{font-size:12px;color:var(--gris);text-transform:uppercase;letter-spacing:.04em}
.badge{font-size:12px;font-weight:600;color:#fff;padding:2px 10px;border-radius:10px;background:#9ca3af}
.badge.vert{background:#0b6b4f}.badge.violet{background:#4c3d99}.badge.orange{background:#b7791f}
.badge.rouge{background:#c53030}.badge.bleu{background:#2563eb}
.duree{margin-left:auto;font-size:13px;color:var(--gris);font-variant-numeric:tabular-nums}
.titre{font-weight:600;margin:8px 0 6px;font-size:15px}
table{border-collapse:collapse;font-size:13px;width:100%}
td{padding:3px 0;vertical-align:top}
td.k{color:var(--gris);width:220px;padding-right:12px}
details{margin-top:6px;font-size:13px}
summary{cursor:pointer;color:var(--gris)}
.texte{white-space:pre-wrap;background:#f7f8fa;border-radius:6px;padding:8px 10px;margin-top:6px;line-height:1.45}
.vide{color:var(--gris);font-size:14px;padding:30px;text-align:center;background:#fff;border:1px dashed var(--bord);border-radius:10px}
</style></head><body>
<header>
  <div><h1>__NOM__</h1><div class="role">__ROLE__</div></div>
  <div class="etat"><span id="pastille" class="pastille"></span><span id="etat">connexion…</span></div>
</header>
<main>
  <div class="cartes" id="cartes"></div>
  <h2>Compteurs depuis le démarrage</h2>
  <div class="compteurs" id="compteurs"><span class="cpt">aucun événement</span></div>
  <div class="barre"><h2>Activité en direct</h2>
    <label><input type="checkbox" id="ouvrir"> déplier les textes</label></div>
  <div id="flux"><div class="vide" id="vide">En attente d'une première requête…</div></div>
</main>
<script>
const CHAMPS = __CHAMPS__;
let dernier = 0;
const esc = t => String(t ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const heure = ts => new Date(ts * 1000).toLocaleTimeString("fr-FR");
function valeur(v){
  if (v === true) return "oui";
  if (v === false) return "non";
  if (v === null || v === undefined) return "–";
  if (typeof v === "number") return Number.isInteger(v) ? v : Number(v.toFixed(v < 10 ? 3 : 1));
  return v;
}
function cartes(h){
  let html = "";
  for (const [cle, lib] of CHAMPS){
    const v = h[cle];
    const jauge = (cle === "cpu" || cle === "ram") && typeof v === "number";
    const petit = typeof v === "string" && v.length > 12;
    html += `<div class="carte"><div class="l">${esc(lib)}</div>` +
      `<div class="v${petit ? " petit" : ""}">${esc(valeur(v))}${jauge ? " %" : ""}</div>` +
      (jauge ? `<div class="jauge"><div class="${v > 85 ? "haut" : ""}" style="width:${Math.min(v,100)}%"></div></div>` : "") +
      `</div>`;
  }
  document.getElementById("cartes").innerHTML = html;
}
async function sante(){
  try{
    const r = await fetch("health"); const h = await r.json();
    cartes(h);
    document.getElementById("pastille").className = "pastille ok";
    document.getElementById("etat").textContent = h.surcharge ? "en ligne · mode allégé" : "en ligne";
  }catch(e){
    document.getElementById("pastille").className = "pastille ko";
    document.getElementById("etat").textContent = "service injoignable";
  }
}
function evenement(e){
  const lignes = e.lignes.map(([k, v]) => `<tr><td class="k">${esc(k)}</td><td>${esc(v)}</td></tr>`).join("");
  const ouvrir = document.getElementById("ouvrir").checked ? " open" : "";
  const texte = e.texte ? `<details${ouvrir}><summary>Texte</summary><div class="texte">${esc(e.texte)}</div></details>` : "";
  const d = document.createElement("div");
  d.className = "ev " + e.couleur;
  d.innerHTML = `<div class="tete"><span class="heure">${heure(e.ts)}</span><span class="type">${esc(e.type)}</span>` +
    (e.badge ? `<span class="badge ${e.couleur}">${esc(e.badge)}</span>` : "") +
    (e.duree_ms !== null ? `<span class="duree">${e.duree_ms >= 1000 ? (e.duree_ms/1000).toFixed(1) + " s" : Math.round(e.duree_ms) + " ms"}</span>` : "") +
    `</div><div class="titre">${esc(e.titre)}</div>` +
    (lignes ? `<table>${lignes}</table>` : "") + texte;
  return d;
}
async function activite(){
  try{
    const r = await fetch("activite?apres=" + dernier); const a = await r.json();
    const flux = document.getElementById("flux");
    for (const e of a.evenements){
      document.getElementById("vide")?.remove();
      flux.prepend(evenement(e));
      dernier = Math.max(dernier, e.id);
    }
    while (flux.children.length > 100) flux.lastChild.remove();
    const c = Object.entries(a.compteurs).sort();
    if (c.length) document.getElementById("compteurs").innerHTML =
      c.map(([k, v]) => `<span class="cpt">${esc(k)}<b>${v}</b></span>`).join("");
  }catch(e){}
}
sante(); activite();
setInterval(activite, 2000); setInterval(sante, 3000);
</script></body></html>"""


def page_noeud(nom: str, role: str, couleur: str, champs) -> str:
    """champs : liste de (clé de /health, libellé) affichés en cartes."""
    return (_GABARIT.replace("__NOM__", escape(nom)).replace("__ROLE__", escape(role))
            .replace("__COULEUR__", couleur).replace("__CHAMPS__", json.dumps([list(c) for c in champs],
                                                                              ensure_ascii=False)))
