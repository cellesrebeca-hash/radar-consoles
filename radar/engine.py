"""Ciclo de monitoramento: coleta -> classificação -> histórico -> avaliação -> alertas -> painel.

Nenhuma etapa usa IA: comparações de preço e regras são feitas em Python puro.
"""
from __future__ import annotations

import html
import json
import logging
import time
from datetime import timedelta
from statistics import median

from . import config, stores, telegram
from .classify import SUMMARY_GROUPS, VARIANTS, classify, tier_for
from .db import DB, iso, now, parse
from .http import BlockedError, Fetcher, RobotsDisallowed
from .sources import ALL as SOURCES
from .sources import mercadolivre, zoom

log = logging.getLogger("radar")


def source_interval(name: str) -> int:
    mod = SOURCES[name]
    custom = config.env_int(f"RADAR_INTERVAL_{name.upper()}_MIN", 0)
    if custom:
        return custom
    return config.INTERVAL_PRIORITY_MIN if mod.PRIORITY == "priority" else config.INTERVAL_SECONDARY_MIN


def source_enabled(name: str) -> bool:
    if name == "mercadolivre":
        return mercadolivre.enabled()
    return config.env_bool(f"RADAR_SOURCE_{name.upper()}", True)


# ------------------------------------------------------------------ normalização
def build_offer(raw: dict, db: DB) -> tuple[dict | None, str | None]:
    if raw.get("is_openbox"):
        return None, "open box"
    c = classify(raw["title"])
    if not c.ok:
        return None, c.reject_reason
    cash, card = raw.get("price_cash"), raw.get("price_card")
    base = min(p for p in (cash, card) if p) if (cash or card) else None
    if not base or base < 300:  # preço absurdo = anúncio de acessório/sinal ou erro
        return None, "preço inválido"
    shipping = raw.get("shipping")
    final = round(base + (shipping or 0), 2)
    flags = list(raw.get("flags") or [])
    if c.is_bundle:
        flags.append("kit com jogo/brinde")
    tnorm = raw["title"].lower()
    if ("pré-venda" in tnorm or "pre-venda" in tnorm or "pré venda" in tnorm) and "pré-venda" not in flags:
        flags.append("pré-venda")
    level, notes = stores.assess(raw["store"], raw.get("seller"), raw.get("seller_type", "desconhecido"),
                                 raw.get("warranty"), c.imported, seller_excellent=bool(raw.get("seller_excellent")))
    key = f"{raw['source']}:{stores.display_name(raw['store'])}:{raw['external_id']}"
    return {
        "key": key, "source": raw["source"], "store": stores.display_name(raw["store"]),
        "seller": raw.get("seller") or "não informado", "seller_type": raw.get("seller_type"),
        "external_id": raw["external_id"], "title": raw["title"], "url": raw["url"],
        "variant": c.variant, "storage": c.storage, "has_disc": int(bool(c.has_disc)), "is_bundle": int(c.is_bundle),
        "price_cash": cash, "price_card": card, "installments": raw.get("installments"),
        "shipping": shipping, "shipping_note": raw.get("shipping_note"), "final_price": final,
        "coupon": raw.get("coupon"), "warranty": raw.get("warranty"), "reliability": level,
        "reliability_notes": "; ".join(notes), "verification": raw.get("verification"),
        "available": int(bool(raw.get("available"))), "status": "ativa" if raw.get("available") else "indisponível",
        "flags": json.dumps(flags, ensure_ascii=False), "list_price": raw.get("list_price"),
    }, None


# ------------------------------------------------------------------ análise de preço
def analyze(o: dict, db: DB) -> dict:
    """Detecta desconto real x fictício e anúncios suspeitos comparando com o histórico."""
    price = o["final_price"]
    prev = db.previous_price(o["key"], price)
    own = [p for _, p in db.offer_prices_since(o["key"], 30)]
    own_median = median(own) if len(own) >= 3 else None
    var_median = db.variant_median(o["variant"], 30, exclude_key=o["key"])
    warnings: list[str] = []
    fake = False

    # Aumento artificial antes do desconto: preço subiu >=10% nos últimos 14 dias e "caiu" de volta
    recent = db.offer_prices_since(o["key"], 14)
    if len(recent) >= 3:
        peak = max(p for _, p in recent)
        older = [p for ts, p in db.offer_prices_since(o["key"], 45)
                 if parse(ts) < now() - timedelta(days=14)]
        base_before = median(older) if older else None
        if base_before and peak >= base_before * 1.10 and price >= base_before * 0.98:
            fake = True
            warnings.append("preço foi inflado recentemente e voltou ao normal — desconto fictício")

    reference = own_median or prev or o.get("list_price")
    discount = round((1 - price / reference) * 100, 1) if reference and reference > price else 0.0
    if o.get("list_price") and not own_median and not prev:
        warnings.append("desconto calculado sobre o preço \"de\" informado pela loja (ainda sem histórico próprio)")

    suspicious = False
    if var_median and price < var_median * config.SUSPICIOUS_RATIO:
        suspicious = True
        warnings.append(f"preço {int((1 - price / var_median) * 100)}% abaixo da mediana do mercado — "
                        "bom demais para ser verdade, verificar com cuidado")
    r = db.one("SELECT COUNT(DISTINCT substr(ts,1,10)) n FROM price_history WHERE variant=?", (o["variant"],))
    return {"previous": prev, "discount": discount, "fake": fake, "suspicious": suspicious,
            "variant_median": var_median, "warnings": warnings, "history_days": r["n"] if r else 0}


def verdict(o: dict, a: dict, tier: str, lowest_ever: float | None) -> str:
    parts = []
    if a["fake"] or a["suspicious"]:
        return "⚠️ ATENÇÃO: " + "; ".join(a["warnings"]) + ". Não compre sem verificar."
    parts.append(f"Classificação {tier}.")
    history_days = a.get("history_days", 0)
    if lowest_ever and o["final_price"] <= lowest_ever and history_days >= 3:
        parts.append(f"Menor preço registrado em {history_days} dias de monitoramento.")
    elif history_days < 3:
        parts.append("Histórico ainda curto para dizer se é o menor preço.")
    elif lowest_ever:
        parts.append(f"Menor preço histórico: R$ {fmt(lowest_ever)}.")
    if a["variant_median"]:
        diff = (1 - o["final_price"] / a["variant_median"]) * 100
        parts.append(f"{abs(diff):.0f}% {'abaixo' if diff >= 0 else 'acima'} da mediana de 30 dias "
                     f"(R$ {fmt(a['variant_median'])}).")
    parts.append({"Alta": "Loja confiável — vale a pena.",
                  "Média": "Confira vendedor e garantia antes de comprar.",
                  "Baixa": "Risco elevado."}[o["reliability"]])
    if o["is_bundle"]:
        parts.append("Inclui jogo/brinde.")
    return " ".join(parts)


def fmt(v: float | None) -> str:
    if v is None:
        return "não informado"
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def money(v: float | None) -> str:
    return "não informado" if v is None else f"R$ {fmt(v)}"


def format_alert(o: dict, a: dict, tier: str, lowest_ever: float | None) -> str:
    e = html.escape
    fam, label, _ = VARIANTS[o["variant"]]
    disc = {1: "com leitor de disco", 0: "sem leitor (digital)"}[o["has_disc"]]
    if fam.startswith("Xbox"):
        disc = "sem leitor de disco (digital)"
    pix = fmt(o["price_cash"]) if o["source"] != "zoom" else f"{fmt(o['price_cash'])} (à vista)"
    flags = json.loads(o["flags"] or "[]")
    lines = [
        "🎮 <b>NOVA PROMOÇÃO ENCONTRADA!</b>" if not a.get("is_drop") else "📉 <b>PREÇO CAIU DE NOVO!</b>",
        f"<b>{e(tier)}</b>",
        "",
        f"<b>Produto:</b> {e(fam)}",
        f"<b>Versão:</b> {e(label)} — {e(disc)}",
        f"<b>Anúncio:</b> {e(o['title'][:160])}",
        f"<b>Armazenamento:</b> {e(o['storage'] or 'não informado')}",
        f"<b>Loja:</b> {e(o['store'])}",
        f"<b>Vendedor:</b> {e(o['seller'])}",
        f"<b>Preço anterior:</b> {money(a['previous'])}",
        f"<b>Preço atual:</b> {money(o['final_price'] - (o['shipping'] or 0))}",
        f"<b>Preço no Pix:</b> R$ {pix}",
        f"<b>Preço no cartão:</b> {money(o['price_card'])}",
        f"<b>Parcelamento:</b> {e(o['installments'] or 'não informado')}",
        f"<b>Frete:</b> {('R$ ' + fmt(o['shipping'])) if o['shipping'] is not None else e(o['shipping_note'] or 'não informado')}",
        f"<b>Preço final:</b> R$ {fmt(o['final_price'])}"
        + ("" if o["shipping"] is not None else " (sem frete)"),
        f"<b>Desconto:</b> {a['discount']:.0f}%" + (" (vs. histórico)" if a["discount"] else " (sem histórico suficiente)"),
        f"<b>Cupom:</b> {e(o['coupon'] or 'não necessário/não informado')}",
        f"<b>Confiabilidade:</b> {e(o['reliability'])} — {e(o['reliability_notes'])}",
        f"<b>Verificação:</b> {e(o['verification'] or '')}",
    ]
    if flags:
        lines.append(f"<b>Observações:</b> {e('; '.join(flags))}")
    lines += [
        f"<b>Link direto:</b> {e(o['url'])}",
        f"<b>Última verificação:</b> {now().strftime('%d/%m/%Y %H:%M')} (Brasília)",
        "",
        f"<b>AVALIAÇÃO:</b> {e(verdict(o, a, tier, lowest_ever))}",
    ]
    return "\n".join(lines)


def lowest_ever(db: DB, variant: str) -> float | None:
    r = db.one("SELECT MIN(h.final_price) m FROM price_history h JOIN offers o ON o.key=h.offer_key "
               "WHERE h.variant=? AND h.available=1 AND o.reliability IN ('Alta','Média')", (variant,))
    return r["m"] if r and r["m"] else None


def maybe_alert(o: dict, db: DB, result: dict) -> None:
    if not o["available"] or o["final_price"] > config.MAX_PRICE:
        return
    a = analyze(o, db)
    tier = tier_for(o["final_price"], config.TIERS)
    # Ofertas não confirmáveis ou arriscadas vão para o painel como "precisa de verificação"
    if o["reliability"] == "Baixa" or a["fake"] or a["suspicious"]:
        db.conn.execute("UPDATE offers SET status='precisa de verificação' WHERE key=?", (o["key"],))
        result["needs_review"] += 1
        return
    last = db.last_alert(o["key"])
    retry_id = None
    if last:
        drop = last["final_price"] - o["final_price"]
        dropped = drop >= config.REALERT_DROP_ABS or drop >= last["final_price"] * config.REALERT_DROP_PCT / 100
        if not dropped:
            if last["sent"] or not telegram.configured():
                return  # já avisado (ou já pendente) e o preço não caiu o suficiente: nada a fazer
            retry_id = last["id"]  # alerta ficou pendente (Telegram fora do ar/não configurado): reenviar
        elif last["sent"]:
            a["is_drop"] = True
    low = lowest_ever(db, o["variant"])
    msg = format_alert(o, a, tier, low)
    sent, err = False, None
    if telegram.configured():
        try:
            telegram.send(msg)
            sent = True
            db.set_meta("telegram_last_ok", iso(now()))
        except telegram.TelegramError as ex:
            err = str(ex)
            db.set_meta("telegram_last_error", f"{iso(now())} {ex}")
    else:
        err = "Telegram não configurado"
    if retry_id and sent:
        db.mark_alert_sent(retry_id, msg)
    elif not retry_id:
        db.record_alert(o["key"], o["final_price"], tier, sent, err, msg)
    result["alerts"] += 1 if sent else 0
    result["alerts_pending"] += 0 if sent else 1


# ------------------------------------------------------------------ ciclo
def run_source(name: str, db: DB, fetcher: Fetcher, result: dict) -> None:
    mod = SOURCES[name]
    t0 = time.monotonic()
    interval = source_interval(name)
    try:
        raws = mod.collect(fetcher, db)
    except (BlockedError, RobotsDisallowed, Exception) as ex:  # noqa: B014 — registra qualquer falha
        msg = f"{type(ex).__name__}: {ex}"
        log.warning("fonte %s falhou: %s", name, msg)
        db.record_source(name, mod.LABEL, False, msg[:300], 0, 0, time.monotonic() - t0, interval)
        result["errors"].append(f"{name}: {msg[:120]}")
        return
    seen, accepted, rejected = set(), [], {}
    for raw in raws:
        offer, why = build_offer(raw, db)
        if offer is None:
            rejected[why] = rejected.get(why, 0) + 1
            continue
        if offer["key"] in seen:
            continue
        seen.add(offer["key"])
        db.upsert_offer(offer)
        accepted.append(offer)
    db.mark_missing(name, seen)
    # alertas em ordem de ranking (melhor primeiro)
    for o in sorted(accepted, key=rank_key):
        maybe_alert(o, db, result)
    db.record_source(name, mod.LABEL, True, None, len(raws), len(accepted), time.monotonic() - t0, interval)
    db.commit()
    log.info("%s: %d anúncios, %d consoles válidos, rejeitados=%s", name, len(raws), len(accepted), rejected)
    result["sources"][name] = {"raw": len(raws), "accepted": len(accepted), "rejected": rejected}


def rank_key(o) -> tuple:
    """Ranking: preço final ajustado pelo risco (loja/vendedor/garantia), depois frete conhecido."""
    penalty = {"Alta": 0.0, "Média": 0.05, "Baixa": 0.15}[o["reliability"]]
    unknown_ship = 0 if o["shipping"] is not None else 1
    return (round(o["final_price"] * (1 + penalty), 2), unknown_ship, o["final_price"])


def run(force: bool = False, only: list[str] | None = None) -> dict:
    db = DB()
    fetcher = Fetcher()
    result = {"alerts": 0, "alerts_pending": 0, "needs_review": 0, "errors": [], "sources": {}, "ran": []}
    # descoberta de novos produtos no Zoom (1x por dia)
    if source_enabled("zoom") and (not only or "zoom" in only) and (
            force or db.source_due("zoom_discovery", config.INTERVAL_DISCOVERY_MIN)):
        t0 = time.monotonic()
        try:
            paths = zoom.discover(fetcher, db)
            db.record_source("zoom_discovery", "Zoom — descoberta de produtos", True, None, len(paths), len(paths),
                             time.monotonic() - t0, config.INTERVAL_DISCOVERY_MIN)
        except Exception as ex:
            db.record_source("zoom_discovery", "Zoom — descoberta de produtos", False, str(ex)[:300], 0, 0,
                             time.monotonic() - t0, config.INTERVAL_DISCOVERY_MIN)
            result["errors"].append(f"zoom_discovery: {ex}")
        db.commit()
    for name in SOURCES:
        if only and name not in only:
            continue
        if not source_enabled(name):
            continue
        if force or db.source_due(name, source_interval(name)):
            result["ran"].append(name)
            run_source(name, db, fetcher, result)
    db.set_meta("last_cycle", iso(now()))
    db.set_meta("last_cycle_requests", fetcher.requests_made)
    daily_report(db, result)
    db.commit()
    from .dashboard import build
    build(db)
    if config.PERSIST_SQL_DUMP:
        db.dump_sql()
    result["requests"] = fetcher.requests_made
    return result


# ------------------------------------------------------------------ relatório diário
def best_by_group(db: DB, max_price: float | None = None):
    rows = db.q("SELECT * FROM offers WHERE available=1 AND status!='indisponível' "
                "AND reliability IN ('Alta','Média')")
    best = {}
    for r in rows:
        g = VARIANTS[r["variant"]][2]
        if max_price and r["final_price"] > max_price:
            continue
        if g not in best or rank_key(r) < rank_key(best[g]):
            best[g] = r
    return best


def daily_report(db: DB, result: dict, force: bool = False) -> str | None:
    t = now()
    if not force:
        if not config.DAILY_REPORT or t.hour < config.DAILY_REPORT_HOUR:
            return None
        if db.get_meta("daily_report_date") == t.date().isoformat():
            return None
    best = best_by_group(db)
    lines = [f"📊 <b>Análise diária — {t.strftime('%d/%m/%Y')}</b>", ""]
    for g, label in SUMMARY_GROUPS.items():
        r = best.get(g)
        if r:
            low = lowest_ever(db, r["variant"])
            ok = "✅" if r["final_price"] <= config.MAX_PRICE else "⏳"
            lines.append(f"{ok} <b>{label}</b>: R$ {fmt(r['final_price'])} — {html.escape(r['store'])}"
                         f" (mín. histórico R$ {fmt(low)})")
        else:
            lines.append(f"▫️ <b>{label}</b>: sem oferta confiável disponível")
    since = iso(t - timedelta(days=1))
    n_alerts = db.one("SELECT COUNT(*) c FROM alerts WHERE ts>=? AND sent=1", (since,))["c"]
    lines += ["", f"Alertas enviados nas últimas 24h: {n_alerts}",
              f"Orçamento: até R$ {fmt(config.MAX_PRICE)}"]
    errs = db.q("SELECT source, error FROM source_status WHERE ok=0")
    if errs:
        lines.append("⚠️ Fontes com erro: " + ", ".join(r["source"] for r in errs))
    text = "\n".join(lines)
    if telegram.configured():
        try:
            telegram.send(text)
            db.set_meta("telegram_last_ok", iso(now()))
            db.set_meta("daily_report_date", t.date().isoformat())
        except telegram.TelegramError as ex:
            db.set_meta("telegram_last_error", f"{iso(now())} {ex}")
    else:
        db.set_meta("daily_report_date", t.date().isoformat())
    return text
