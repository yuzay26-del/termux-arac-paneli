#!/usr/bin/env python3
"""aracbul — ToolHunt'ın Termux karşılığı: ne yapmak istediğini yaz, uygun güvenlik aracını bul.

ToolHunt ~2800 aracın listesini (ad, açıklama, GitHub adresi) BM25 + FAISS vektör aramasıyla
sıralar; vektör kısmı PyTorch ister ve Termux'ta kurulamaz. aracbul aynı listeyi kullanır ve
şunlarla arar:
  - BM25 (ToolHunt'taki anahtar kelime puanlaması, aynı formül, k1=1.5 b=0.75)
  - Türkçe → İngilizce eş anlamlı sözlüğü ("alt alan adı" → subdomain, "parola" → password …)
  - Araç adına bulanık eşleşme ("sqlmp" → sqlmap)
Telefonda kurulu olan araçlar ✔ ile işaretlenir.
"""
import argparse
import csv
import difflib
import io
import json
import math
import os
import re
import shutil
import sys
import textwrap
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak  # noqa: E402
from ortak import R, bilgi, hata, tamam  # noqa: E402

CSV_URL = "https://raw.githubusercontent.com/cyberytti/ToolHunt/HEAD/backend/database/tool_list_database.csv"
ONBELLEK = os.path.join(ortak.ONBELLEK, "toolhunt.csv")
ARAC_DIZIN = os.environ.get("ARAC_DIZIN", os.path.expanduser("~/araclar"))
YEREL = os.path.join(ARAC_DIZIN, "ToolHunt", "backend", "database", "tool_list_database.csv")

ES_ANLAM = {
    "alt alan": "subdomain", "altalan": "subdomain", "alan adı": "domain", "alan adi": "domain",
    "parola": "password", "şifre": "password crack hash", "sifre": "password crack hash", "kırma": "crack brute",
    "kaba kuvvet": "bruteforce brute force", "tarama": "scan scanner", "tara": "scan", "tarayıcı": "scanner",
    "port": "port scan", "ağ": "network", "ag": "network", "kablosuz": "wifi wireless", "wifi": "wifi wireless",
    "kullanıcı adı": "username", "kullanici adi": "username", "e-posta": "email", "eposta": "email",
    "telefon": "phone number", "numara": "number", "konum": "location geolocation", "sosyal medya": "social media",
    "instagram": "instagram", "zafiyet": "vulnerability", "açık": "vulnerability exploit", "acik": "vulnerability",
    "sömürü": "exploit", "somuru": "exploit", "enjeksiyon": "injection", "web": "web", "site": "website web",
    "dizin": "directory fuzz", "klasör": "directory", "gizli": "hidden", "kimlik avı": "phishing awareness",
    "trafik": "traffic sniff packet", "paket": "packet", "dinleme": "sniffing", "şifreleme": "encryption crypto",
    "anonim": "anonymity tor", "gizlilik": "privacy anonymity", "vekil": "proxy", "tersine": "reverse engineering",
    "çözümleme": "analysis", "analiz": "analysis", "android": "android mobile apk", "mobil": "mobile",
    "adli": "forensics", "bellek": "memory", "kötü amaçlı": "malware analysis", "zararlı": "malware analysis",
    "osint": "osint reconnaissance", "keşif": "recon reconnaissance enumeration", "kesif": "recon enumeration",
    "bulut": "cloud aws", "veritabanı": "database sql", "görsel": "image", "fotoğraf": "photo image exif",
    "meta veri": "metadata exif", "sızıntı": "leak breach", "parola sızıntısı": "breach leak password",
    "otomatik": "automated automation", "rapor": "report", "yapay zeka": "ai llm", "yapay zekâ": "ai llm",
}
DURAK = set("a an the and or of for to in on with by is are be this that from as at it your you tool tools "
            "bir ve ile için icin bu şu bul aracı araci araç arac yapan nasıl nasil istiyorum".split())


def belirtecler(m):
    return [t for t in re.findall(r"[a-z0-9çğıöşü]+", m.lower()) if t not in DURAK and len(t) > 1]


def genislet(sorgu):
    s = sorgu.lower()
    ek = [ing for tr, ing in ES_ANLAM.items() if tr in s]
    return sorgu + " " + " ".join(ek)


def veri_yukle(yenile=False):
    yol = None
    if os.path.isfile(YEREL) and not yenile:
        yol = YEREL
    elif os.path.isfile(ONBELLEK) and not yenile:
        yol = ONBELLEK
    else:
        bilgi("ToolHunt araç listesi indiriliyor…")
        durum, _, govde = ortak.http_get(CSV_URL, sure=60, govde_siniri=30_000_000)
        if durum != 200 or len(govde) < 10000:
            hata("Liste indirilemedi (HTTP %s). İnternet bağlantını kontrol et." % durum)
        os.makedirs(ortak.ONBELLEK, exist_ok=True)
        with open(ONBELLEK, "wb") as f:
            f.write(govde)
        tamam("Kaydedildi: %s" % ONBELLEK)
        yol = ONBELLEK
    with open(yol, encoding="utf-8", errors="replace") as f:
        return araclari_oku(f.read())


def araclari_oku(metin):
    okuyucu = csv.DictReader(io.StringIO(metin))
    araclar = []
    for s in okuyucu:
        s = {(k or "").strip().lower(): (v or "").strip() for k, v in s.items()}
        ad = s.get("name") or s.get("tool_name") or s.get("tool")
        if not ad:
            continue
        araclar.append({"ad": ad, "aciklama": s.get("description", ""), "url": s.get("url") or s.get("link", "")})
    return araclar


class BM25:
    def __init__(self, belgeler, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.belgeler = [Counter(d) for d in belgeler]
        self.uz = [len(d) for d in belgeler]
        self.ort = sum(self.uz) / max(1, len(self.uz))
        df = Counter()
        for d in self.belgeler:
            df.update(d.keys())
        n = len(belgeler)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def puan(self, sorgu, i):
        d, p = self.belgeler[i], 0.0
        for t in sorgu:
            if t not in d:
                continue
            f = d[t]
            p += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.uz[i] / self.ort))
        return p


def ara(araclar, sorgu, n=10):
    belgeler = [belirtecler(a["ad"] + " " + a["ad"] + " " + a["aciklama"]) for a in araclar]
    bm = BM25(belgeler)
    q = belirtecler(genislet(sorgu))
    ham = [belirtecler(sorgu)]
    sonuclar = []
    for i, a in enumerate(araclar):
        p = bm.puan(q, i)
        adk = a["ad"].lower()
        for t in ham[0]:
            if len(t) >= 4:
                r = difflib.SequenceMatcher(None, t, adk).ratio()
                if r > 0.75:
                    p += 6 * r
        if p > 0:
            sonuclar.append((p, a))
    sonuclar.sort(key=lambda x: -x[0])
    return sonuclar[:n]


def kurulu_mu(ad):
    k = ad.lower()
    if shutil.which(k) or shutil.which(k.replace(" ", "-")):
        return True
    if os.path.isdir(ARAC_DIZIN):
        return any(d.lower() == k for d in os.listdir(ARAC_DIZIN))
    return False


def main():
    p = argparse.ArgumentParser(description="Göreve göre güvenlik aracı bul (ToolHunt'ın Termux karşılığı)")
    p.add_argument("sorgu", nargs="+", help="Ne yapmak istiyorsun? Türkçe ya da İngilizce (ör. 'alt alan adı bulma')")
    p.add_argument("-n", "--sayi", type=int, default=10, help="Gösterilecek sonuç sayısı")
    p.add_argument("--json", action="store_true", help="JSON çıktısı")
    p.add_argument("--yenile", action="store_true", help="Araç listesini yeniden indir")
    a = p.parse_args()
    sorgu = " ".join(a.sorgu)
    araclar = veri_yukle(a.yenile)
    sonuc = ara(araclar, sorgu, a.sayi)
    if a.json:
        print(json.dumps([dict(x, puan=round(pu, 2), kurulu=kurulu_mu(x["ad"])) for pu, x in sonuc], ensure_ascii=False, indent=2))
        return 0
    bilgi("%d araç içinde «%s» arandı." % (len(araclar), sorgu))
    if not sonuc:
        print("Sonuç yok. Daha genel ya da İngilizce kelimeler dene (ör. 'subdomain', 'password').")
        return 1
    for sira, (pu, x) in enumerate(sonuc, 1):
        isaret = R["yesil"] + " ✔ kurulu" + R["s"] if kurulu_mu(x["ad"]) else ""
        print("\n%s%2d. %s%s%s  %s(puan %.1f)%s" % (R["k"], sira, x["ad"], R["s"], isaret, R["gri"], pu, R["s"]))
        for satir in textwrap.wrap(x["aciklama"], 96):
            print("    " + satir)
        if x["url"]:
            print("    %s%s%s" % (R["mavi"], x["url"], R["s"]))
    print("\n%sKurmak için çoğunlukla: git clone <adres> ~/araclar/<ad> — panel bu klasördeki aracı «Keşfedilen» altında gösterir.%s"
          % (R["gri"], R["s"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
