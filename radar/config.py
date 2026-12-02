"""Configuração central. Tudo pode ser alterado por variáveis de ambiente (ou arquivo .env)."""
from __future__ import annotations

import os
from datetime import timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Lê ROOT/.env (KEY=VALUE) sem sobrescrever variáveis já definidas no ambiente."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def env_str(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def env_float(name: str, default: float) -> float:
    try:
        return float(str(os.environ.get(name, default)).replace(",", "."))
    except ValueError:
        return default


def env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "sim", "yes", "on"}


# --- Orçamento e classificação -------------------------------------------------
MAX_PRICE = env_float("RADAR_MAX_PRICE", 3000.0)
# (limite superior inclusivo, rótulo)
TIERS = [
    (2000.0, "EXCELENTE"),
    (2300.0, "ÓTIMA"),
    (2600.0, "MUITO BOA"),
    (2800.0, "BOA"),
    (MAX_PRICE, "DENTRO DO ORÇAMENTO"),
]

# --- Frequência (minutos) -------------------------------------------------------
INTERVAL_PRIORITY_MIN = env_int("RADAR_INTERVAL_PRIORITY_MIN", 60)
INTERVAL_SECONDARY_MIN = env_int("RADAR_INTERVAL_SECONDARY_MIN", 120)
INTERVAL_DISCOVERY_MIN = env_int("RADAR_INTERVAL_DISCOVERY_MIN", 1440)
# Tolerância para o agendador (o cron do GitHub pode atrasar alguns minutos).
SCHEDULE_TOLERANCE_MIN = env_int("RADAR_SCHEDULE_TOLERANCE_MIN", 10)
LOOP_TICK_MIN = env_int("RADAR_LOOP_TICK_MIN", 5)

# --- Alertas ---------------------------------------------------------------------
TELEGRAM_BOT_TOKEN = env_str("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = env_str("TELEGRAM_CHAT_ID")
# Novo alerta da mesma oferta só se o preço cair pelo menos X% OU R$ Y desde o último alerta.
REALERT_DROP_PCT = env_float("RADAR_REALERT_DROP_PCT", 3.0)
REALERT_DROP_ABS = env_float("RADAR_REALERT_DROP_ABS", 50.0)
DAILY_REPORT = env_bool("RADAR_DAILY_REPORT", True)
DAILY_REPORT_HOUR = env_int("RADAR_DAILY_REPORT_HOUR", 9)  # horário de Brasília
# Oferta abaixo de X% da mediana confiável da mesma versão = suspeita ("bom demais").
SUSPICIOUS_RATIO = env_float("RADAR_SUSPICIOUS_RATIO", 0.55)

# --- Fontes -------------------------------------------------------------------------
ML_CLIENT_ID = env_str("ML_CLIENT_ID")
ML_CLIENT_SECRET = env_str("ML_CLIENT_SECRET")

USER_AGENT = env_str(
    "RADAR_USER_AGENT",
    "RadarConsoles/1.0 (monitor pessoal de precos; baixa frequencia; respeita robots.txt)",
)
HTTP_TIMEOUT = env_int("RADAR_HTTP_TIMEOUT", 30)
MIN_DELAY_PER_HOST = env_float("RADAR_MIN_DELAY_PER_HOST", 3.0)

# --- Armazenamento ----------------------------------------------------------------
DATA_DIR = Path(env_str("RADAR_DATA_DIR", str(ROOT / "data")))
DB_PATH = DATA_DIR / "radar.db"
SQL_DUMP_PATH = DATA_DIR / "radar.sql"
# No GitHub Actions o banco é salvo como texto SQL (versionável); numa VPS não é preciso.
PERSIST_SQL_DUMP = env_bool("RADAR_PERSIST_SQL_DUMP", False)
DASHBOARD_PATH = Path(env_str("RADAR_DASHBOARD_PATH", str(ROOT / "docs" / "index.html")))

BRT = timezone(timedelta(hours=-3), "BRT")  # Brasil sem horário de verão desde 2019
