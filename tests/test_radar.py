import unittest

from radar.classify import classify, tier_for
from radar.config import TIERS
from radar.http import Robots

CASES = {
    # título real/típico -> variante esperada (None = rejeitado)
    "Console digital de jogos Microsoft Xbox Series S 512 GB + 1 controle sem fio Xbox, branco – memória GDDR6 de 10 GB": "xss_512",
    "Console Xbox Series S 1TB Preto Carbon Black": "xss_1tb",
    "Xbox Series S 512GB": "xss_512",
    "Console Microsoft Xbox Series X 1TB Novo a Pronta Entrega": None,
    "Controle Xbox Series X/S e Xbox One Branco Original – Wireless Gamepad": None,
    "Microsoft XBOX One S 1TB Two-controller Black White Cor Branco": None,
    "XBOX 360 Slim Standard Preto": None,
    "Rog XBOX Ally X Console Portátil Tela 7\"": None,
    "Console Xbox Series S 512GB Usado em ótimo estado": None,
    "Console Xbox Series S Recondicionado": None,
    "Console Sony PlayStation 5, Com Leitor de Discos, SSD 1TB, Controle Sem Fio DualSense + 2 Jogos": "ps5_slim_disc",
    "Console PlayStation 5 Pro Sony, SSD 2TB, Com Controle Sem Fio DualSense, Branco - 10000465": "ps5_pro",
    "Playstation 5 Digital 825gb + Dualsense + Gran Turismo 7 E Astro Bot": "ps5_std_digital",
    "Console Sony Playstation 5 Standard 825gb E Leitor De Blue Ray": "ps5_std_disc",
    "Console PlayStation 5 Slim Edição Digital 1TB": "ps5_slim_digital",
    "PlayStation®5 Slim Disk + 2 Jogos": "ps5_slim_disc",
    "Playstation Portal Para Console Ps5 Reprodutor Remoto Tela 8' Fhd": None,
    "Controle Sem Fio Sony DualSense, PlayStation 5, Bluetooth, Branco": None,
    "Resident Evil Village Gold Edition Ps5": None,
    "Jogo Marvel's Spider-Man 2 PS5": None,
    "Leitor de Disco para PS5 Slim Sony": None,
    "Console Ps3 500 Gb + 2 Controle + Jogos": None,
    "Console PS5 Slim 1TB Open Box": None,
}


class TestClassify(unittest.TestCase):
    def test_cases(self):
        for title, expected in CASES.items():
            with self.subTest(title=title):
                self.assertEqual(classify(title).variant, expected, classify(title))

    def test_bundle_flag(self):
        self.assertTrue(classify("Console Playstation 5 1TB – Astro Bot E Gran Turismo 7").is_bundle)
        self.assertFalse(classify("Console Xbox Series S 512 GB + 1 controle sem fio").is_bundle)

    def test_storage(self):
        self.assertEqual(classify("Console Xbox Series S 1TB Preto").storage, "1 TB")
        self.assertEqual(classify("Console PlayStation 5 Pro 2TB").storage, "2 TB")

    def test_tiers(self):
        self.assertEqual(tier_for(1999, TIERS), "EXCELENTE")
        self.assertEqual(tier_for(2000, TIERS), "EXCELENTE")
        self.assertEqual(tier_for(2000.01, TIERS), "ÓTIMA")
        self.assertEqual(tier_for(2601, TIERS), "BOA")
        self.assertEqual(tier_for(3000, TIERS), "DENTRO DO ORÇAMENTO")
        self.assertIsNone(tier_for(3000.5, TIERS))


class TestRobots(unittest.TestCase):
    def test_zoom_rules(self):
        r = Robots("User-agent: *\nAllow: /*?_lc=\nDisallow: *?q=\nDisallow: /lead*\nDisallow: */loja\n",
                   "RadarConsoles/1.0")
        self.assertTrue(r.allowed("/console-de-video-game/console-xbox-series-s-microsoft"))
        self.assertTrue(r.allowed("/console-de-video-game?page=2"))
        self.assertFalse(r.allowed("/search?q=xbox"))
        self.assertFalse(r.allowed("/lead?oid=1"))
        self.assertTrue(r.allowed("/x?_lc=1"))


if __name__ == "__main__":
    unittest.main()
