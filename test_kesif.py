"""python -m unittest test_kesif  — yardım ayrıştırıcısı ve komut kurma testleri."""
import unittest

import kesif
import panel

ARGPARSE = """usage: tarayici.py [-h] [-u USERNAME] [--all] [-t TIMEOUT] [-f {json,csv}] target

Kullanıcı adı tarayıcı

positional arguments:
  target                hedef alan adı

options:
  -h, --help            show this help message and exit
  -u USERNAME, --username USERNAME
                        Taranacak kullanıcı adı
  --all                 Tüm siteleri tara
  -t TIMEOUT, --timeout TIMEOUT
                        zaman aşımı
  -f {json,csv}, --format {json,csv}
                        çıktı biçimi
"""

GO_FLAG = """Usage of xtool:
  -c int
    \teşzamanlılık (default 10)
  -d string
    \thedef alan adı
  -silent
    \tsessiz mod
"""

PFLAG = """
INPUT:
 -d, --domain string            hedef alan adı
     --include-subdomains bool  alt alan adlarını dahil et

OUTPUT:
 -o, --output string             çıktı dosyası
 -s, --silent bool               sessiz
"""


class Ayristirici(unittest.TestCase):
    def ad(self, alanlar):
        return {a["ad"]: a for a in alanlar}

    def test_argparse(self):
        a = self.ad(kesif.yardim_coz(ARGPARSE))
        self.assertNotIn("--help", a)
        self.assertEqual(a["--username"]["tur"], "metin")
        self.assertEqual(a["--username"]["yardim"], "Taranacak kullanıcı adı")
        self.assertEqual(a["--all"]["tur"], "bayrak")
        self.assertEqual(a["--format"]["tur"], "secim")
        self.assertEqual(a["--format"]["secenekler"], ["json", "csv"])
        self.assertTrue(a["target"]["konumsal"])
        self.assertEqual(a["target"]["yardim"], "hedef alan adı")

    def test_go_flag(self):
        a = self.ad(kesif.yardim_coz(GO_FLAG))
        self.assertEqual(a["-c"]["tur"], "sayi")
        self.assertEqual(a["-d"]["tur"], "metin")
        self.assertEqual(a["-d"]["yardim"], "hedef alan adı")
        self.assertEqual(a["-silent"]["tur"], "bayrak")

    def test_pflag(self):
        a = self.ad(kesif.yardim_coz(PFLAG))
        self.assertEqual(a["--domain"]["tur"], "metin")
        self.assertEqual(a["--output"]["etiket"], "-o / --output")
        self.assertEqual(a["--include-subdomains"]["tur"], "bayrak")
        self.assertEqual(a["--silent"]["tur"], "bayrak")

    def test_dizi_metavar(self):
        a = self.ad(kesif.yardim_coz("FLAGS:\n -d, --domain string[]     hedef\n"))
        self.assertEqual(a["--domain"]["tur"], "metin")
        self.assertEqual(a["--domain"]["metavar"], "string")

    def test_ansi_temizlenir(self):
        a = self.ad(kesif.yardim_coz("options:\n  \x1b[1m--renkli\x1b[0m   açıklama\n"))
        self.assertIn("--renkli", a)


class KomutKur(unittest.TestCase):
    def detay(self):
        return {
            "giris_metni": "python /x/arac.py",
            "eylemler": [
                {"id": "otomatik", "tip": "otomatik", "alanlar": kesif.yardim_coz(ARGPARSE)},
                {"id": "s", "tip": "sablon", "komut": ["{giris}", "-T4", {"alan": "v", "onek": "-sV"}, {"alan": "h"}],
                 "alanlar": [{"ad": "h", "tur": "metin", "zorunlu": True}, {"ad": "v", "tur": "bayrak"}]},
            ],
        }

    def test_otomatik(self):
        argv, _ = panel.komut_kur(self.detay(), "otomatik",
                                  {"target": "a.com", "--username": "ali; rm -rf ~", "--all": True, "--format": "csv"})
        self.assertEqual(argv, ["python", "/x/arac.py", "a.com", "--username", "ali; rm -rf ~", "--all", "--format", "csv"])

    def test_sablon(self):
        argv, _ = panel.komut_kur(self.detay(), "s", {"h": "1.2.3.4", "v": True})
        self.assertEqual(argv, ["python", "/x/arac.py", "-T4", "-sV", "1.2.3.4"])
        argv, _ = panel.komut_kur(self.detay(), "s", {"h": "1.2.3.4", "v": False}, ek="--reason")
        self.assertEqual(argv, ["python", "/x/arac.py", "-T4", "1.2.3.4", "--reason"])

    def test_bol_ve_senaryo(self):
        d = {"giris_metni": "bash /x/websift.sh", "eylemler": [
            {"id": "s", "tip": "senaryo", "komut": ["{giris}"],
             "alanlar": [{"ad": "url", "tur": "metin", "zorunlu": True}, {"ad": "e", "tur": "bayrak"}],
             "girdiler": ["{url}", {"alan": "e", "evet": "y", "hayir": "n"}]},
            {"id": "t", "tip": "sablon", "komut": ["torsocks", {"alan": "k", "bol": True}],
             "alanlar": [{"ad": "k", "tur": "metin", "zorunlu": True}]},
        ]}
        argv, e = panel.komut_kur(d, "s", {"url": "https://a.com", "e": False})
        self.assertEqual(argv, ["bash", "/x/websift.sh"])
        self.assertEqual(e["girdiler_hazir"], ["https://a.com", "n"])
        argv, _ = panel.komut_kur(d, "t", {"k": "curl -s 'https://a b'"})
        self.assertEqual(argv, ["torsocks", "curl", "-s", "https://a b"])

    def test_kayit_gecerli(self):
        """araclar.json'daki her şablon, alanlarına göre komut üretebilmeli."""
        kayit = kesif.kayit_yukle(panel.KAYIT)
        for a in kayit["araclar"]:
            for e in a.get("eylemler", []):
                if e.get("tip", "sablon") not in ("sablon", "senaryo"):
                    continue
                d = {"giris_metni": "arac", "eylemler": [dict(e, tip=e.get("tip", "sablon"))]}
                ornek = dict(e.get("ornek", {}))
                for al in e.get("alanlar", []):
                    if al.get("zorunlu") and al["ad"] not in ornek:
                        ornek[al["ad"]] = al.get("varsayilan") or (al.get("secenekler") or ["x"])[0]
                argv, _ = panel.komut_kur(d, e["id"], ornek)
                self.assertTrue(argv, "%s/%s" % (a["id"], e["id"]))

    def test_dogrulama(self):
        with self.assertRaises(ValueError):
            panel.komut_kur(self.detay(), "s", {"h": ""})
        with self.assertRaises(ValueError):
            panel.komut_kur(self.detay(), "otomatik", {"target": "a", "--format": "xml"})
        with self.assertRaises(ValueError):
            panel.komut_kur(self.detay(), "otomatik", {"target": "a\nb"})


if __name__ == "__main__":
    unittest.main()
