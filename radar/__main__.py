"""Uso:
  python -m radar run [--force] [--only kabum,zoom]   executa um ciclo (só as fontes "vencidas")
  python -m radar loop                               roda para sempre (VPS/PC), verificando a cada 5 min
  python -m radar telegram-setup                     mostra o bot e os chat IDs que falaram com ele
  python -m radar telegram-test                      envia uma mensagem de teste
  python -m radar test-alert                         envia um alerta de exemplo (marcado como TESTE)
  python -m radar report                             envia a análise diária agora
  python -m radar dashboard                          regenera o painel
  python -m radar status                             mostra o resumo no terminal
"""
from __future__ import annotations

import argparse
import logging
import sys
import time

from . import config, engine, telegram
from .db import DB


def _print_result(r: dict) -> None:
    print(f"Fontes executadas: {', '.join(r['ran']) or 'nenhuma (nenhuma vencida)'}")
    for name, s in r["sources"].items():
        print(f"  {name}: {s['raw']} anúncios lidos, {s['accepted']} consoles válidos; rejeitados: {s['rejected']}")
    print(f"Alertas enviados: {r['alerts']} | alertas não enviados: {r['alerts_pending']} | "
          f"precisam de verificação: {r['needs_review']} | requisições HTTP: {r.get('requests')}")
    for e in r["errors"]:
        print(f"  ERRO {e}")


def cmd_status() -> None:
    db = DB()
    best = engine.best_by_group(db)
    from .classify import SUMMARY_GROUPS
    print(f"Orçamento: R$ {engine.fmt(config.MAX_PRICE)}  | último ciclo: {db.get_meta('last_cycle')}")
    for g, label in SUMMARY_GROUPS.items():
        r = best.get(g)
        if r:
            flag = "DENTRO" if r["final_price"] <= config.MAX_PRICE else "acima"
            print(f"  {label:24} R$ {engine.fmt(r['final_price']):>10}  {r['store']:16} [{flag}] {r['url']}")
        else:
            print(f"  {label:24} sem oferta confiável disponível")
    for s in db.q("SELECT * FROM source_status ORDER BY source"):
        print(f"  fonte {s['source']:16} {'ok ' if s['ok'] else 'ERRO'} {s['last_run']}  {s['error'] or ''}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="radar", description="Monitor de preços de Xbox Series S e PS5")
    p.add_argument("cmd", choices=["run", "loop", "telegram-setup", "telegram-test", "test-alert",
                                   "report", "dashboard", "status"])
    p.add_argument("--force", action="store_true", help="ignora os intervalos e consulta tudo agora")
    p.add_argument("--only", help="lista de fontes separadas por vírgula")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    only = a.only.split(",") if a.only else None

    if a.cmd == "run":
        _print_result(engine.run(force=a.force, only=only))
    elif a.cmd == "loop":
        print(f"Monitorando. Tick a cada {config.LOOP_TICK_MIN} min (Ctrl+C para parar).")
        while True:
            try:
                _print_result(engine.run(only=only))
            except Exception as ex:  # nunca parar o monitoramento por causa de um erro pontual
                logging.exception("ciclo falhou: %s", ex)
            time.sleep(config.LOOP_TICK_MIN * 60)
    elif a.cmd == "telegram-setup":
        info = telegram.bot_info()
        print(f"Bot OK: @{info.get('username')} ({info.get('first_name')})")
        chats = telegram.find_chat_ids()
        if not chats:
            print("Nenhuma conversa encontrada. Abra o bot no Telegram, toque em Iniciar e mande 'oi'; "
                  "depois rode este comando de novo.")
        for cid, name in chats:
            print(f"  TELEGRAM_CHAT_ID={cid}   ({name})")
    elif a.cmd == "telegram-test":
        telegram.send("✅ Radar de Consoles: teste de notificação. Se você está lendo isto, os alertas funcionam.")
        db = DB()
        db.set_meta("telegram_last_ok", engine.iso(engine.now()))
        db.commit()
        print("Mensagem de teste enviada.")
    elif a.cmd == "test-alert":
        sample = {"key": "teste", "source": "kabum", "store": "Loja Exemplo", "seller": "Loja Exemplo",
                  "title": "TESTE — Console Xbox Series S 512GB (exemplo fictício, ignore)", "url": "https://example.com",
                  "variant": "xss_512", "storage": "512 GB", "has_disc": 0, "is_bundle": 0, "price_cash": 1999.0,
                  "price_card": 2199.0, "installments": "10x de R$ 219,90", "shipping": 0.0,
                  "shipping_note": "frete grátis", "final_price": 1999.0, "coupon": None,
                  "reliability": "Alta", "reliability_notes": "exemplo", "verification": "TESTE",
                  "flags": "[]"}
        an = {"previous": 2499.0, "discount": 20.0, "fake": False, "suspicious": False,
              "variant_median": 2400.0, "warnings": []}
        msg = "🧪 <b>MENSAGEM DE TESTE — NÃO É UMA OFERTA REAL</b>\n\n" + engine.format_alert(sample, an, "EXCELENTE", 2100.0)
        telegram.send(msg)
        print("Alerta de teste enviado.")
    elif a.cmd == "report":
        db = DB()
        text = engine.daily_report(db, {}, force=True)
        db.commit()
        print(text)
    elif a.cmd == "dashboard":
        from .dashboard import build
        build(DB())
        print(f"Painel gerado em {config.DASHBOARD_PATH}")
    elif a.cmd == "status":
        cmd_status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
