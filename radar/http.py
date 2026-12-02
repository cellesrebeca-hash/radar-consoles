"""Cliente HTTP educado: respeita robots.txt, limita a taxa por host, não contorna bloqueios."""
from __future__ import annotations

import gzip
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass

from . import config


class FetchError(Exception):
    pass


class BlockedError(FetchError):
    """O site recusou o acesso automatizado (403/429/CAPTCHA). Não tentamos contornar."""


class RobotsDisallowed(FetchError):
    pass


@dataclass
class Response:
    status: int
    text: str
    headers: dict

    def json(self):
        return json.loads(self.text)


class Robots:
    """Interpretação de robots.txt com curingas (* e $) e regra do caminho mais longo (padrão Google)."""

    def __init__(self, text: str | None, agent: str):
        self.rules: list[tuple[bool, str]] = []
        if not text:
            return
        groups: dict[str, list[tuple[bool, str]]] = {}
        current: list[str] = []
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            field, value = (p.strip() for p in line.split(":", 1))
            field = field.lower()
            if field == "user-agent":
                if not last_was_agent:
                    current = []
                current.append(value.lower())
                groups.setdefault(value.lower(), [])
                last_was_agent = True
            elif field in ("allow", "disallow"):
                last_was_agent = False
                for ua in current:
                    if value or field == "allow":
                        groups[ua].append((field == "allow", value))
            else:
                last_was_agent = False
        token = agent.split("/")[0].lower()
        chosen = None
        for ua in groups:
            if ua != "*" and ua in token:
                chosen = groups[ua]
        self.rules = chosen if chosen is not None else groups.get("*", [])

    @staticmethod
    def _to_regex(pattern: str) -> re.Pattern:
        anchored = pattern.endswith("$")
        if anchored:
            pattern = pattern[:-1]
        rx = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
        return re.compile("^" + rx + ("$" if anchored else ""))

    def allowed(self, path: str) -> bool:
        best_len, best_allow = -1, True
        for allow, pattern in self.rules:
            if not pattern:
                continue
            if self._to_regex(pattern).match(path):
                if len(pattern) > best_len or (len(pattern) == best_len and allow):
                    best_len, best_allow = len(pattern), allow
        return best_allow


class Fetcher:
    def __init__(self):
        self._robots: dict[str, Robots] = {}
        self._last_hit: dict[str, float] = {}
        self.requests_made = 0

    def _host_robots(self, scheme: str, host: str) -> Robots:
        if host not in self._robots:
            text = None
            try:
                r = self._raw_get(f"{scheme}://{host}/robots.txt", check_robots=False)
                text = r.text if r.status == 200 else None
            except FetchError:
                text = None  # robots.txt inexistente/inacessível => sem restrições declaradas
            self._robots[host] = Robots(text, config.USER_AGENT)
        return self._robots[host]

    def _throttle(self, host: str) -> None:
        wait = config.MIN_DELAY_PER_HOST - (time.monotonic() - self._last_hit.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self._last_hit[host] = time.monotonic()

    def _raw_get(self, url: str, headers: dict | None = None, check_robots: bool = True,
                 data: bytes | None = None) -> Response:
        parts = urllib.parse.urlsplit(url)
        if check_robots:
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            if not self._host_robots(parts.scheme, parts.netloc).allowed(path or "/"):
                raise RobotsDisallowed(f"robots.txt não permite {url}")
        self._throttle(parts.netloc)
        h = {
            "User-Agent": config.USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9",
            "Accept-Encoding": "gzip, deflate",
        }
        h.update(headers or {})
        req = urllib.request.Request(url, headers=h, data=data)
        self.requests_made += 1
        try:
            with urllib.request.urlopen(req, timeout=config.HTTP_TIMEOUT) as resp:
                body = resp.read()
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                if enc == "gzip":
                    body = gzip.decompress(body)
                elif enc == "deflate":
                    body = zlib.decompress(body)
                charset = resp.headers.get_content_charset() or "utf-8"
                return Response(resp.status, body.decode(charset, "replace"), dict(resp.headers))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                raise BlockedError(f"HTTP {e.code} em {parts.netloc}") from None
            if not check_robots:
                return Response(e.code, "", {})
            raise FetchError(f"HTTP {e.code} em {url}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise FetchError(f"Falha de rede em {parts.netloc}: {e}") from None

    def get(self, url: str, headers: dict | None = None, retries: int = 2,
            official_api: bool = False) -> Response:
        """official_api=True: API oficial autenticada (regida pelos termos do programa de
        desenvolvedores, não pelo robots.txt, que se destina a rastreadores)."""
        for attempt in range(retries + 1):
            try:
                r = self._raw_get(url, headers, check_robots=not official_api)
                if "captcha" in r.text[:5000].lower() and "<html" in r.text[:500].lower():
                    raise BlockedError(f"CAPTCHA em {urllib.parse.urlsplit(url).netloc} (não contornamos)")
                return r
            except (BlockedError, RobotsDisallowed):
                raise
            except FetchError:
                if attempt == retries:
                    raise
                time.sleep(5 * (attempt + 1))
        raise FetchError("inalcançável")

    def post_form(self, url: str, fields: dict) -> Response:
        data = urllib.parse.urlencode(fields).encode()
        return self._raw_get(url, {"Content-Type": "application/x-www-form-urlencoded",
                                   "Accept": "application/json"}, check_robots=False, data=data)
