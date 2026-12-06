#!/usr/bin/env python3
"""Termux Araç Paneli — Termux ile tarayıcı arasında köprü.

Araçları gerçek bir terminalde (PTY) çalıştırır, çıktıyı canlı (SSE) aktarır,
girdiyi geri yollar. Komutlar asla kabuk üzerinden kurulmaz: argv listesi olarak
çalıştırılır, form değerleri komut enjeksiyonuna yol açamaz.
"""
import argparse
import codecs
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import kesif

try:
    import fcntl
    import pty
    import struct
    import termios
    PTY_VAR = True
except ImportError:  # Windows'ta test için boru yedeği
    PTY_VAR = False

KOK = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(KOK, "web")
KAYIT = os.path.join(KOK, "araclar.json")
TOKEN_DOSYA = os.path.join(KOK, ".token")
STATIK = {"index.html": "text/html", "app.js": "application/javascript", "style.css": "text/css"}

ISLER = {}
ISLER_KILIT = threading.Lock()


# ================================================================ işler

class Is:
    def __init__(self, arac_id, baslik, argv, cwd):
        self.id = uuid.uuid4().hex[:10]
        self.arac = arac_id
        self.baslik = baslik
        self.argv = argv
        self.cwd = cwd
        self.parcalar = []
        self.taban = 0
        self.kod = None
        self.baslangic = time.time()
        self.kosul = threading.Condition()
        self.proc = None
        self.master = None
        self.son_cikti = time.time()

    def ozet(self):
        return {"id": self.id, "arac": self.arac, "baslik": self.baslik,
                "komut": shlex.join(self.argv), "kod": self.kod, "baslangic": self.baslangic}

    def baslat(self):
        ortam = os.environ.copy()
        ortam.update(TERM="xterm-256color", COLUMNS="100", LINES="40", PYTHONUNBUFFERED="1",
                     PYTHONIOENCODING="utf-8")
        ortam["PATH"] = ortam.get("PATH", "") + os.pathsep + kesif.GO_BIN
        self._ekle("\x1b[90m$ %s\x1b[0m\r\n" % shlex.join(self.argv))
        try:
            if PTY_VAR:
                master, slave = pty.openpty()
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 100, 0, 0))

                def hazirla():
                    os.setsid()
                    try:
                        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
                    except OSError:
                        pass

                self.proc = subprocess.Popen(self.argv, stdin=slave, stdout=slave, stderr=slave,
                                             cwd=self.cwd, env=ortam, preexec_fn=hazirla, close_fds=True)
                os.close(slave)
                self.master = master
                threading.Thread(target=self._oku_pty, daemon=True).start()
            else:
                self.proc = subprocess.Popen(self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.STDOUT, cwd=self.cwd, env=ortam)
                threading.Thread(target=self._oku_boru, daemon=True).start()
        except OSError as e:
            self._ekle("\x1b[31mBaşlatılamadı: %s\x1b[0m\r\n" % e)
            self._bitir(127)

    def _oku_pty(self):
        cozucu = codecs.getincrementaldecoder("utf-8")("replace")
        while True:
            try:
                veri = os.read(self.master, 4096)
            except OSError:
                break
            if not veri:
                break
            self._ekle(cozucu.decode(veri))
        self._bitir(self.proc.wait())

    def _oku_boru(self):
        cozucu = codecs.getincrementaldecoder("utf-8")("replace")
        while True:
            veri = self.proc.stdout.read1(4096) if hasattr(self.proc.stdout, "read1") else self.proc.stdout.read(1)
            if not veri:
                break
            self._ekle(cozucu.decode(veri))
        self._bitir(self.proc.wait())

    def _ekle(self, metin):
        if not metin:
            return
        self.son_cikti = time.time()
        with self.kosul:
            self.parcalar.append(metin)
            if len(self.parcalar) > 6000:
                del self.parcalar[:1000]
                self.taban += 1000
            self.kosul.notify_all()

    def _bitir(self, kod):
        if self.master is not None:
            try:
                os.close(self.master)
            except OSError:
                pass
            self.master = None
        self._ekle("\r\n\x1b[90m[işlem bitti, çıkış kodu %s]\x1b[0m\r\n" % kod)
        with self.kosul:
            self.kod = kod
            self.kosul.notify_all()

    def yaz(self, metin):
        if self.kod is not None:
            return
        veri = metin.encode("utf-8")
        try:
            if self.master is not None:
                os.write(self.master, veri)
            elif self.proc and self.proc.stdin:
                self.proc.stdin.write(veri.replace(b"\r", b"\n"))
                self.proc.stdin.flush()
        except OSError:
            pass

    def senaryo(self, girdiler, sessizlik=0.9):
        """Soru soran araçlara yanıtları sırayla yazar: araç bir süre sessiz kalınca
        (yani giriş beklerken) sıradaki yanıtı gönderir."""
        def calis():
            for g in girdiler:
                while self.kod is None and time.time() - self.son_cikti < sessizlik:
                    time.sleep(0.15)
                if self.kod is not None:
                    return
                self.yaz(g + "\r")
                self.son_cikti = time.time()
                time.sleep(0.4)
        threading.Thread(target=calis, daemon=True).start()

    def durdur(self):
        if self.kod is not None or not self.proc:
            return
        self._sinyal(signal.SIGTERM)
        threading.Timer(3, lambda: self.kod is None and self._sinyal(getattr(signal, "SIGKILL", signal.SIGTERM))).start()

    def _sinyal(self, sig):
        try:
            if PTY_VAR:
                os.killpg(self.proc.pid, sig)
            else:
                self.proc.terminate()
        except OSError:
            pass


def is_baslat(arac_id, baslik, argv, cwd, girdiler=None):
    is_ = Is(arac_id, baslik, argv, cwd)
    with ISLER_KILIT:
        bitenler = [i for i in ISLER.values() if i.kod is not None]
        for eski in sorted(bitenler, key=lambda i: i.baslangic)[:max(0, len(ISLER) - 30)]:
            ISLER.pop(eski.id, None)
        ISLER[is_.id] = is_
    is_.baslat()
    if girdiler:
        is_.senaryo(girdiler)
    return is_


# ================================================================ araç ve eylemler

def araclar():
    return kesif.araclari_listele(kesif.kayit_yukle(KAYIT))


def arac_bul(arac_id):
    for a in araclar():
        if a["id"] == arac_id:
            return a
    raise KeyError("Araç bulunamadı: %s" % arac_id)


def kategoriler():
    return kesif.kayit_yukle(KAYIT).get("kategoriler", {})


def arac_detay(a, betik=None, yenile=False):
    """Aracın eylemlerini (form şemalarını) üretir — arayüz bunlara göre şekillenir."""
    d = {k: v for k, v in a.items() if k not in ("eylemler", "kur")}
    d["eylemler"] = []
    d["kurulum_var"] = bool(a.get("kur") or a.get("kaynak")) and not a.get("calismaz")
    d["readme"] = kesif.readme_oku(a.get("dizin")) if a.get("dizin") else ""
    d["yardim_ham"] = ""
    d["proot_var"] = bool(shutil.which("proot"))
    giris = a.get("giris")

    if a["tur"] == "koleksiyon" and a["kurulu"]:
        d["betikler"] = kesif.betikleri_listele(a["dizin"])
        if betik:
            giris = kesif.yorumlayici(kesif.guvenli_alt_yol(a["dizin"], betik))
            d["secili_betik"] = betik

    if a.get("calismaz"):
        d["giris_metni"] = ""
        return d
    if not a["kurulu"]:
        d["giris_metni"] = ""
        for e in a.get("eylemler", []):
            d["eylemler"].append(dict(e, tip=e.get("tip", "sablon"), alanlar=e.get("alanlar", [])))
        return d
    d["giris_metni"] = shlex.join(giris) if giris else ""

    if a["tur"] == "belge":
        return d
    if a["tur"] == "kabuk":
        d["eylemler"].append({"id": "etkilesimli", "tip": "etkilesimli", "etiket": "Terminal",
                              "aciklama": "Termux kabuğunu doğrudan tarayıcıda kullan.", "alanlar": []})
        return d
    if not giris:
        d["uyari"] = "Giriş betiği bulunamadı. araclar.json içinde konum.giris alanını belirt."
        return d

    for e in a.get("eylemler", []):
        e = dict(e)
        e.setdefault("tip", "sablon")
        e.setdefault("alanlar", [])
        d["eylemler"].append(e)

    if a.get("yardim_kesfi", True):
        y = kesif.yardim_al(giris, a["calisma_dizini"], yenile=yenile)
        d["yardim_ham"] = y["ham"]
        if y["alanlar"]:
            d["eylemler"].append({
                "id": "otomatik", "tip": "otomatik", "etiket": "Tüm seçenekler",
                "aciklama": "Aracın kendi --help çıktısından otomatik oluşturuldu (%d seçenek)." % len(y["alanlar"]),
                "alanlar": y["alanlar"],
            })

    if not any(e["tip"] == "etkilesimli" for e in d["eylemler"]):
        d["eylemler"].append({"id": "etkilesimli", "tip": "etkilesimli", "etiket": "Etkileşimli",
                              "aciklama": "Aracı argümansız (ya da ek argümanla) başlatır; soru soran/menülü araçlar için. "
                                          "Soruları terminalin altındaki giriş satırından yanıtla.",
                              "alanlar": []})
    return d


SAYI = re.compile(r"^-?\d+(\.\d+)?$")


def deger_dogrula(alan, ham):
    tur = alan.get("tur", "metin")
    if tur == "bayrak":
        return bool(ham) and ham not in ("0", "false")
    if ham is None:
        ham = ""
    if not isinstance(ham, str):
        ham = str(ham)
    ham = ham.strip()
    if not ham:
        if alan.get("zorunlu"):
            raise ValueError("'%s' alanı zorunlu" % alan.get("etiket", alan["ad"]))
        return None
    if "\n" in ham or "\r" in ham or "\x00" in ham or len(ham) > 2000:
        raise ValueError("'%s' alanında geçersiz değer" % alan.get("etiket", alan["ad"]))
    if tur == "sayi" and not SAYI.match(ham):
        raise ValueError("'%s' sayı olmalı" % alan.get("etiket", alan["ad"]))
    if tur == "secim" and ham not in alan.get("secenekler", []):
        raise ValueError("'%s' için geçersiz seçim" % alan.get("etiket", alan["ad"]))
    return ham


def _yer_doldur(metin, temiz):
    def degis(m):
        v = temiz.get(m.group(1))
        return "" if v is None or v is False else ("" if v is True else v)
    return re.sub(r"\{([\w-]+)\}", degis, metin)


def komut_kur(d, eylem_id, degerler, ek=""):
    eylem = next((e for e in d["eylemler"] if e["id"] == eylem_id), None)
    if not eylem:
        raise ValueError("Eylem bulunamadı")
    giris = shlex.split(d["giris_metni"]) if d.get("giris_metni") else []
    alanlar = {a["ad"]: a for a in eylem.get("alanlar", [])}
    temiz = {ad: deger_dogrula(a, degerler.get(ad)) for ad, a in alanlar.items()}

    girdiler = []
    if eylem["tip"] in ("sablon", "senaryo"):
        argv = []
        for parca in eylem["komut"]:
            if parca == "{giris}":
                argv.extend(giris)
            elif isinstance(parca, str):
                argv.append(parca)
            else:
                v = temiz.get(parca["alan"])
                if v is None or v is False:
                    continue
                if parca.get("onek"):
                    argv.append(parca["onek"])
                if v is True:
                    continue
                if parca.get("bol"):
                    try:
                        argv.extend(shlex.split(v))
                    except ValueError as e:
                        raise ValueError("'%s' alanında tırnak hatası: %s" % (parca["alan"], e))
                else:
                    argv.append(v)
    elif eylem["tip"] == "otomatik":
        argv = list(giris)
        for a in eylem["alanlar"]:
            v = temiz[a["ad"]]
            if v is None or v is False:
                continue
            if a.get("konumsal"):
                argv.append(v)
            elif v is True:
                argv.append(a["bayrak"])
            else:
                argv.extend([a["bayrak"], v])
    else:
        argv = list(giris)
    if ek and ek.strip():
        argv.extend(shlex.split(ek))
    if not argv:
        raise ValueError("Komut oluşturulamadı")
    yer = dict(temiz, zaman=time.strftime("%Y%m%d-%H%M%S"))  # {zaman}: benzersiz dosya/klasör adı için
    for g in eylem.get("girdiler", []):
        if isinstance(g, str):
            girdiler.append(_yer_doldur(g, yer))
        else:
            v = temiz.get(g["alan"])
            if "evet" in g:
                secilen = g["evet"] if v else g.get("hayir")
                if secilen is not None:  # null = bu soru sorulmaz, hiçbir şey gönderme
                    girdiler.extend(_yer_doldur(x, yer) for x in (secilen if isinstance(secilen, list) else [secilen]))
            else:
                girdiler.append("" if v in (None, False) else str(v))
    eylem = dict(eylem, girdiler_hazir=girdiler)
    return argv, eylem


def hepsini_kur_komutu(secenekler):
    argv = ["bash", os.path.join(KOK, "araclar-kur.sh")]
    if secenekler.get("metasploit"):
        argv.append("--metasploit")
    if secenekler.get("ollama"):
        argv.append("--ollama")
    return argv


def kurulum_komutu(a):
    if a.get("kur"):
        return list(a["kur"]), kesif.EV
    if a.get("kaynak") and a.get("dizin"):
        # kur_pip tanımlıysa yalnızca o paketler kurulur (bazı depoların requirements.txt'si
        # Termux'ta kurulamayan ya da gereksiz paketler içeriyor); yoksa requirements.txt denenir.
        betik = (
            'set -e\n'
            'url="$1"; hedef="$2"; shift 2\n'
            'if [ -d "$hedef/.git" ]; then echo "Güncelleniyor: $hedef"; git -C "$hedef" pull --ff-only\n'
            'else mkdir -p "$(dirname "$hedef")"; git clone --depth 1 "$url" "$hedef"; fi\n'
            'cd "$hedef"\n'
            'pipk() { pip install --upgrade "$@" || pip install --upgrade --break-system-packages "$@"; }\n'
            'if [ "$#" -gt 0 ]; then pipk "$@"\n'
            'elif [ -f requirements.txt ]; then pipk -r requirements.txt || echo "Uyarı: bazı paketler kurulamadı."; fi\n'
            'echo "Tamam."\n'
        )
        url = "https://github.com/%s.git" % a["kaynak"]
        return ["bash", "-c", betik, "kur", url, a["dizin"]] + list(a.get("kur_pip", [])), kesif.EV
    raise ValueError("Bu araç için kurulum tanımı yok")


# ================================================================ HTTP

class Isleyici(BaseHTTPRequestHandler):
    server_version = "AracPaneli/1.0"
    token = ""

    def log_message(self, bicim, *args):
        if os.environ.get("PANEL_LOG"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), bicim % args))

    # ---- yardımcılar
    def _json(self, veri, kod=200):
        govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(govde)

    def _hata(self, mesaj, kod=400):
        self._json({"hata": mesaj}, kod)

    def _govde(self):
        uzunluk = int(self.headers.get("Content-Length") or 0)
        if uzunluk > 200_000:
            raise ValueError("İstek çok büyük")
        return json.loads(self.rfile.read(uzunluk) or b"{}")

    def _yetkili(self, sorgu):
        verilen = self.headers.get("X-Token") or (sorgu.get("t") or [""])[0]
        return bool(verilen) and secrets.compare_digest(verilen, self.token)

    # ---- GET
    def do_GET(self):
        u = urlparse(self.path)
        sorgu = parse_qs(u.query)
        yol = u.path
        if yol == "/":
            yol = "/index.html"
        if not yol.startswith("/api/"):
            ad = yol.lstrip("/")
            if ad not in STATIK:
                return self._hata("Bulunamadı", 404)
            with open(os.path.join(WEB, ad), "rb") as f:
                govde = f.read()
            self.send_response(200)
            self.send_header("Content-Type", STATIK[ad] + "; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(govde)
            return
        if not self._yetkili(sorgu):
            return self._hata("Yetkisiz: anahtar (token) eksik ya da yanlış", 401)
        try:
            if yol == "/api/araclar":
                liste = [{
                    "id": a["id"], "ad": a.get("ad", a["id"]), "kategori": a.get("kategori", "Diğer"),
                    "ikon": a.get("ikon"), "tur": a["tur"], "kurulu": a["kurulu"],
                    "ozet": a.get("bilgi", {}).get("ozet", ""), "otomatik": a.get("otomatik", False),
                    "calismaz": a.get("calismaz"), "hizli_tuslar": a.get("hizli_tuslar", []),
                } for a in araclar()]
                return self._json({"araclar": liste, "kategoriler": kategoriler(),
                                   "pty": PTY_VAR, "arac_dizini": kesif.ARAC_DIZIN})
            if yol == "/api/arac":
                a = arac_bul(sorgu["id"][0])
                betik = (sorgu.get("betik") or [None])[0]
                yenile = (sorgu.get("yenile") or ["0"])[0] == "1"
                return self._json(arac_detay(a, betik, yenile))
            if yol == "/api/isler":
                with ISLER_KILIT:
                    liste = [i.ozet() for i in sorted(ISLER.values(), key=lambda i: i.baslangic)]
                return self._json({"isler": liste})
            if yol == "/api/akis":
                return self._akis(sorgu["is"][0], int((sorgu.get("i") or ["0"])[0]))
            return self._hata("Bulunamadı", 404)
        except (KeyError, ValueError) as e:
            return self._hata(str(e).strip("'\""))

    # ---- POST
    def do_POST(self):
        u = urlparse(self.path)
        if not self._yetkili(parse_qs(u.query)):
            return self._hata("Yetkisiz", 401)
        try:
            g = self._govde()
            if u.path in ("/api/calistir", "/api/onizle"):
                a = arac_bul(g["id"])
                d = arac_detay(a, g.get("betik"))
                argv, eylem = komut_kur(d, g["eylem"], g.get("alanlar") or {}, g.get("ek", ""))
                if g.get("proot") and a["tur"] != "kabuk":
                    if not d["proot_var"]:
                        raise ValueError("Sahte root için önce: pkg install proot")
                    argv = ["proot", "-0"] + argv
                if u.path == "/api/onizle":
                    return self._json({"komut": shlex.join(argv)})
                if not a["kurulu"]:
                    raise ValueError("%s kurulu değil. Önce «Kur» düğmesine bas." % a.get("ad", a["id"]))
                baslik = "%s · %s" % (a.get("ad", a["id"]), eylem.get("etiket", eylem["id"]))
                is_ = is_baslat(a["id"], baslik, argv, a["calisma_dizini"], eylem.get("girdiler_hazir"))
                return self._json({"is": is_.ozet()})
            if u.path == "/api/kur-hepsi":
                is_ = is_baslat("kurulum", "Tüm araçların kurulumu", hepsini_kur_komutu(g), kesif.EV)
                return self._json({"is": is_.ozet()})
            if u.path == "/api/kur":
                a = arac_bul(g["id"])
                argv, cwd = kurulum_komutu(a)
                is_ = is_baslat(a["id"], "%s · kurulum" % a.get("ad", a["id"]), argv, cwd)
                return self._json({"is": is_.ozet()})
            if u.path == "/api/yaz":
                ISLER[g["is"]].yaz(g.get("metin", ""))
                return self._json({"tamam": True})
            if u.path == "/api/durdur":
                ISLER[g["is"]].durdur()
                return self._json({"tamam": True})
            if u.path == "/api/kapat":
                is_ = ISLER[g["is"]]
                is_.durdur()
                with ISLER_KILIT:
                    ISLER.pop(is_.id, None)
                return self._json({"tamam": True})
            return self._hata("Bulunamadı", 404)
        except KeyError as e:
            return self._hata("Bulunamadı: %s" % str(e).strip("'\""), 404)
        except (ValueError, json.JSONDecodeError) as e:
            return self._hata(str(e))

    # ---- canlı çıktı (Server-Sent Events)
    def _akis(self, is_id, i):
        is_ = ISLER.get(is_id)
        if not is_:
            return self._hata("İş bulunamadı", 404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            while True:
                with is_.kosul:
                    son = is_.taban + len(is_.parcalar)
                    if i >= son and is_.kod is None:
                        is_.kosul.wait(15)
                        son = is_.taban + len(is_.parcalar)
                    i = max(i, is_.taban)
                    yeni = "".join(is_.parcalar[i - is_.taban:son - is_.taban])
                    kod = is_.kod
                    i = max(i, son)
                if yeni:
                    self._olay("cikti", {"m": yeni, "i": i})
                elif kod is not None:
                    self._olay("son", {"kod": kod})
                    return
                else:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _olay(self, ad, veri):
        self.wfile.write(("event: %s\ndata: %s\n\n" % (ad, json.dumps(veri, ensure_ascii=False))).encode("utf-8"))
        self.wfile.flush()


def token_al():
    if os.path.isfile(TOKEN_DOSYA):
        with open(TOKEN_DOSYA) as f:
            t = f.read().strip()
            if len(t) >= 16:
                return t
    t = secrets.token_urlsafe(18)
    with open(TOKEN_DOSYA, "w") as f:
        f.write(t)
    try:
        os.chmod(TOKEN_DOSYA, 0o600)
    except OSError:
        pass
    return t


def main():
    p = argparse.ArgumentParser(description="Termux Araç Paneli (web arayüzü)")
    p.add_argument("--port", type=int, default=int(os.environ.get("PANEL_PORT", 8095)))
    p.add_argument("--lan", action="store_true",
                   help="Yerel ağdaki diğer cihazlardan erişime aç (0.0.0.0). Dikkat: anahtarı paylaşma.")
    p.add_argument("--ac", action="store_true", help="Başlayınca tarayıcıyı aç (termux-open-url)")
    p.add_argument("--yeni-anahtar", action="store_true", help="Erişim anahtarını yenile")
    a = p.parse_args()
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass

    if a.yeni_anahtar and os.path.exists(TOKEN_DOSYA):
        os.remove(TOKEN_DOSYA)
    Isleyici.token = token_al()
    adres = "0.0.0.0" if a.lan else "127.0.0.1"
    sunucu = ThreadingHTTPServer((adres, a.port), Isleyici)
    sunucu.daemon_threads = True
    url = "http://127.0.0.1:%d/#t=%s" % (a.port, Isleyici.token)
    print("Termux Araç Paneli çalışıyor")
    print("  Adres : %s" % url)
    if a.lan:
        print("  LAN   : http://<telefon-ip>:%d/#t=%s" % (a.port, Isleyici.token))
        print("  UYARI : Anahtarı bilen herkes bu telefonda komut çalıştırabilir.")
    print("  Araç klasörü: %s" % kesif.ARAC_DIZIN)
    print("  Durdurmak için Ctrl+C")
    if a.ac:
        for komut in (["termux-open-url", url], ["xdg-open", url]):
            try:
                subprocess.Popen(komut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                break
            except OSError:
                continue
    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for is_ in list(ISLER.values()):
            is_.durdur()


if __name__ == "__main__":
    main()
