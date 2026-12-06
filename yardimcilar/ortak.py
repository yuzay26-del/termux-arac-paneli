"""Yerine geçen betiklerin ortak parçaları (yalnızca Python standart kütüphanesi).

- Renkli çıktı
- SOCKS5 istemcisi (Tor için; alan adı Tor tarafında çözülür = DNS sızmaz)
- Basit HTTP(S) GET (doğrudan ya da SOCKS5 üzerinden)
- Tor kontrol protokolü (çerez ya da parolasız kimlik doğrulama, SIGNAL NEWNYM)
- IP konum sorgusu (ip-api.com)
"""
import json
import os
import socket
import ssl
import struct
import sys
from urllib.parse import urlsplit

EV = os.path.expanduser("~")
ONBELLEK = os.path.join(EV, ".cache", "arac-paneli")

R = {"k": "\x1b[1m", "s": "\x1b[0m", "yesil": "\x1b[32m", "kirmizi": "\x1b[31m", "sari": "\x1b[33m",
     "mavi": "\x1b[36m", "gri": "\x1b[90m", "mor": "\x1b[35m"}
if os.environ.get("NO_COLOR"):
    R = {k: "" for k in R}


def bilgi(m):
    print("%s[*]%s %s" % (R["mavi"], R["s"], m), flush=True)


def tamam(m):
    print("%s[+]%s %s" % (R["yesil"], R["s"], m), flush=True)


def uyari(m):
    print("%s[!]%s %s" % (R["sari"], R["s"], m), flush=True)


def hata(m, kod=1):
    print("%s[x]%s %s" % (R["kirmizi"], R["s"], m), file=sys.stderr, flush=True)
    if kod is not None:
        sys.exit(kod)


def tablo(satirlar, basliklar):
    """Basit hizalı tablo (renk kodlarını genişlikte saymaz)."""
    import re
    temiz = lambda s: re.sub(r"\x1b\[[0-9;]*m", "", str(s))
    gen = [len(b) for b in basliklar]
    for s in satirlar:
        for i, h in enumerate(s):
            gen[i] = max(gen[i], len(temiz(h)))
    cizgi = "  ".join("-" * g for g in gen)
    print(R["k"] + "  ".join(b.ljust(gen[i]) for i, b in enumerate(basliklar)) + R["s"])
    print(R["gri"] + cizgi + R["s"])
    for s in satirlar:
        print("  ".join(str(h) + " " * (gen[i] - len(temiz(h))) for i, h in enumerate(s)))


# ------------------------------------------------------------------ SOCKS5

def socks5_baglan(host, port, vekil=("127.0.0.1", 9050), sure=20):
    """SOCKS5 üzerinden TCP bağlantısı açar. Alan adı vekile gönderilir (uzaktan çözümleme)."""
    s = socket.create_connection(vekil, timeout=sure)
    s.sendall(b"\x05\x01\x00")                      # sürüm 5, 1 yöntem: kimlik doğrulamasız
    if s.recv(2) != b"\x05\x00":
        s.close()
        raise ConnectionError("SOCKS5 vekili kimlik doğrulamasız bağlantıyı kabul etmedi")
    try:
        adres = b"\x01" + socket.inet_aton(host)      # IPv4
    except OSError:
        h = host.encode("idna")
        adres = b"\x03" + bytes([len(h)]) + h        # alan adı
    s.sendall(b"\x05\x01\x00" + adres + struct.pack(">H", port))
    yanit = s.recv(4)
    if len(yanit) < 4 or yanit[1] != 0:
        s.close()
        kodlar = {1: "genel hata", 2: "kurala takıldı", 3: "ağa ulaşılamıyor", 4: "sunucuya ulaşılamıyor",
                  5: "bağlantı reddedildi", 6: "TTL bitti", 7: "komut desteklenmiyor", 8: "adres türü desteklenmiyor"}
        raise ConnectionError("SOCKS5: %s" % kodlar.get(yanit[1] if len(yanit) > 1 else 1, "bilinmeyen hata"))
    tur = yanit[3]
    kalan = {1: 4, 4: 16}.get(tur)
    if kalan is None:
        kalan = s.recv(1)[0]
    s.recv(kalan + 2)
    return s


def tor_acik_mi(port=9050):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ HTTP

def http_get(url, socks=None, sure=20, basliklar=None, govde_siniri=2_000_000, dogrula=True):
    """Küçük bir HTTP/1.1 GET. (durum, başlık sözlüğü, gövde baytları) döndürür.
    socks=(host, port) verilirse bağlantı SOCKS5 üzerinden kurulur."""
    u = urlsplit(url)
    https = u.scheme == "https"
    port = u.port or (443 if https else 80)
    yol = (u.path or "/") + ("?" + u.query if u.query else "")
    if socks:
        s = socks5_baglan(u.hostname, port, socks, sure)
    else:
        s = socket.create_connection((u.hostname, port), timeout=sure)
    s.settimeout(sure)
    if https:
        c = ssl.create_default_context()
        if not dogrula:
            c.check_hostname = False
            c.verify_mode = ssl.CERT_NONE
        s = c.wrap_socket(s, server_hostname=u.hostname)
    b = {"Host": u.hostname, "User-Agent": "Mozilla/5.0 (Linux; Android) arac-paneli",
         "Accept": "*/*", "Connection": "close", "Accept-Encoding": "identity"}
    b.update(basliklar or {})
    istek = "GET %s HTTP/1.1\r\n%s\r\n" % (yol, "".join("%s: %s\r\n" % kv for kv in b.items()))
    s.sendall(istek.encode())
    veri = b""
    while len(veri) < govde_siniri:
        try:
            p = s.recv(65536)
        except socket.timeout:
            break
        if not p:
            break
        veri += p
    s.close()
    bas, _, govde = veri.partition(b"\r\n\r\n")
    satirlar = bas.decode("iso-8859-1").split("\r\n")
    try:
        durum = int(satirlar[0].split()[1])
    except (IndexError, ValueError):
        raise ConnectionError("Geçersiz HTTP yanıtı")
    hd = {}
    for s_ in satirlar[1:]:
        if ":" in s_:
            k, v = s_.split(":", 1)
            hd.setdefault(k.strip().lower(), v.strip())
    if hd.get("transfer-encoding", "").lower() == "chunked":
        govde = _chunked_coz(govde)
    return durum, hd, govde


def _chunked_coz(v):
    cikti, i = b"", 0
    while i < len(v):
        j = v.find(b"\r\n", i)
        if j < 0:
            break
        try:
            n = int(v[i:j].split(b";")[0], 16)
        except ValueError:
            break
        if n == 0:
            break
        cikti += v[j + 2:j + 2 + n]
        i = j + 2 + n + 2
    return cikti


def http_json(url, socks=None, sure=20):
    durum, _, govde = http_get(url, socks=socks, sure=sure)
    if durum >= 400:
        raise ConnectionError("HTTP %d" % durum)
    return json.loads(govde.decode("utf-8", "replace"))


# ------------------------------------------------------------------ IP konumu

IP_ALANLARI = "status,message,query,country,countryCode,regionName,city,zip,lat,lon,timezone,isp,org,as,mobile,proxy,hosting"


def ip_konum(ip="", socks=None):
    """ip-api.com ücretsiz uç noktası (yalnızca http). ip boşsa sorgulayanın IP'si."""
    v = http_json("http://ip-api.com/json/%s?fields=%s&lang=tr" % (ip, IP_ALANLARI), socks=socks)
    if v.get("status") != "success":
        raise ValueError(v.get("message", "sorgu başarısız"))
    return v


def ip_konum_yaz(v):
    satir = [
        ("IP", v.get("query")), ("Ülke", "%s (%s)" % (v.get("country"), v.get("countryCode"))),
        ("Bölge / şehir", "%s / %s" % (v.get("regionName"), v.get("city"))), ("Posta kodu", v.get("zip") or "-"),
        ("Koordinat", "%s, %s" % (v.get("lat"), v.get("lon"))),
        ("Harita", "https://www.openstreetmap.org/?mlat=%s&mlon=%s&zoom=10" % (v.get("lat"), v.get("lon"))),
        ("Saat dilimi", v.get("timezone")), ("İSS", v.get("isp")), ("Kuruluş", v.get("org") or "-"), ("AS", v.get("as") or "-"),
        ("Mobil hat", "evet" if v.get("mobile") else "hayır"),
        ("Vekil/VPN/Tor", "evet" if v.get("proxy") else "hayır"),
        ("Barındırma (sunucu)", "evet" if v.get("hosting") else "hayır"),
    ]
    g = max(len(k) for k, _ in satir)
    for k, d in satir:
        print("  %s%s%s : %s" % (R["yesil"], k.ljust(g), R["s"], d))
    print("%s  Not: IP konumu İSS kayıtlarına dayanır; ev adresi değil, çoğunlukla şehir düzeyindedir.%s" % (R["gri"], R["s"]))


# ------------------------------------------------------------------ Tor kontrol protokolü

def tor_kontrol(komutlar, port=9051, cerez_yollari=None):
    """Tor kontrol portuna bağlanır, kimlik doğrular ve komutları gönderir. Yanıt satırlarını döndürür."""
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    f = s.makefile("rwb")

    def gonder(satir):
        f.write((satir + "\r\n").encode())
        f.flush()
        yanit = []
        while True:
            l = f.readline().decode(errors="replace").rstrip("\r\n")
            if not l:
                raise ConnectionError("Tor kontrol bağlantısı kapandı")
            yanit.append(l)
            if len(l) >= 4 and l[3] == " ":
                break
        if not yanit[-1].startswith("250"):
            raise ConnectionError("Tor: " + yanit[-1])
        return yanit

    bilgi_ = gonder("PROTOCOLINFO 1")
    yontem = " ".join(bilgi_)
    if "COOKIE" in yontem:
        import re
        m = re.search(r'COOKIEFILE="([^"]+)"', yontem)
        adaylar = ([m.group(1)] if m else []) + list(cerez_yollari or [])
        cerez = None
        for y in adaylar:
            try:
                with open(y, "rb") as cf:
                    cerez = cf.read()
                break
            except OSError:
                continue
        if cerez is None:
            raise ConnectionError("Tor kontrol çerezi okunamadı")
        gonder("AUTHENTICATE " + cerez.hex())
    else:
        gonder('AUTHENTICATE ""')
    sonuc = [gonder(k) for k in komutlar]
    try:
        gonder("QUIT")
    except ConnectionError:
        pass
    s.close()
    return sonuc
