"""Cadastro de lojas confiáveis e cálculo de confiabilidade (regras fixas, sem IA)."""
from __future__ import annotations

from .classify import normalize

# nome normalizado (prefixo) -> (nome exibido, domínio oficial, confiabilidade base, prioridade)
TRUSTED_STORES = {
    "amazon": ("Amazon", "amazon.com.br", "Alta", "máxima"),
    "mercado livre": ("Mercado Livre", "mercadolivre.com.br", "Média", "máxima"),
    "kabum": ("KaBuM!", "kabum.com.br", "Alta", "máxima"),
    "magazine luiza": ("Magazine Luiza", "magazineluiza.com.br", "Alta", "máxima"),
    "magalu": ("Magazine Luiza", "magazineluiza.com.br", "Alta", "máxima"),
    "casas bahia": ("Casas Bahia", "casasbahia.com.br", "Alta", "máxima"),
    "ponto": ("Ponto", "pontofrio.com.br", "Alta", "máxima"),
    "pontofrio": ("Ponto", "pontofrio.com.br", "Alta", "máxima"),
    "fast shop": ("Fast Shop", "fastshop.com.br", "Alta", "máxima"),
    "fastshop": ("Fast Shop", "fastshop.com.br", "Alta", "máxima"),
    "carrefour": ("Carrefour", "carrefour.com.br", "Alta", "máxima"),
    "playstation": ("PlayStation Store oficial", "playstation.com", "Alta", "máxima"),
    "sony": ("Sony (loja oficial)", "sony.com.br", "Alta", "máxima"),
    "microsoft": ("Microsoft Store", "microsoft.com", "Alta", "máxima"),
    "xbox": ("Microsoft Store", "xbox.com", "Alta", "máxima"),
    "pichau": ("Pichau", "pichau.com.br", "Alta", "secundária"),
    "terabyte": ("TerabyteShop", "terabyteshop.com.br", "Alta", "secundária"),
    "gk infostore": ("GK InfoStore", "gkinfostore.com.br", "Média", "secundária"),
    "havan": ("Havan", "havan.com.br", "Alta", "secundária"),
    "bemol": ("Bemol", "bemol.com.br", "Alta", "secundária"),
    "shopee": ("Shopee", "shopee.com.br", "Média", "secundária"),
    "americanas": ("Americanas", "americanas.com.br", "Média", "outras"),
    "extra": ("Extra", "extra.com.br", "Alta", "outras"),
    "girafa": ("Girafa", "girafa.com.br", "Média", "outras"),
    "webcontinental": ("Webcontinental", "webcontinental.com.br", "Média", "outras"),
    "submarino": ("Submarino", "submarino.com.br", "Média", "outras"),
}

RANK = {"Alta": 0, "Média": 1, "Baixa": 2}
LEVELS = ["Alta", "Média", "Baixa"]


def lookup(store_name: str):
    n = normalize(store_name)
    for key, info in TRUSTED_STORES.items():
        if n == key or n.startswith(key + " ") or n.startswith(key + ".") or n.replace("!", "") == key:
            return info
    return None


def display_name(store_name: str) -> str:
    info = lookup(store_name)
    return info[0] if info else store_name


def downgrade(level: str, steps: int = 1) -> str:
    return LEVELS[min(LEVELS.index(level) + steps, 2)]


def assess(store: str, seller: str | None, seller_type: str, warranty: str | None,
           imported: bool, extra_flags: list[str] | None = None,
           seller_excellent: bool = False) -> tuple[str, list[str]]:
    """Retorna (Alta|Média|Baixa, observações).

    seller_type: 'loja' (vendido e entregue pela própria loja), 'loja_oficial' (loja oficial da marca
    no marketplace), 'marketplace' (terceiro), 'desconhecido' (comparador não informa).
    """
    notes: list[str] = []
    info = lookup(store)
    if info is None:
        return "Baixa", ["loja fora da lista de lojas verificadas — confirme reputação (Reclame Aqui) antes de comprar"]
    level = info[2]
    if seller_type == "loja":
        notes.append(f"vendido e entregue por {info[0]}")
    elif seller_type == "loja_oficial":
        notes.append(f"loja oficial no {info[0]}: {seller}")
    elif seller_type == "marketplace":
        seller_info = lookup(seller or "")
        if seller_info and seller_info[2] == "Alta":
            notes.append(f"vendedor parceiro reconhecido: {seller}")
        elif seller_excellent:
            notes.append(f"vendedor terceiro com reputação excelente: {seller}")
        else:
            notes.append(f"vendido por terceiro ({seller or 'não informado'}), não pela {info[0]}")
            level = downgrade(level)
    else:
        notes.append("vendedor não informado pela fonte — confira na página se é vendido pela própria loja")
    if warranty and "sem garantia" in normalize(warranty) and seller_type == "marketplace":
        notes.append("anúncio sem garantia informada")
        level = downgrade(level)
    if imported:
        notes.append("possível produto importado — verifique garantia nacional")
        level = downgrade(level)
    for f in extra_flags or []:
        notes.append(f)
    return level, notes
