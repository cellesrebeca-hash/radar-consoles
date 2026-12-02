"""Identificação determinística (sem IA) da versão do console a partir do título do anúncio."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# id da versão -> (família, rótulo, grupo do resumo)
VARIANTS = {
    "xss_512": ("Xbox Series S", "Xbox Series S 512 GB (branco)", "xss_512"),
    "xss_1tb": ("Xbox Series S", "Xbox Series S 1 TB (preto / Carbon Black)", "xss_1tb"),
    "xss_other": ("Xbox Series S", "Xbox Series S (outra edição)", "xss_512"),
    "ps5_slim_disc": ("PlayStation 5", "PS5 Slim com leitor de disco", "ps5_disc"),
    "ps5_slim_digital": ("PlayStation 5", "PS5 Slim Digital Edition", "ps5_digital"),
    "ps5_std_disc": ("PlayStation 5", "PS5 825 GB com leitor (modelo original/padrão)", "ps5_disc"),
    "ps5_std_digital": ("PlayStation 5", "PS5 Digital 825 GB (anúncio não diz se é Slim ou original)", "ps5_digital"),
    "ps5_pro": ("PlayStation 5", "PS5 Pro", "ps5_pro"),
}

SUMMARY_GROUPS = {
    "xss_512": "Xbox Series S 512 GB",
    "xss_1tb": "Xbox Series S 1 TB",
    "ps5_disc": "PS5 com leitor",
    "ps5_digital": "PS5 Digital",
    "ps5_pro": "PS5 Pro",
}

_ACCESSORY_START = re.compile(
    r"^(kit\s+)?(controle|joystick|gamepad|jogo|game\b|capa|case|bolsa|suporte|base|dock|carregador|"
    r"headset|fone|cabo|ssd|hd\b|hd externo|cartao|gift|skin|adesivo|pelicula|cooler|ventoinha|"
    r"ventilador|volante|camera|bateria|grip|tampa|faceplate|cover|protetor|assinatura|game pass|"
    r"pulse|dualsense|leitor de disco|unidade de disco|drive|memoria|placa|fonte|pecas?|carcaca|"
    r"estacao|organizador|kit de|mini|chaveiro|miniatura|caneca|camiseta|poster|livro)",
)
_ACCESSORY_ANY = re.compile(
    r"(playstation portal|ps portal|reprodutor remoto|para console|p/ console|"
    r"\bpara (ps5|playstation|xbox)|gift card|cartao presente|codigo digital|dlc|moedas|"
    r"carcaca|so a caixa|somente a caixa|caixa vazia|apenas a caixa|replica|miniatura)"
)
_USED = re.compile(
    r"(usad[oa]|seminov[oa]|semi-nov[oa]|semi nov[oa]|recondicionad[oa]|refurbished|renewed|"
    r"vitrine|mostruario|open ?box|sem caixa|com defeito|defeito|retirada de pecas|para pecas|"
    r"leia a descricao|bloqueado|desbloqueado|destravado|modificado|ex-?demo|reembalado|"
    r"de segunda mao|\bnao liga\b|\bgrade [abc]\b)"
)
_IMPORTED = re.compile(
    r"(importad[oa]|americano|versao (us|americana|internacional)|\bus version|\busa\b|japones|japan|"
    r"europeu|\beu version|\buae\b|international|internacional|\bversion\b|110v only|nao e bivolt)"
)
_BUNDLE = re.compile(
    r"(bundle|\+\s*(\d+\s*)?(jogos?|games?)\b|com (\d+ )?jogos?\b|acompanha jogo|\bcombo\b|\bkit\b|"
    r"astro bot|gran turismo|ea sports|\bfc ?2\d\b|borderlands|wolverine|battlefield|returnal|ratchet|"
    r"call of duty|fortnite|spider-?man|god of war|forza|minecraft|diablo|hogwarts|ghost of)"
)


@dataclass
class Classification:
    variant: str | None
    storage: str | None = None
    has_disc: bool | None = None
    is_bundle: bool = False
    imported: bool = False
    reject_reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.variant is not None

    @property
    def family(self) -> str:
        return VARIANTS[self.variant][0] if self.variant else ""

    @property
    def label(self) -> str:
        return VARIANTS[self.variant][1] if self.variant else ""

    @property
    def group(self) -> str:
        return VARIANTS[self.variant][2] if self.variant else ""


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().replace("–", "-").replace("—", "-")
    text = re.sub(r"[®™©]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _storage(t: str) -> str | None:
    m = re.findall(r"(\d+(?:[.,]\d+)?)\s?(tb|gb)\b", t)
    candidates = []
    for num, unit in m:
        n = float(num.replace(",", "."))
        gb = n * 1000 if unit == "tb" else n
        if 400 <= gb <= 2100:  # ignora "10 GB GDDR6", "32 GB" etc.
            candidates.append(gb)
    if not candidates:
        return None
    gb = max(candidates)
    return f"{gb / 1000:g} TB" if gb >= 1000 else f"{gb:g} GB"


def classify(title: str) -> Classification:
    t = normalize(title)
    rej = lambda why: Classification(None, reject_reason=why)  # noqa: E731

    if _USED.search(t):
        return rej("usado/recondicionado/suspeito")
    if _ACCESSORY_START.search(t) or _ACCESSORY_ANY.search(t):
        return rej("acessório/jogo/não é console")

    is_bundle = bool(_BUNDLE.search(t))
    imported = bool(_IMPORTED.search(t))
    storage = _storage(t)

    # Sinal positivo de que o anúncio é do console (e não de um jogo "... PS5")
    console_signal = ("console" in t or storage is not None or "slim" in t
                      or re.search(r"(digital edition|edicao digital|\bpro\b)", t)
                      or re.match(r"^(sony |microsoft )?(playstation\s?5|ps\s?5|xbox series s)\b", t))
    if not console_signal:
        return rej("sem indicação de que é o console (provável jogo/acessório)")

    # ---------- Xbox ----------
    if "xbox" in t:
        has_s = re.search(r"series\s?s\b", t) is not None
        has_x = re.search(r"series\s?x\b", t) is not None or "series x/s" in t
        if has_x and has_s:
            return rej("ambíguo: Series X e S no mesmo título")
        if has_x:
            return rej("Xbox Series X (fora do escopo)")
        if not has_s:
            return rej("Xbox que não é Series S (One/360/Ally)")
        if "ally" in t:
            return rej("ROG Xbox Ally (não é Series S)")
        if storage == "512 GB":
            variant = "xss_512"
        elif storage == "1 TB" or "carbon" in t or "preto" in t or "black" in t:
            variant, storage = "xss_1tb", "1 TB"
        elif storage is None:
            variant, storage = "xss_512", "512 GB"  # modelo padrão (branco)
        else:
            variant = "xss_other"
        return Classification(variant, storage, has_disc=False, is_bundle=is_bundle, imported=imported)

    # ---------- PlayStation ----------
    is_ps5 = re.search(r"(playstation\s?5|\bps\s?5\b|playstation 5)", t) is not None
    if not is_ps5:
        if re.search(r"(playstation\s?[1-4]\b|\bps[1-4]\b|ps vita|playstation classic)", t):
            return rej("PlayStation de outra geração")
        return rej("não identificado como Xbox Series S ou PS5")
    if re.search(r"(playstation\s?4|\bps4\b)", t) and "ps4/ps5" not in t:
        return rej("PS4")
    if re.search(r"\bpro\b", t):
        return Classification("ps5_pro", storage or "2 TB", has_disc=False, is_bundle=is_bundle,
                              imported=imported)
    digital = re.search(r"(digital|sem leitor|sem disco|sem unidade)", t) is not None
    slim = "slim" in t or storage == "1 TB"
    if not slim and storage is None:
        # título sem modelo nem armazenamento: assume Slim (único vendido novo hoje), sinalizado
        slim = True
    if slim:
        variant = "ps5_slim_digital" if digital else "ps5_slim_disc"
        storage = storage or "1 TB"
    else:
        variant = "ps5_std_digital" if digital else "ps5_std_disc"
        storage = storage or "825 GB"
    return Classification(variant, storage, has_disc=not digital, is_bundle=is_bundle, imported=imported)


def tier_for(price: float | None, tiers) -> str | None:
    if price is None:
        return None
    for limit, label in tiers:
        if price <= limit:
            return label
    return None
