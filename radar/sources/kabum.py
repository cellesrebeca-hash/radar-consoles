"""KaBuM! — API pública de catálogo usada pelo próprio site (JSON, sem login)."""
from __future__ import annotations

from ..http import Fetcher

NAME = "kabum"
LABEL = "KaBuM! (API do catálogo)"
PRIORITY = "priority"
API = "https://servicespub.prod.api.aws.grupokabum.com.br/catalog/v2"
QUERIES = [
    "search?query=console%20xbox%20series%20s&page_number=1&page_size=100",
    "search?query=xbox%20series%20s&page_number=1&page_size=100",
    "products-by-category/gamer/playstation/consoles-playstation/playstation-5?page_number=1&page_size=100",
    "products-by-category/gamer/xbox/consoles-xbox?page_number=1&page_size=100",
]


def _offer(item: dict) -> dict:
    a = item["attributes"]
    pid = item["id"]
    price_card = float(a.get("price") or 0) or None
    price_pix = float(a.get("price_with_discount") or 0) or price_card
    offer = a.get("offer") or {}
    note = None
    if offer.get("price_with_discount") or offer.get("price"):
        # Oferta relâmpago ativa: preços promocionais valem enquanto durar o estoque da oferta.
        price_card = float(offer.get("price") or price_card)
        price_pix = float(offer.get("price_with_discount") or offer.get("price") or price_pix)
        note = f"oferta relâmpago \"{offer.get('name', '')}\""
    mkt = a.get("marketplace") or {}
    if a.get("is_marketplace"):
        seller = mkt.get("seller_name") or "terceiro"
        seller_type = "marketplace"
    else:
        seller, seller_type = "KaBuM!", "loja"
    free = a.get("has_free_shipping")
    old = float(a.get("old_price") or 0) or None
    flags = [note] if note else []
    if a.get("is_openbox"):
        flags.append("OPEN BOX")
    if a.get("is_pre_order"):
        flags.append("pré-venda")
    return {
        "source": NAME,
        "store": "KaBuM!",
        "seller": seller,
        "seller_type": seller_type,
        "external_id": str(pid),
        "title": a.get("title", ""),
        "url": f"https://www.kabum.com.br/produto/{pid}/{a.get('product_link', '')}",
        "price_cash": price_pix,
        "price_card": price_card,
        "installments": a.get("max_installment"),
        "shipping": 0.0 if free else None,
        "shipping_note": "frete grátis" if free else "frete depende do CEP (não informado pela API)",
        "coupon": None,
        "warranty": a.get("warranty"),
        "available": bool(a.get("available")) and not a.get("is_pre_order"),
        "list_price": old if old and old > (price_card or 0) else None,
        "verification": "preço confirmado na API oficial do catálogo da loja",
        "flags": flags,
        "is_openbox": bool(a.get("is_openbox")),
    }


def collect(fetcher: Fetcher, db=None) -> list[dict]:
    seen: dict[str, dict] = {}
    for q in QUERIES:
        data = fetcher.get(f"{API}/{q}", headers={"Accept": "application/json"}).json()
        for item in data.get("data", []):
            if item.get("type") == "product" and str(item.get("id")) not in seen:
                seen[str(item["id"])] = _offer(item)
    return list(seen.values())
