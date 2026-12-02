import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from radar import config, engine
from radar.db import DB, iso, now


def offer(price, key="kabum:KaBuM!:1", variant="xss_512", reliability="Alta"):
    return {"key": key, "source": "kabum", "store": "KaBuM!", "seller": "KaBuM!", "seller_type": "loja",
            "external_id": key, "title": "Console Xbox Series S 512GB", "url": "https://www.kabum.com.br/produto/1",
            "variant": variant, "storage": "512 GB", "has_disc": 0, "is_bundle": 0, "price_cash": price,
            "price_card": price, "installments": None, "shipping": None, "shipping_note": "",
            "final_price": price, "coupon": None, "warranty": None, "reliability": reliability,
            "reliability_notes": "", "verification": "", "available": 1, "status": "ativa", "flags": "[]"}


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DB(Path(self.tmp.name) / "t.db")
        self.sent = []
        patches = [
            mock.patch.object(config, "MAX_PRICE", 3000.0),
            mock.patch("radar.telegram.configured", return_value=True),
            mock.patch("radar.telegram.send", side_effect=lambda m: self.sent.append(m)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.db.conn.close()
        self.tmp.cleanup()

    def push(self, price, **kw):
        o = offer(price, **kw)
        self.db.upsert_offer(o)
        res = {"alerts": 0, "alerts_pending": 0, "needs_review": 0}
        engine.maybe_alert(o, self.db, res)
        return res

    def test_no_duplicate_and_realert_on_drop(self):
        self.assertEqual(self.push(2900)["alerts"], 1)
        self.assertEqual(self.push(2900)["alerts"], 0)   # mesma oferta, mesmo preço
        self.assertEqual(self.push(2880)["alerts"], 0)   # queda pequena (< R$50 e < 3%)
        self.assertEqual(self.push(2790)["alerts"], 1)   # queda significativa => novo alerta
        self.assertIn("CAIU", self.sent[-1])

    def test_above_budget_never_alerts(self):
        self.assertEqual(self.push(3000.01)["alerts"], 0)
        self.assertEqual(self.push(3329)["alerts"], 0)

    def test_low_reliability_goes_to_review(self):
        r = self.push(2500, reliability="Baixa")
        self.assertEqual((r["alerts"], r["needs_review"]), (0, 1))

    def test_suspicious_price(self):
        for i in range(5):  # mercado confiável em ~R$ 3.300
            self.push(3300, key=f"z:Amazon:{i}")
        r = self.push(1200, key="z:Amazon:golpe")
        self.assertEqual((r["alerts"], r["needs_review"]), (0, 1))

    def test_fake_discount(self):
        key = "kabum:KaBuM!:9"
        old = now() - timedelta(days=30)
        for d in range(5):  # preço normal há um mês: 2.800
            self.db.conn.execute("INSERT INTO price_history(offer_key,variant,store,ts,final_price,available) "
                                 "VALUES(?,?,?,?,?,1)", (key, "xss_512", "KaBuM!", iso(old + timedelta(days=d)), 2800))
        for d in range(3):  # inflado recentemente para 3.400
            self.db.conn.execute("INSERT INTO price_history(offer_key,variant,store,ts,final_price,available) "
                                 "VALUES(?,?,?,?,?,1)", (key, "xss_512", "KaBuM!", iso(now() - timedelta(days=5 - d)), 3400))
        r = self.push(2800, key=key)  # "promoção" de volta ao preço normal
        self.assertEqual((r["alerts"], r["needs_review"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
