"""Zoom (comparador da Mosaico/Buscapé) — páginas de produto com dados estruturados schema.org.

Cobre lojas que bloqueiam robôs diretamente (Amazon, Magalu, Casas Bahia, Ponto, Fast Shop,
Carrefour...). Só usamos caminhos permitidos pelo robots.txt (busca "?q=" é proibida, então
descobrimos os produtos pela página de categoria, que é permitida).
"""
from __future__ import annotations

import html
import json
import re

from ..classify import normalize
from ..http import BlockedError, Fetcher, RobotsDisallowed

# Lojas com coletor próprio — ignoradas no comparador para não duplicar ofertas.
DIRECT_STORES = {"kabum"}

NAME = "zoom"
LABEL = "Zoom (comparador: Amazon, Magalu, Casas Bahia, Ponto, Fast Shop, Carrefour...)"
PRIORITY = "priority"
BASE = "https://www.zoom.com.br"
CATEGORY = "/console-de-video-game"
MAX_CATEGORY_PAGES = 8

# Produtos conhecidos (ponto de partida; a descoberta diária acrescenta novos).
SEED_PATHS = [
    "/console-de-video-game/console-xbox-series-s-microsoft",
    "/console-de-video-game/console-playstation-5-sony",
    "/console-de-video-game/console-playstation-5-slim-1-tb-sony-4k",
    "/console-de-video-game/console-playstation-5-2-tb-sony-pro-4k",
]
_WANTED = re.compile(r"(xbox-series-s|series-s|playstation-5|ps5)")
_UNWANTED = re.compile(r"(series-x|playstation-4|ps4|portal|classic|controle|jogo|ally)")


def discover(fetcher: Fetcher, db) -> list[str]:
    found: set[str] = set(SEED_PATHS)
    for page in range(1, MAX_CATEGORY_PAGES + 1):
        url = BASE + CATEGORY + (f"?page={page}" if page > 1 else "")
        text = fetcher.get(url).text
        links = set(re.findall(r'href="(/console-de-video-game/[a-z0-9\-]+)', text))
        found.update(p for p in links if _WANTED.search(p) and not _UNWANTED.search(p)
                     and "/deumzoom/" not in p)
        if f"{CATEGORY}?page={page + 1}" not in text:
            break
    db.save_zoom_products(sorted(found))
    return sorted(found)


def _jsonld_products(text: str) -> list[dict]:
    out = []
    for block in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', text, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for node in data.get("@graph", [data]) if isinstance(data, dict) else []:
            if isinstance(node, dict) and node.get("@type") == "Product":
                out.append(node)
    return out


def parse_product_page(text: str, page_url: str) -> list[dict]:
    offers_out = []
    leads = {m.group(1): html.unescape(m.group(0)[6:-1])
             for m in re.finditer(r'href="/lead\?oid=(\d+)[^"]*"', text)}
    for prod in _jsonld_products(text):
        agg = prod.get("offers") or {}
        for o in agg.get("offers", []) if isinstance(agg, dict) else []:
            oid = str(o.get("id") or "")
            price = o.get("price")
            if not oid or price in (None, ""):
                continue
            avail = (o.get("availability") or agg.get("availability") or "InStock")
            store = o.get("offeredBy") or "desconhecida"
            if normalize(store).replace("!", "") in DIRECT_STORES:
                continue  # loja já consultada diretamente (dados mais completos): evita duplicata
            lead = leads.get(oid)
            offers_out.append({
                "source": NAME,
                "store": store,
                "seller": None,
                "seller_type": "desconhecido",
                "external_id": oid,
                "title": html.unescape(o.get("name") or prod.get("name") or ""),
                "url": BASE + lead if lead else page_url,
                "product_page": page_url,
                "price_cash": float(price),
                "price_card": None,
                "installments": None,
                "shipping": None,
                "shipping_note": "frete não informado pelo comparador (depende do CEP)",
                "coupon": None,
                "warranty": None,
                "available": "instock" in str(avail).lower(),
                "list_price": None,
                "verification": "preço à vista lido no comparador Zoom — confirme no site da loja",
                "flags": [],
            })
    return offers_out


def collect(fetcher: Fetcher, db) -> list[dict]:
    paths = db.zoom_products() or SEED_PATHS
    results: list[dict] = []
    errors = 0
    for path in paths:
        url = BASE + path
        try:
            results.extend(parse_product_page(fetcher.get(url).text, url))
        except (BlockedError, RobotsDisallowed):
            raise  # o site recusou: paramos em vez de insistir
        except Exception:  # um produto removido não deve derrubar a coleta inteira
            errors += 1
            if errors > max(3, len(paths) // 2):
                raise
    return results
