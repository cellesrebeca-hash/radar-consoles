"""Mercado Livre — API oficial (developers.mercadolivre.com.br).

Desde 2025 a busca exige token de aplicativo. Requer ML_CLIENT_ID e ML_CLIENT_SECRET (gratuitos).
Se o Mercado Livre recusar a busca para o seu app, a fonte fica marcada com erro no painel e o
restante do sistema continua normalmente.
"""
from __future__ import annotations

import time
import urllib.parse

from .. import config
from ..http import Fetcher

NAME = "mercadolivre"
LABEL = "Mercado Livre (API oficial)"
PRIORITY = "priority"
API = "https://api.mercadolibre.com"
QUERIES = ["xbox series s console", "playstation 5 console", "ps5 slim console", "ps5 pro console"]

_token: dict = {}


def enabled() -> bool:
    return bool(config.ML_CLIENT_ID and config.ML_CLIENT_SECRET)


def _get_token(fetcher: Fetcher) -> str:
    if _token.get("exp", 0) > time.time() + 60:
        return _token["value"]
    r = fetcher.post_form(f"{API}/oauth/token", {
        "grant_type": "client_credentials",
        "client_id": config.ML_CLIENT_ID,
        "client_secret": config.ML_CLIENT_SECRET,
    })
    data = r.json()
    if "access_token" not in data:
        raise RuntimeError(f"Mercado Livre não emitiu token: {data.get('message') or data}")
    _token.update(value=data["access_token"], exp=time.time() + int(data.get("expires_in", 21600)))
    return _token["value"]


def _seller_info(fetcher: Fetcher, headers: dict, seller_id, cache: dict) -> dict:
    if seller_id not in cache:
        try:
            cache[seller_id] = fetcher.get(f"{API}/users/{seller_id}", headers=headers, official_api=True).json()
        except Exception:
            cache[seller_id] = {}
    return cache[seller_id]


def collect(fetcher: Fetcher, db=None) -> list[dict]:
    headers = {"Authorization": f"Bearer {_get_token(fetcher)}", "Accept": "application/json"}
    out: dict[str, dict] = {}
    sellers: dict = {}
    for q in QUERIES:
        url = (f"{API}/sites/MLB/search?q={urllib.parse.quote(q)}&condition=new"
               f"&price=*-{int(config.MAX_PRICE * 1.6)}&limit=50")
        data = fetcher.get(url, headers=headers, official_api=True).json()
        for it in data.get("results", []):
            if it.get("id") in out or it.get("condition") != "new":
                continue
            seller = it.get("seller") or {}
            info = _seller_info(fetcher, headers, seller.get("id"), sellers) if seller.get("id") else {}
            rep = info.get("seller_reputation") or {}
            nickname = seller.get("nickname") or info.get("nickname") or "não informado"
            official = it.get("official_store_id") is not None
            power = rep.get("power_seller_status")  # platinum / gold / silver / None
            level = rep.get("level_id") or ""  # ex.: 5_green
            flags = [f"reputação: {power or 'sem MercadoLíder'} / {level or 'sem nível'}"]
            seller_type = "loja_oficial" if official else "marketplace"
            if not official and not (power in ("platinum", "gold") and level.startswith("5")):
                flags.append("vendedor sem reputação excelente")
            inst = it.get("installments") or {}
            shipping = it.get("shipping") or {}
            out[it["id"]] = {
                "source": NAME,
                "store": "Mercado Livre",
                "seller": nickname + (" (loja oficial)" if official else ""),
                "seller_type": seller_type,
                "seller_excellent": official or (power in ("platinum", "gold") and level.startswith("5")),
                "external_id": it["id"],
                "title": it.get("title", ""),
                "url": it.get("permalink"),
                "price_cash": float(it["price"]),
                "price_card": float(it["price"]),
                "installments": (f"{inst['quantity']}x de R$ {inst['amount']:.2f}"
                                 + (" sem juros" if inst.get("rate") == 0 else " com juros"))
                if inst.get("quantity") else None,
                "shipping": 0.0 if shipping.get("free_shipping") else None,
                "shipping_note": "frete grátis" if shipping.get("free_shipping") else "frete depende do CEP",
                "coupon": None,
                "warranty": None,
                "available": (it.get("available_quantity") or 1) > 0,
                "list_price": float(it["original_price"]) if it.get("original_price") else None,
                "verification": "preço confirmado na API oficial do Mercado Livre",
                "flags": flags,
            }
    return list(out.values())
