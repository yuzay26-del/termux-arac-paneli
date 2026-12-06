#!/usr/bin/env python3
"""site-bilgi — Webspoilt'in bilgi toplama kısmının Termux karşılığı (DDoS kısmı YOK).

Webspoilt bir sitenin IP'sini, DNS kayıtlarını, başlıklarını ve açık portlarını gösterir; ayrıca bir
DoS/DDoS saldırı seçeneği içerir. O kısım yasa dışı kullanıma açık olduğu için yazılmadı.
Bilgi toplama adımları (hepsi pasif ya da tek bağlantılık, siteyi yormaz):
  dns      A/AAAA/MX/NS/TXT/CNAME kayıtları (Cloudflare DNS-over-HTTPS), ters DNS
  http     Yönlendirme zinciri, sunucu yazılımı, güvenlik başlıkları (eksik olanlar işaretlenir)
  tls      Sertifika: kime verildi, veren, geçerlilik, kalan gün, alternatif adlar, TLS sürümü
  robots   robots.txt ve site haritası
  port     Yaygın portlara bağlantı denemesi
  konum    IP'nin ülke/şehir/İSS bilgisi
  whois    Alan adı kaydı (kayıt firması, oluşturma/bitiş tarihi)
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import os
import re
import socket
import ssl
import sys
from urllib.parse import urljoin, urlsplit, quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak  # noqa: E402
from ortak import R, bilgi, hata, tamam, uyari  # noqa: E402

PORTLAR = {21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "dns", 80: "http", 110: "pop3", 143: "imap",
           443: "https", 465: "smtps", 587: "smtp-gönderim", 993: "imaps", 995: "pop3s", 1433: "mssql",
           2082: "cpanel", 2083: "cpanel-ssl", 3306: "mysql", 3389: "rdp", 5432: "postgresql", 6379: "redis",
           8080: "http-alt", 8443: "https-alt", 8888: "http-alt", 9200: "elasticsearch", 27017: "mongodb"}
GUVENLIK = {
    "strict-transport-security": "HSTS — tarayıcıyı hep HTTPS kullanmaya zorlar",
    "content-security-policy": "CSP — XSS'e karşı hangi betiklerin çalışacağını sınırlar",
    "x-frame-options": "Tıklama sahtekârlığına (clickjacking) karşı",
    "x-content-type-options": "MIME türü tahminini kapatır",
    "referrer-policy": "Başka sitelere giden adres bilgisini sınırlar",
    "permissions-policy": "Kamera/mikrofon/konum gibi izinleri sınırlar",
}
DNS_TURLERI = ["A", "AAAA", "CNAME", "MX", "NS", "TXT"]


def baslik(m):
    print("\n%s%s── %s %s%s" % (R["k"], R["mavi"], m, "─" * max(3, 50 - len(m)), R["s"]))


def satir(k, v, g=22):
    print("  %s%s%s %s" % (R["yesil"], k.ljust(g), R["s"], v))


def hedef_coz(h):
    if "://" not in h:
        h = "https://" + h
    u = urlsplit(h)
    if not u.hostname:
        hata("Geçersiz adres.")
    return u.hostname.lower(), h


# ------------------------------------------------------------------ dns

def doh(ad, tur):
    url = "https://cloudflare-dns.com/dns-query?name=%s&type=%s" % (quote(ad), tur)
    try:
        durum, _, govde = ortak.http_get(url, basliklar={"Accept": "application/dns-json"}, sure=10)
    except ssl.SSLCertVerificationError:  # eksik CA paketi: yalnızca bilgi amaçlı, doğrulamasız dene
        durum, _, govde = ortak.http_get(url, basliklar={"Accept": "application/dns-json"}, sure=10, dogrula=False)
    if durum != 200:
        return []
    return [c.get("data", "") for c in json.loads(govde).get("Answer", []) if c.get("type") == {
        "A": 1, "AAAA": 28, "CNAME": 5, "MX": 15, "NS": 2, "TXT": 16}[tur]]


def adim_dns(host, sonuc):
    baslik("DNS kayıtları")
    try:
        ipler = sorted({a[4][0] for a in socket.getaddrinfo(host, None)})
    except OSError:
        ipler = []
    sonuc["ipler"] = ipler
    with cf.ThreadPoolExecutor(6) as h:
        kayitlar = dict(zip(DNS_TURLERI, h.map(lambda t: _guvenli(doh, host, t) or [], DNS_TURLERI)))
    if not ipler and not any(kayitlar.values()):
        uyari("Alan adı çözülemedi.")
        return
    for t in DNS_TURLERI:
        for d in kayitlar[t]:
            satir(t, d[:110], 6)
    if not kayitlar["A"] and ipler:
        for ip in ipler:
            satir("IP", ip, 6)
    sonuc["dns"] = kayitlar
    for ip in ipler[:4]:
        try:
            satir("Ters DNS", "%s → %s" % (ip, socket.gethostbyaddr(ip)[0]), 10)
        except OSError:
            pass
    txt = " ".join(kayitlar["TXT"]).lower()
    if "v=spf1" not in txt and kayitlar["MX"]:
        uyari("SPF kaydı yok: alan adı adına sahte e-posta gönderilmesi kolaylaşır.")
    cdn = {"cloudflare": "Cloudflare", "akamai": "Akamai", "fastly": "Fastly", "cloudfront": "Amazon CloudFront"}
    for k, ad in cdn.items():
        if k in " ".join(kayitlar["NS"] + kayitlar["CNAME"]).lower():
            bilgi("%s arkasında görünüyor: gerçek sunucu IP'si gizli olabilir." % ad)


def _guvenli(f, *a):
    try:
        return f(*a)
    except Exception:
        return None


# ------------------------------------------------------------------ http

def adim_http(url, sonuc):
    baslik("HTTP")
    zincir, simdiki, hd = [], url, {}
    dogrula = True
    for _ in range(10):
        try:
            durum, hd, _ = ortak.http_get(simdiki, sure=15, govde_siniri=65536, dogrula=dogrula)
        except ssl.SSLCertVerificationError as e:
            uyari("Sertifika doğrulanamadı (%s); doğrulamasız devam ediliyor." % e.verify_message)
            dogrula = False
            continue
        except (OSError, ssl.SSLError, ConnectionError) as e:
            if not zincir and simdiki.startswith("https://"):
                uyari("HTTPS bağlantısı kurulamadı (%s); HTTP deneniyor." % e)
                simdiki = "http://" + simdiki[8:]
                continue
            uyari("Bağlantı hatası: %s" % e)
            return
        zincir.append((durum, simdiki))
        if durum in (301, 302, 303, 307, 308) and hd.get("location"):
            simdiki = urljoin(simdiki, hd["location"])
            continue
        break
    for d, u in zincir:
        renk = R["yesil"] if d < 300 else R["sari"] if d < 400 else R["kirmizi"]
        print("  %s%d%s %s" % (renk, d, R["s"], u))
    sonuc["http"] = {"zincir": zincir, "basliklar": hd}
    if zincir and zincir[0][1].startswith("http://") and not zincir[-1][1].startswith("https://"):
        uyari("Site HTTPS'e yönlendirmiyor.")
    for k in ("server", "x-powered-by", "via", "x-aspnet-version", "x-generator", "cf-ray"):
        if k in hd:
            satir(k, hd[k])
    print()
    for k, acik in GUVENLIK.items():
        if k in hd:
            print("  %s✔%s %-28s %s" % (R["yesil"], R["s"], k, R["gri"] + hd[k][:60] + R["s"]))
        else:
            print("  %s✘%s %-28s %s" % (R["kirmizi"], R["s"], k, R["gri"] + "eksik — " + acik + R["s"]))
    cerez = hd.get("set-cookie")
    if cerez:
        eksik = [b for b in ("secure", "httponly", "samesite") if b not in cerez.lower()]
        if eksik:
            uyari("Çerezde eksik bayrak: %s" % ", ".join(eksik))


# ------------------------------------------------------------------ tls

def adim_tls(host, sonuc, port=443):
    baslik("TLS sertifikası")
    try:
        s = socket.create_connection((host, port), timeout=10)
        bag = ssl.create_default_context().wrap_socket(s, server_hostname=host)
        dogrulandi = True
    except ssl.SSLCertVerificationError as e:
        uyari("Sertifika doğrulanamadı: %s" % e.verify_message)
        c = ssl.create_default_context()
        c.check_hostname = False
        c.verify_mode = ssl.CERT_NONE
        bag = c.wrap_socket(socket.create_connection((host, port), timeout=10), server_hostname=host)
        dogrulandi = False
    except OSError as e:
        uyari("Port %d'e TLS bağlantısı kurulamadı: %s" % (port, e))
        return
    with bag:
        sert = bag.getpeercert() if dogrulandi else {}
        surum, sifre = bag.version(), bag.cipher()
        if not dogrulandi:
            satir("Sürüm / şifre", "%s / %s" % (surum, sifre[0]))
            uyari("Doğrulanmayan sertifikanın ayrıntısı gösterilmiyor (kendinden imzalı ya da süresi geçmiş olabilir).")
            return
    ad = lambda alan: ", ".join("%s=%s" % kv for rdn in sert.get(alan, ()) for kv in rdn)
    bitis = datetime.datetime.strptime(sert["notAfter"], "%b %d %H:%M:%S %Y %Z")
    kalan = (bitis - datetime.datetime.utcnow()).days
    satir("Kime", ad("subject"))
    satir("Veren", ad("issuer"))
    satir("Geçerlilik", "%s → %s" % (sert["notBefore"], sert["notAfter"]))
    satir("Kalan gün", ((R["kirmizi"] if kalan < 15 else R["yesil"]) + str(kalan) + R["s"]))
    sanlar = [v for t, v in sert.get("subjectAltName", ()) if t == "DNS"]
    satir("Alternatif adlar", ", ".join(sanlar[:12]) + (" (+%d)" % (len(sanlar) - 12) if len(sanlar) > 12 else ""))
    satir("Sürüm / şifre", "%s / %s (%d bit)" % (surum, sifre[0], sifre[2]))
    sonuc["tls"] = {"kime": ad("subject"), "veren": ad("issuer"), "bitis": sert["notAfter"], "kalan_gun": kalan,
                    "sanlar": sanlar, "surum": surum}
    if any(s_.startswith("*.") for s_ in sanlar):
        bilgi("Joker sertifika: alt alan adlarını bulmak için xsubfind3r'ı dene.")


# ------------------------------------------------------------------ robots

def adim_robots(url, sonuc):
    baslik("robots.txt")
    zincir = sonuc.get("http", {}).get("zincir")
    u = urlsplit(zincir[-1][1] if zincir else url)  # yönlendirme sonrası asıl adres (ör. www.)
    try:
        durum, _, govde = ortak.http_get("%s://%s/robots.txt" % (u.scheme, u.netloc), sure=10, govde_siniri=200000, dogrula=False)
    except (OSError, ConnectionError, ssl.SSLError) as e:
        uyari("Alınamadı: %s" % e)
        return
    if durum != 200:
        print("  robots.txt yok (HTTP %d)." % durum)
        return
    m = govde.decode("utf-8", "replace")
    yasak = re.findall(r"(?im)^\s*disallow:\s*(\S+)", m)
    harita = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", m)
    satir("Yasaklı yollar", "%d adet" % len(yasak))
    for y in yasak[:25]:
        print("    " + y)
    if len(yasak) > 25:
        print("    %s… +%d%s" % (R["gri"], len(yasak) - 25, R["s"]))
    for h in harita:
        satir("Site haritası", h)
    sonuc["robots"] = {"yasak": yasak, "harita": harita}


# ------------------------------------------------------------------ port

def adim_port(host, sonuc, ipler=None):
    baslik("Yaygın portlar")
    ip = (ipler or [None])[0] or _guvenli(socket.gethostbyname, host)
    if not ip:
        uyari("IP bulunamadı.")
        return

    def dene(p):
        s = socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET)
        s.settimeout(1.5)
        try:
            return p if s.connect_ex((ip, p)) == 0 else None
        except OSError:
            return None
        finally:
            s.close()

    with cf.ThreadPoolExecutor(32) as h:
        acik = [p for p in h.map(dene, PORTLAR) if p]
    for p in acik:
        satir("%d/tcp" % p, PORTLAR[p], 10)
    if not acik:
        print("  Açık port bulunamadı (güvenlik duvarı olabilir).")
    riskli = [p for p in acik if p in (21, 23, 1433, 3306, 3389, 5432, 6379, 9200, 27017)]
    if riskli:
        uyari("İnternete açık olmaması gereken servis(ler): %s" % ", ".join("%d/%s" % (p, PORTLAR[p]) for p in riskli))
    print("%s  Ayrıntılı tarama için Nmap'i kullan (-sV ile sürüm tespiti).%s" % (R["gri"], R["s"]))
    sonuc["portlar"] = acik


# ------------------------------------------------------------------ konum / whois

def adim_konum(host, sonuc, ipler=None):
    baslik("IP konumu")
    ip = (ipler or [None])[0] or _guvenli(socket.gethostbyname, host)
    try:
        v = ortak.ip_konum(ip or host)
    except (OSError, ValueError, ConnectionError) as e:
        uyari("Sorgu başarısız: %s" % e)
        return
    ortak.ip_konum_yaz(v)
    sonuc["konum"] = v


def whois_sorgu(sunucu, sorgu):
    s = socket.create_connection((sunucu, 43), timeout=10)
    s.sendall((sorgu + "\r\n").encode())
    v = b""
    while True:
        p = s.recv(8192)
        if not p:
            break
        v += p
    s.close()
    return v.decode("utf-8", "replace")


def adim_whois(host, sonuc):
    baslik("WHOIS")
    parcalar = host.split(".")
    alan = ".".join(parcalar[-3:] if len(parcalar) > 2 and parcalar[-2] in ("com", "org", "net", "gov", "edu", "co", "gen", "web") else parcalar[-2:])
    try:
        iana = whois_sorgu("whois.iana.org", alan.split(".")[-1])
        m = re.search(r"(?im)^whois:\s*(\S+)", iana)
        if not m:
            uyari("Bu uzantı için WHOIS sunucusu bulunamadı.")
            return
        metin = whois_sorgu(m.group(1), alan)
        m2 = re.search(r"(?im)^\s*registrar whois server:\s*(\S+)", metin)
        if m2 and m2.group(1).lower() != m.group(1).lower():
            metin = _guvenli(whois_sorgu, m2.group(1), alan) or metin
    except OSError as e:
        uyari("WHOIS bağlantısı kurulamadı: %s" % e)
        return
    alanlar = [("Alan adı", r"domain name"), ("Kayıt firması", r"registrar"), ("Oluşturma", r"creation date|created( on)?"),
               ("Güncelleme", r"updated date|last updated"), ("Bitiş", r"expir\w* date|registry expiry date|expires( on)?"),
               ("Durum", r"domain status|status"), ("Ad sunucuları", r"name server|nserver")]
    bulunan = {}
    for ad, desen in alanlar:
        degerler = []
        for mm in re.finditer(r"(?im)^\s*(?:%s)\s*:\s*(.+)$" % desen, metin):
            d = mm.group(0).split(":", 1)[1].strip()
            if d and d not in degerler:
                degerler.append(d)
        if degerler:
            bulunan[ad] = degerler
            satir(ad, ", ".join(degerler[:4]) if ad in ("Durum", "Ad sunucuları") else degerler[0], 15)
    if not bulunan:
        print("\n".join("  " + s for s in metin.strip().splitlines()[:30]))
    sonuc["whois"] = bulunan


ADIMLAR = ["dns", "http", "tls", "robots", "port", "konum", "whois"]


def main():
    p = argparse.ArgumentParser(description="Site bilgi toplama (Webspoilt'in Termux karşılığı, DDoS içermez)")
    p.add_argument("hedef", help="Alan adı ya da adres (ör. example.com)")
    p.add_argument("-a", "--adimlar", nargs="+", choices=ADIMLAR, help="Yalnızca bu adımlar (varsayılan: hepsi)")
    p.add_argument("--port-yok", action="store_true", help="Port denemesini atla")
    p.add_argument("-o", "--cikti", help="Sonuçları JSON dosyasına kaydet")
    a = p.parse_args()
    host, url = hedef_coz(a.hedef)
    adimlar = a.adimlar or [x for x in ADIMLAR if not (a.port_yok and x == "port")]
    sonuc = {"hedef": host}
    bilgi("Hedef: %s · adımlar: %s" % (host, ", ".join(adimlar)))
    print("%s  Yalnızca kendi siten ya da izin aldığın siteler için kullan.%s" % (R["gri"], R["s"]))
    for x in adimlar:
        try:
            if x == "dns":
                adim_dns(host, sonuc)
            elif x == "http":
                adim_http(url, sonuc)
            elif x == "tls":
                adim_tls(host, sonuc)
            elif x == "robots":
                adim_robots(url, sonuc)
            elif x == "port":
                adim_port(host, sonuc, sonuc.get("ipler"))
            elif x == "konum":
                adim_konum(host, sonuc, sonuc.get("ipler"))
            elif x == "whois":
                adim_whois(host, sonuc)
        except KeyboardInterrupt:
            print()
            break
        except Exception as e:  # bir adımın hatası diğerlerini durdurmasın
            uyari("%s adımı başarısız: %s" % (x, e))
    if a.cikti:
        with open(a.cikti, "w", encoding="utf-8") as f:
            json.dump(sonuc, f, ensure_ascii=False, indent=2, default=str)
        tamam("Kaydedildi: %s" % os.path.abspath(a.cikti))
    print()
    tamam("Bitti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
