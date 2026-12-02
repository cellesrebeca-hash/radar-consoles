"""Gera o painel estático (docs/index.html) — pode ser aberto localmente ou publicado no GitHub Pages."""
from __future__ import annotations

import json
from datetime import timedelta
from statistics import median

from . import config, telegram
from .classify import SUMMARY_GROUPS, VARIANTS
from .db import DB, iso, now


def _rows(rows):
    return [dict(r) for r in rows]


def collect_data(db: DB) -> dict:
    from .engine import best_by_group, source_interval  # evita import circular
    from .sources import ALL

    best = best_by_group(db)
    summary = []
    for g, label in SUMMARY_GROUPS.items():
        r = best.get(g)
        summary.append({"group": g, "label": label,
                        "price": r["final_price"] if r else None,
                        "store": r["store"] if r else None,
                        "url": r["url"] if r else None,
                        "title": r["title"] if r else None})

    offers = _rows(db.q("SELECT * FROM offers WHERE status!='indisponível' ORDER BY final_price"))
    for o in offers:
        o["group"] = VARIANTS[o["variant"]][2]
        o["variant_label"] = VARIANTS[o["variant"]][1]
        o["flags"] = json.loads(o["flags"] or "[]")

    promos = _rows(db.q(
        "SELECT a.ts, a.final_price, a.tier, a.sent, a.error, o.variant, o.store, o.seller, o.title, o.url, "
        "o.status, o.reliability, o.price_cash FROM alerts a JOIN offers o ON o.key=a.offer_key "
        "ORDER BY a.ts DESC LIMIT 200"))
    for p in promos:
        p["variant_label"] = VARIANTS[p["variant"]][1]

    review = _rows(db.q("SELECT * FROM offers WHERE status='precisa de verificação' ORDER BY final_price"))
    for o in review:
        o["variant_label"] = VARIANTS[o["variant"]][1]

    # evolução diária: menor preço confiável por grupo e por dia
    series: dict[str, dict[str, float]] = {g: {} for g in SUMMARY_GROUPS}
    for r in db.q("SELECT substr(h.ts,1,10) d, h.variant, MIN(h.final_price) p FROM price_history h "
                  "JOIN offers o ON o.key=h.offer_key WHERE h.available=1 AND o.reliability IN ('Alta','Média') "
                  "GROUP BY d, h.variant"):
        g = VARIANTS[r["variant"]][2]
        cur = series[g].get(r["d"])
        series[g][r["d"]] = r["p"] if cur is None else min(cur, r["p"])

    stats = {}
    for g in SUMMARY_GROUPS:
        variants = [v for v, info in VARIANTS.items() if info[2] == g]
        ph = ",".join("?" * len(variants))
        prices = [x["final_price"] for x in db.q(
            f"SELECT h.final_price FROM price_history h JOIN offers o ON o.key=h.offer_key "
            f"WHERE h.variant IN ({ph}) AND h.available=1 AND o.reliability IN ('Alta','Média')", variants)]
        # desconsidera anúncios com preço abusivo (> 1,6x a mediana), que distorcem maior/média
        if prices:
            med = median(prices)
            prices = [p for p in prices if p <= med * 1.6]
        lc = db.one(f"SELECT MAX(last_change) lc FROM offers WHERE variant IN ({ph})", variants)
        r = {"mn": min(prices) if prices else None, "mx": max(prices) if prices else None,
             "av": round(sum(prices) / len(prices), 2) if prices else None, "lc": lc["lc"] if lc else None}
        lowstore = db.one(f"SELECT h.store, h.ts FROM price_history h JOIN offers o ON o.key=h.offer_key "
                          f"WHERE h.variant IN ({ph}) AND h.available=1 AND o.reliability IN ('Alta','Média') "
                          f"ORDER BY h.final_price, h.ts LIMIT 1", variants)
        stats[g] = {"min": r["mn"], "max": r["mx"], "avg": r["av"], "last_change": r["lc"],
                    "min_store": lowstore["store"] if lowstore else None}

    sources = _rows(db.q("SELECT * FROM source_status ORDER BY source"))
    known = {s["source"] for s in sources}
    for name, mod in ALL.items():
        if name not in known:
            sources.append({"source": name, "label": mod.LABEL, "last_run": None, "ok": None,
                            "error": "desativada (credenciais não configuradas)" if name == "mercadolivre" else
                            "ainda não executada", "interval_min": source_interval(name)})
    stores_seen = [r["store"] for r in db.q(
        "SELECT DISTINCT store FROM offers WHERE last_seen>=? ORDER BY store",
        (iso(now() - timedelta(days=2)),))]
    return {
        "generated": iso(now()),
        "max_price": config.MAX_PRICE,
        "tiers": config.TIERS,
        "summary": summary,
        "offers": offers,
        "promos": promos,
        "review": review,
        "series": series,
        "stats": stats,
        "groups": SUMMARY_GROUPS,
        "sources": sources,
        "stores_seen": stores_seen,
        "last_cycle": db.get_meta("last_cycle"),
        "priority_interval": config.INTERVAL_PRIORITY_MIN,
        "telegram": {
            "configured": telegram.configured(),
            "last_ok": db.get_meta("telegram_last_ok"),
            "last_error": db.get_meta("telegram_last_error"),
        },
    }


def build(db: DB) -> None:
    data = collect_data(db)
    page = TEMPLATE.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False, default=str)
                            .replace("</", "<\\/"))
    config.DASHBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.DASHBOARD_PATH.write_text(page, encoding="utf-8")


TEMPLATE = r"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Radar de Consoles — Xbox Series S e PS5</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#16181d;--muted:#667085;--line:#e4e7ec;--accent:#2f6fed;
--ok:#12805c;--warn:#b54708;--bad:#c01048;--chip:#eef2ff}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#171a21;--ink:#e8eaee;--muted:#98a2b3;
--line:#272b35;--accent:#6b9bff;--ok:#3ccf91;--warn:#f5a524;--bad:#ff5c8a;--chip:#1e2433}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background:var(--bg);color:var(--ink)}
header{padding:28px 24px 8px;max-width:1200px;margin:auto}
h1{margin:0;font-size:24px;letter-spacing:-.01em}h2{font-size:17px;margin:0 0 12px}
.sub{color:var(--muted);font-size:13px}
main{max-width:1200px;margin:auto;padding:8px 24px 48px;display:grid;gap:20px;grid-template-columns:minmax(0,1fr)}
.card{min-width:0}.kpi{min-width:0}
@media (max-width:600px){header{padding:20px 14px 4px}main{padding:8px 10px 32px}.card{padding:14px}
.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi .v{font-size:20px}}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(190px,1fr))}
.kpi .label{color:var(--muted);font-size:13px}.kpi .v{font-size:24px;font-weight:650;font-variant-numeric:tabular-nums}
.kpi .s{font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.in{color:var(--ok)}.out{color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th{text-align:left;color:var(--muted);font-weight:550;border-bottom:1px solid var(--line);padding:8px 6px;white-space:nowrap}
td{border-bottom:1px solid var(--line);padding:8px 6px;vertical-align:top}
td.n{font-variant-numeric:tabular-nums;white-space:nowrap;text-align:right}
.scroll{overflow-x:auto}
.chip{display:inline-block;padding:1px 8px;border-radius:99px;background:var(--chip);font-size:12px;white-space:nowrap}
.Alta{color:var(--ok)}.Média{color:var(--warn)}.Baixa{color:var(--bad)}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}
.dot.ok{background:var(--ok)}.dot.err{background:var(--bad)}.dot.idle{background:var(--muted)}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
.tabs button{border:1px solid var(--line);background:transparent;color:var(--ink);border-radius:99px;
padding:4px 12px;cursor:pointer;font:inherit;font-size:13px}.tabs button.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.empty{color:var(--muted);padding:12px 0}
.charts{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(340px,1fr))}
.small{font-size:12px;color:var(--muted)}
</style>
</head>
<body>
<header>
  <h1>🎮 Radar de Consoles</h1>
  <div class="sub" id="sub"></div>
</header>
<main>
  <section class="card"><h2>Resumo — menor preço confiável disponível agora</h2><div class="grid" id="kpis"></div></section>
  <section class="card"><h2>Status do monitoramento</h2><div class="grid" id="status"></div>
    <div class="scroll" style="margin-top:14px"><table id="sources"></table></div></section>
  <section class="card"><h2>Histórico de promoções (alertas)</h2><div class="scroll"><table id="promos"></table></div></section>
  <section class="card"><h2>Ofertas atuais</h2><div class="tabs" id="tabs"></div><div class="scroll"><table id="offers"></table></div></section>
  <section class="card"><h2>Precisam de verificação</h2><div class="small" style="margin-bottom:8px">Ofertas dentro do orçamento, mas com loja/vendedor pouco confiável, preço suspeito ou desconto fictício. Não geram alerta.</div><div class="scroll"><table id="review"></table></div></section>
  <section class="card"><h2>Histórico de preços por console</h2><div class="small" style="margin-bottom:10px">Somente lojas de confiabilidade Alta/Média. Maior preço e média desconsideram anúncios com preço abusivo (acima de 1,6× a mediana).</div><div class="grid" id="stats" style="margin-bottom:16px"></div><div class="charts" id="charts"></div></section>
</main>
<script>
const D = /*__DATA__*/null;
const brl = v => v==null ? "—" : v.toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const dt = s => s ? new Date(s).toLocaleString("pt-BR",{dateStyle:"short",timeStyle:"short"}) : "—";
const esc = s => String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const tier = p => { if(p==null) return ""; for(const [lim,l] of D.tiers){ if(p<=lim) return l } return "acima do orçamento" };
const el = id => document.getElementById(id);

el("sub").textContent = `Orçamento: até ${brl(D.max_price)} · Última verificação: ${dt(D.last_cycle)} · Painel gerado em ${dt(D.generated)}`;

el("kpis").innerHTML = D.summary.map(s => `<div class="kpi"><div class="label">${esc(s.label)}</div>
  <div class="v ${s.price!=null && s.price<=D.max_price?'in':''}">${brl(s.price)}</div>
  <div class="s">${s.store?`<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.store)}</a> · ${esc(tier(s.price))}`:"sem oferta confiável"}</div></div>`).join("")
 + `<div class="kpi"><div class="label">Promoções encontradas</div><div class="v">${new Set(D.promos.map(p=>p.title+p.store)).size}</div><div class="s">ofertas ≤ ${brl(D.max_price)} notificadas</div></div>
   <div class="kpi"><div class="label">Lojas monitoradas</div><div class="v">${D.stores_seen.length}</div><div class="s" title="${esc(D.stores_seen.join(", "))}">${esc(D.stores_seen.join(", "))}</div></div>`;

const ageMin = D.last_cycle ? (Date.now()-new Date(D.last_cycle))/60000 : Infinity;
const active = ageMin <= D.priority_interval*2 + 15;
const tg = D.telegram;
const nexts = D.sources.filter(s=>s.last_run).map(s=>new Date(new Date(s.last_run).getTime()+s.interval_min*60000));
const next = nexts.length ? new Date(Math.min(...nexts)) : null;
el("status").innerHTML = [
  ["Monitoramento", active?"ativo":"parado/atrasado", active?"ok":"err", `último ciclo há ${isFinite(ageMin)?Math.round(ageMin)+" min":"—"}`],
  ["Lojas com erro", String(D.sources.filter(s=>s.ok===0).length), D.sources.some(s=>s.ok===0)?"err":"ok", D.sources.filter(s=>s.ok===0).map(s=>s.source).join(", ")||"nenhuma"],
  ["Próxima verificação", next?dt(next):"—", "idle", "aprox., conforme o agendador"],
  ["Notificações (Telegram)", !tg.configured?"não configurado":(tg.last_error && (!tg.last_ok || tg.last_error.slice(0,19)>tg.last_ok)?"com erro":"funcionando"),
     !tg.configured?"err":(tg.last_error && (!tg.last_ok || tg.last_error.slice(0,19)>tg.last_ok)?"err":"ok"),
     tg.last_ok?`último envio ${dt(tg.last_ok)}`:(tg.last_error?esc(tg.last_error.slice(26,90)):"nenhum envio ainda")],
].map(([l,v,c,s])=>`<div class="kpi"><div class="label">${l}</div><div class="v" style="font-size:18px"><span class="dot ${c}"></span>${esc(v)}</div><div class="s">${s}</div></div>`).join("");

el("sources").innerHTML = `<tr><th>Fonte</th><th>Status</th><th>Última consulta</th><th>Intervalo</th><th class="n">Anúncios</th><th class="n">Consoles válidos</th><th>Erro</th></tr>` +
  D.sources.map(s=>`<tr><td>${esc(s.label||s.source)}</td><td><span class="dot ${s.ok===1?"ok":s.ok===0?"err":"idle"}"></span>${s.ok===1?"ok":s.ok===0?"erro":"—"}</td>
  <td>${dt(s.last_run)}</td><td>${s.interval_min?s.interval_min+" min":"—"}</td><td class="n">${s.items??"—"}</td><td class="n">${s.accepted??"—"}</td><td class="small">${esc(s.error||"")}</td></tr>`).join("");

el("promos").innerHTML = D.promos.length ? `<tr><th>Encontrada em</th><th>Console / versão</th><th>Loja</th><th>Vendedor</th><th class="n">Preço</th><th>Classificação</th><th>Status</th><th>Telegram</th><th>Link</th></tr>` +
  D.promos.map(p=>`<tr><td>${dt(p.ts)}</td><td>${esc(p.variant_label)}<div class="small">${esc(p.title.slice(0,90))}</div></td><td>${esc(p.store)}</td><td>${esc(p.seller)}</td>
  <td class="n">${brl(p.final_price)}</td><td><span class="chip">${esc(p.tier)}</span></td><td>${esc(p.status)}</td><td>${p.sent?"enviado":"<span class=Baixa>"+esc(p.error||"não enviado")+"</span>"}</td>
  <td><a href="${esc(p.url)}" target="_blank" rel="noopener">abrir</a></td></tr>`).join("")
  : `<tr><td class="empty">Nenhuma promoção até ${brl(D.max_price)} encontrada ainda. O monitoramento continua.</td></tr>`;

let curTab = "all";
function renderOffers(){
  const list = D.offers.filter(o=>curTab==="all"||o.group===curTab);
  el("offers").innerHTML = list.length ? `<tr><th>Versão</th><th>Loja</th><th>Vendedor</th><th class="n">À vista/Pix</th><th class="n">Cartão</th><th>Parcelamento</th><th>Frete</th><th class="n">Final</th><th>Faixa</th><th>Confiab.</th><th>Visto</th></tr>` +
  list.map(o=>`<tr><td><a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(o.variant_label)}</a><div class="small">${esc(o.title.slice(0,100))}${o.flags.length?" · "+esc(o.flags.join("; ")):""}</div></td>
  <td>${esc(o.store)}</td><td class="small">${esc(o.seller)}</td><td class="n">${brl(o.price_cash)}</td><td class="n">${brl(o.price_card)}</td><td class="small">${esc(o.installments||"—")}</td>
  <td class="small">${o.shipping!=null?brl(o.shipping):esc(o.shipping_note||"—")}</td><td class="n"><b class="${o.final_price<=D.max_price?'in':''}">${brl(o.final_price)}</b></td>
  <td><span class="chip">${esc(tier(o.final_price))}</span></td><td class="${esc(o.reliability)}" title="${esc(o.reliability_notes)}">${esc(o.reliability)}</td><td class="small">${dt(o.last_seen)}</td></tr>`).join("")
  : `<tr><td class="empty">Nenhuma oferta disponível nesta categoria agora.</td></tr>`;
}
el("tabs").innerHTML = [["all","Todas"],...Object.entries(D.groups)].map(([k,l])=>`<button data-k="${k}" class="${k==="all"?"on":""}">${esc(l)}</button>`).join("");
el("tabs").onclick = e => { const b=e.target.closest("button"); if(!b) return; curTab=b.dataset.k;
  [...el("tabs").children].forEach(x=>x.classList.toggle("on",x===b)); renderOffers(); };
renderOffers();

el("review").innerHTML = D.review.length ? `<tr><th>Versão</th><th>Loja</th><th>Vendedor</th><th class="n">Preço</th><th>Motivo</th><th>Link</th></tr>` +
  D.review.map(o=>`<tr><td>${esc(o.variant_label)}<div class="small">${esc(o.title.slice(0,90))}</div></td><td>${esc(o.store)}</td><td>${esc(o.seller)}</td><td class="n">${brl(o.final_price)}</td>
  <td class="small">${esc(o.reliability)} — ${esc(o.reliability_notes)}</td><td><a href="${esc(o.url)}" target="_blank" rel="noopener">abrir</a></td></tr>`).join("")
  : `<tr><td class="empty">Nada pendente de verificação.</td></tr>`;

el("stats").innerHTML = Object.entries(D.groups).map(([g,l])=>{const s=D.stats[g]; return `<div class="kpi"><div class="label">${esc(l)}</div>
  <div class="small">Menor: <b>${brl(s.min)}</b>${s.min_store?" ("+esc(s.min_store)+")":""}<br>Maior: ${brl(s.max)}<br>Média: ${brl(s.avg)}<br>Última alteração: ${dt(s.last_change)}</div></div>`}).join("");

// Gráfico de linha em SVG puro (sem bibliotecas externas)
function lineChart(pts){
  const W=520,H=200,L=64,R=12,T=12,B=28, vals=pts.map(p=>p[1]).concat([D.max_price]);
  let lo=Math.min(...vals), hi=Math.max(...vals); const pad=(hi-lo)*0.1||200; lo-=pad; hi+=pad;
  const x=i=>L+(pts.length===1?(W-L-R)/2:i*(W-L-R)/(pts.length-1)), y=v=>T+(hi-v)*(H-T-B)/(hi-lo);
  const ticks=[0,1,2,3].map(k=>lo+(hi-lo)*k/3);
  const lab=d=>d.split("-").reverse().slice(0,2).join("/");
  const step=Math.max(1,Math.ceil(pts.length/6));
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" style="overflow:visible">
   ${ticks.map(t=>`<line x1="${L}" x2="${W-R}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${L-6}" y="${y(t)+4}" text-anchor="end" font-size="11" fill="var(--muted)">${Math.round(t).toLocaleString("pt-BR")}</text>`).join("")}
   <line x1="${L}" x2="${W-R}" y1="${y(D.max_price)}" y2="${y(D.max_price)}" stroke="var(--ok)" stroke-dasharray="5 4"/>
   <text x="${W-R}" y="${y(D.max_price)-5}" text-anchor="end" font-size="11" fill="var(--ok)">orçamento</text>
   <polyline fill="none" stroke="var(--accent)" stroke-width="2.2" points="${pts.map((p,i)=>x(i)+","+y(p[1])).join(" ")}"/>
   ${pts.map((p,i)=>`<circle cx="${x(i)}" cy="${y(p[1])}" r="3.2" fill="var(--accent)"><title>${lab(p[0])}: ${brl(p[1])}</title></circle>`).join("")}
   ${pts.map((p,i)=>i%step===0||i===pts.length-1?`<text x="${x(i)}" y="${H-8}" text-anchor="middle" font-size="11" fill="var(--muted)">${lab(p[0])}</text>`:"").join("")}
  </svg>`;
}
for (const [g,l] of Object.entries(D.groups)) {
  const pts = Object.entries(D.series[g]||{}).sort();
  const box = document.createElement("div"); el("charts").appendChild(box);
  box.innerHTML = `<div class="small"><b>${esc(l)}</b> — menor preço confiável por dia</div>` +
    (pts.length ? lineChart(pts) : `<div class="empty">sem histórico ainda</div>`);
}
</script>
</body>
</html>
"""
