"""python -m unittest test_yardimcilar  — yerine geçen betiklerin ağ gerektirmeyen testleri."""
import importlib.util
import os
import re
import struct
import sys
import unittest

KOK = os.path.dirname(os.path.abspath(__file__))
YARDIMCI = os.path.join(KOK, "yardimcilar")
sys.path.insert(0, YARDIMCI)


def yukle(ad, dosya):
    spec = importlib.util.spec_from_file_location(ad, os.path.join(YARDIMCI, dosya))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


agtara = yukle("agtara", "agtara.py")
aracbul = yukle("aracbul", "aracbul.py")
trafik = yukle("trafik", "trafik.py")
ortak = yukle("ortak", "ortak.py")


class Agtara(unittest.TestCase):
    def test_hedefler(self):
        self.assertEqual(len(agtara.hedefleri_coz(["10.0.0.0/24"])), 254)
        self.assertEqual(agtara.hedefleri_coz(["10.0.0.5-7", "10.0.0.6"]), ["10.0.0.5", "10.0.0.6", "10.0.0.7"])

    def test_dns_ad_sikistirma(self):
        # 12 bayt başlık + "a.b" + sıkıştırma işaretçisiyle "x.a.b"
        v = b"\x00" * 12 + b"\x01a\x01b\x00" + b"\x01x\xc0\x0c"
        ad, i = agtara._dns_ad_oku(v, 12)
        self.assertEqual((ad, i), ("a.b", 17))
        ad, i = agtara._dns_ad_oku(v, 17)
        self.assertEqual((ad, i), ("x.a.b", 21))

    def test_netbios_cozumle(self):
        # Sahte NBSTAT yanıtı: 2 ad, ardından MAC
        bas = b"\x00" * 12 + b"\x00" * 34 + b"\x00" * 10
        adlar = b"TELEFON        " + b"\x00" + b"\x04\x00" + b"WORKGROUP      " + b"\x00" + b"\x84\x00"
        mac = bytes.fromhex("001122334455")
        v = bas + bytes([2]) + adlar + mac
        import socket
        gercek = socket.socket

        class Sahte:
            def __init__(self, *a): pass
            def settimeout(self, s): pass
            def sendto(self, p, a): pass
            def recvfrom(self, n): return v, ("1.2.3.4", 137)
            def close(self): pass
        agtara.socket.socket = Sahte
        try:
            self.assertEqual(agtara.netbios("1.2.3.4"), ("TELEFON", "00:11:22:33:44:55"))
        finally:
            agtara.socket.socket = gercek


class Aracbul(unittest.TestCase):
    CSV = "name,description,url\n" \
          "sqlmap,Automatic SQL injection and database takeover tool,https://github.com/sqlmapproject/sqlmap\n" \
          "subfinder,Fast passive subdomain enumeration tool,https://github.com/projectdiscovery/subfinder\n" \
          "hashcat,Advanced password recovery and hash cracking,https://github.com/hashcat/hashcat\n"

    def test_okuma_ve_arama(self):
        araclar = aracbul.araclari_oku(self.CSV)
        self.assertEqual(len(araclar), 3)
        self.assertEqual(aracbul.ara(araclar, "alt alan adı bulma")[0][1]["ad"], "subfinder")
        self.assertEqual(aracbul.ara(araclar, "parola kırma")[0][1]["ad"], "hashcat")
        self.assertEqual(aracbul.ara(araclar, "sqlmp")[0][1]["ad"], "sqlmap")       # bulanık ad
        self.assertEqual(aracbul.ara(araclar, "zzzz"), [])


class Trafik(unittest.TestCase):
    def test_baslik_c_ile_ayni(self):
        """kanca.c'deki paketlenmiş struct ile Python çözücüsü aynı boyutta ve sırada olmalı."""
        self.assertEqual(trafik.BASLIK.size, 36)
        with open(os.path.join(YARDIMCI, "kanca.c"), encoding="utf-8") as f:
            kaynak = f.read()
        govde = re.search(r"struct baslik \{(.*?)\};", kaynak, re.S).group(1)
        turler = re.findall(r"(uint32_t|int32_t|uint16_t|uint8_t)\s+\w+(\[16\])?;", govde)
        karsilik = {"uint32_t": "I", "int32_t": "i", "uint16_t": "H", "uint8_t": "B"}
        bicim = "<" + "".join("16s" if dizi else karsilik[t] for t, dizi in turler)
        self.assertEqual(bicim, trafik.BASLIK.format)
        self.assertIn("0x41434E4B", kaynak)
        self.assertEqual(trafik.SIHIR, 0x41434E4B)

    def test_paket_cozme(self):
        veri = b"GET / HTTP/1.1\r\n"
        p = trafik.BASLIK.pack(trafik.SIHIR, 1234, 5, 0, 1, len(veri), 443, 4, 0, bytes([93, 184, 216, 34]) + b"\x00" * 12) + veri
        alanlar = trafik.BASLIK.unpack_from(p)
        self.assertEqual(alanlar[:8], (trafik.SIHIR, 1234, 5, 0, 1, len(veri), 443, 4))
        self.assertEqual(p[trafik.BASLIK.size:], veri)

    def test_yazdirilabilir(self):
        self.assertTrue(trafik.yazdirilabilir_mi(b"merhaba\r\n"))
        self.assertFalse(trafik.yazdirilabilir_mi(bytes(range(0, 40))))


class Ortak(unittest.TestCase):
    def test_chunked(self):
        self.assertEqual(ortak._chunked_coz(b"4\r\nWiki\r\n5\r\npedia\r\n0\r\n\r\n"), b"Wikipedia")


if __name__ == "__main__":
    unittest.main()
