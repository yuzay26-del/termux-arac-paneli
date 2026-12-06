#!/usr/bin/env python3
"""agtara — NetProbe'un Termux (root'suz) karşılığı: yerel ağdaki cihazları bulur.

NetProbe scapy ile ham ARP paketi gönderir; Android'de bu root ister. agtara aynı bilgiyi
root'suz yollarla toplar:
  1. TCP yoklaması: yaygın portlara bağlanmayı dener. Bağlantı kurulursa ya da cihaz
     "reddedildi" (RST) diye yanıt verirse cihaz ayaktadır. Açık portlar da not edilir.
  2. Ping: TCP'ye yanıt vermeyen cihazlar için (Android'in ping'i root istemez).
  3. Ad ve MAC: NetBIOS ad sorgusu (UDP 137, Windows/Samba — yanıtta MAC adresi de gelir),
     mDNS ters sorgu (UDP 5353, telefonlar/Apple/yazıcılar), ters DNS ve okunabiliyorsa ARP tablosu.
  4. Üretici: MAC'in ilk 3 baytından (Wireshark 'manuf' veritabanı, bir kez indirilir).
NetProbe'daki gibi canlı izleme (-l), üretici (-m) ve IP aralığı (-r) süzgeci, dosyaya kayıt (-o) var.
"""
import argparse
import concurrent.futures as cf
import csv
import errno
import ipaddress
import json
import os
import random
import re
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak  # noqa: E402
from ortak import R, bilgi, hata, tamam, uyari  # noqa: E402

PORTLAR = {
    80: "http", 443: "https", 22: "ssh", 445: "smb", 139: "netbios", 53: "dns", 8080: "http-alt",
    62078: "iphone-sync", 7000: "airplay", 8008: "chromecast", 8009: "chromecast", 554: "rtsp/kamera",
    5555: "adb", 9100: "yazıcı", 631: "ipp/yazıcı", 3389: "rdp", 8443: "https-alt", 23: "telnet",
    21: "ftp", 1900: "upnp", 49152: "upnp", 5000: "upnp/nas", 8000: "http-alt",
}
MANUF_URL = "https://www.wireshark.org/download/automated/data/manuf"
MANUF = os.path.join(ortak.ONBELLEK, "manuf")


# ------------------------------------------------------------------ hedefler

def yerel_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))       # paket gönderilmez; yalnızca hangi arayüzün kullanılacağı seçilir
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def hedefleri_coz(liste):
    ipler = []
    for h in liste:
        h = h.strip()
        m = re.match(r"^(\d+\.\d+\.\d+\.)(\d+)-(\d+)$", h)
        if m:
            ipler += ["%s%d" % (m.group(1), i) for i in range(int(m.group(2)), int(m.group(3)) + 1)]
        elif "/" in h:
            ag = ipaddress.ip_network(h, strict=False)
            if ag.num_addresses > 4096:
                hata("%s çok büyük (%d adres). En fazla /20 tara." % (h, ag.num_addresses))
            ipler += [str(i) for i in ag.hosts()]
        else:
            ipler.append(socket.gethostbyname(h))
    gorulen, sonuc = set(), []
    for i in ipler:
        if i not in gorulen:
            gorulen.add(i)
            sonuc.append(i)
    return sonuc


# ------------------------------------------------------------------ yoklamalar

def tcp_yokla(ip, port, sure):
    """'acik' | 'kapali' (RST = cihaz ayakta) | None (yanıt yok)"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(sure)
    try:
        kod = s.connect_ex((ip, port))
    except (socket.timeout, OSError):
        return None
    finally:
        s.close()
    if kod == 0:
        return "acik"
    if kod == errno.ECONNREFUSED:
        return "kapali"
    return None


def ping(ip, sure=1):
    try:
        return subprocess.call(["ping", "-c", "1", "-W", str(int(max(1, sure))), ip],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=sure + 2) == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def netbios(ip, sure=0.8):
    """NBSTAT sorgusu: (bilgisayar adı, MAC) ya da (None, None)."""
    ad = b"*" + b"\x00" * 15
    kod = b"".join(bytes([0x41 + (c >> 4), 0x41 + (c & 0xF)]) for c in ad)
    paket = struct.pack(">HHHHHH", random.randint(0, 65535), 0, 1, 0, 0, 0) + b"\x20" + kod + b"\x00" + struct.pack(">HH", 0x21, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(sure)
    try:
        s.sendto(paket, (ip, 137))
        v, _ = s.recvfrom(2048)
    except OSError:
        return None, None
    finally:
        s.close()
    try:
        i = 12 + 34 + 10
        sayi = v[i]
        i += 1
        isim = None
        for _ in range(sayi):
            n = v[i:i + 15].decode("ascii", "replace").strip()
            ek, bayrak = v[i + 15], struct.unpack(">H", v[i + 16:i + 18])[0]
            if ek == 0 and not bayrak & 0x8000 and not isim:
                isim = n
            i += 18
        mac = ":".join("%02x" % b for b in v[i:i + 6])
        if mac == "00:00:00:00:00:00":
            mac = None
        return isim, mac
    except (IndexError, struct.error):
        return None, None


def _dns_ad_oku(v, i):
    etiketler, atladi, son = [], False, i
    for _ in range(60):
        n = v[i]
        if n == 0:
            i += 1
            break
        if n & 0xC0 == 0xC0:
            if not atladi:
                son = i + 2
            i = ((n & 0x3F) << 8) | v[i + 1]
            atladi = True
            continue
        etiketler.append(v[i + 1:i + 1 + n].decode("utf-8", "replace"))
        i += 1 + n
    return ".".join(etiketler), (son if atladi else i)


def mdns_ad(ip, sure=0.8):
    """Cihazın kendisine mDNS PTR sorgusu (tek yayın 'legacy unicast')."""
    ters = ".".join(reversed(ip.split("."))) + ".in-addr.arpa"
    soru = b"".join(bytes([len(p)]) + p.encode() for p in ters.split(".")) + b"\x00" + struct.pack(">HH", 12, 1)
    paket = struct.pack(">HHHHHH", random.randint(0, 65535), 0, 1, 0, 0, 0) + soru
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(sure)
    try:
        s.sendto(paket, (ip, 5353))
        v, _ = s.recvfrom(4096)
        an = struct.unpack(">H", v[6:8])[0]
        if not an:
            return None
        _, i = _dns_ad_oku(v, 12)
        i += 4
        _, i = _dns_ad_oku(v, i)
        tur = struct.unpack(">H", v[i:i + 2])[0]
        i += 10
        if tur != 12:
            return None
        ad, _ = _dns_ad_oku(v, i)
        return ad.rstrip(".") or None
    except (OSError, IndexError, struct.error):
        return None
    finally:
        s.close()


def ters_dns(ip):
    try:
        ad = socket.gethostbyaddr(ip)[0]
        return None if ad == ip else ad
    except OSError:
        return None


def arp_tablosu():
    """/proc/net/arp okunabiliyorsa (Android 10+ genelde engeller) {ip: mac}."""
    tablo = {}
    try:
        with open("/proc/net/arp") as f:
            next(f)
            for satir in f:
                p = satir.split()
                if len(p) >= 4 and p[3] != "00:00:00:00:00:00":
                    tablo[p[0]] = p[3].lower()
    except (OSError, StopIteration):
        pass
    if not tablo:
        try:
            cikti = subprocess.run(["ip", "neigh"], capture_output=True, text=True, timeout=3).stdout
            for m in re.finditer(r"^(\d+\.\d+\.\d+\.\d+) .*lladdr ([0-9a-f:]{17})", cikti, re.M):
                tablo[m.group(1)] = m.group(2)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return tablo


# ------------------------------------------------------------------ üretici

_URETICI = None


def uretici_yukle():
    global _URETICI
    if _URETICI is not None:
        return _URETICI
    _URETICI = {}
    if not os.path.isfile(MANUF):
        return _URETICI
    with open(MANUF, encoding="utf-8", errors="replace") as f:
        for satir in f:
            if not satir.strip() or satir.startswith("#"):
                continue
            p = satir.rstrip("\n").split("\t")
            if len(p) < 2:
                continue
            onek = p[0].split("/")[0].lower().replace("-", ":")
            uzun = p[2] if len(p) > 2 and p[2] else p[1]
            _URETICI[onek[:8]] = uzun.strip()
    return _URETICI


def uretici(mac):
    if not mac:
        return None
    return uretici_yukle().get(mac.lower()[:8])


def uretici_indir():
    os.makedirs(ortak.ONBELLEK, exist_ok=True)
    bilgi("Üretici veritabanı indiriliyor (~2 MB)…")
    durum, _, govde = ortak.http_get(MANUF_URL, sure=60, govde_siniri=20_000_000)
    if durum != 200 or len(govde) < 100000:
        hata("İndirilemedi (HTTP %s)." % durum)
    with open(MANUF, "wb") as f:
        f.write(govde)
    tamam("Kaydedildi: %s" % MANUF)


# ------------------------------------------------------------------ tarama

def tara(ipler, a):
    portlar = list(PORTLAR) if not a.hizli else [80, 443, 22, 445, 62078, 8080, 53, 8008]
    cihazlar = {}
    isler = [(ip, p) for ip in ipler for p in portlar]
    with cf.ThreadPoolExecutor(max_workers=a.esz) as h:
        for (ip, p), sonuc in zip(isler, h.map(lambda ip_p: tcp_yokla(ip_p[0], ip_p[1], a.zaman), isler)):
            if sonuc:
                c = cihazlar.setdefault(ip, {"ip": ip, "portlar": [], "yontem": "tcp"})
                if sonuc == "acik":
                    c["portlar"].append(p)
    if not a.ping_yok:
        kalan = [ip for ip in ipler if ip not in cihazlar]
        with cf.ThreadPoolExecutor(max_workers=64) as h:
            for ip, ok in zip(kalan, h.map(ping, kalan)):
                if ok:
                    cihazlar[ip] = {"ip": ip, "portlar": [], "yontem": "ping"}
    arp = arp_tablosu()
    for ip, mac in arp.items():
        if ip in ipler and ip not in cihazlar:
            cihazlar[ip] = {"ip": ip, "portlar": [], "yontem": "arp"}

    def ayrinti(c):
        ip = c["ip"]
        nb_ad, nb_mac = netbios(ip)
        c["mac"] = arp.get(ip) or nb_mac
        c["ad"] = nb_ad or mdns_ad(ip) or ters_dns(ip)
        c["uretici"] = uretici(c["mac"])
        return c

    with cf.ThreadPoolExecutor(max_workers=32) as h:
        list(h.map(ayrinti, cihazlar.values()))
    return cihazlar


def suz(cihazlar, a):
    sonuc = list(cihazlar.values())
    if a.uretici:
        q = a.uretici.lower()
        sonuc = [c for c in sonuc if c.get("uretici") and q in c["uretici"].lower()]
    if a.ip_araligi:
        ag = ipaddress.ip_network(a.ip_araligi, strict=False)
        sonuc = [c for c in sonuc if ipaddress.ip_address(c["ip"]) in ag]
    return sorted(sonuc, key=lambda c: tuple(int(x) for x in c["ip"].split(".")))


def yazdir(liste, yerel, gecmis=None):
    satirlar = []
    for c in liste:
        isaret = ""
        if gecmis is not None:
            g = gecmis.get(c["ip"])
            if g and g.get("yeni"):
                isaret = R["yesil"] + "YENİ " + R["s"]
        portlar = ", ".join("%d/%s" % (p, PORTLAR.get(p, "?")) for p in c["portlar"][:6])
        satirlar.append([
            isaret + c["ip"] + (R["mavi"] + " (bu telefon)" + R["s"] if c["ip"] == yerel else ""),
            c.get("ad") or R["gri"] + "-" + R["s"],
            c.get("mac") or R["gri"] + "-" + R["s"],
            (c.get("uretici") or R["gri"] + "-" + R["s"])[:30],
            portlar or R["gri"] + c["yontem"] + R["s"],
        ])
    ortak.tablo(satirlar, ["IP", "Ad", "MAC", "Üretici", "Açık portlar / bulunma yolu"])


def kaydet(liste, yol):
    if yol.lower().endswith(".csv"):
        with open(yol, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ip", "ad", "mac", "uretici", "acik_portlar", "yontem"])
            for c in liste:
                w.writerow([c["ip"], c.get("ad") or "", c.get("mac") or "", c.get("uretici") or "",
                            " ".join(map(str, c["portlar"])), c["yontem"]])
    else:
        with open(yol, "w", encoding="utf-8") as f:
            json.dump(liste, f, ensure_ascii=False, indent=2)
    tamam("Sonuçlar kaydedildi: %s" % os.path.abspath(yol))


def main():
    p = argparse.ArgumentParser(description="Yerel ağ cihaz tarayıcı (NetProbe'un root'suz Termux karşılığı)")
    p.add_argument("-t", "--hedef", nargs="+", help="IP, CIDR ya da aralık (ör. 192.168.1.0/24, 192.168.1.10-50). Boşsa telefonun /24 ağı")
    p.add_argument("-l", "--canli", action="store_true", help="Canlı izleme: ağa katılan/ayrılan cihazları sürekli göster")
    p.add_argument("-s", "--aralik", type=int, default=15, help="Canlı izlemede tarama aralığı (sn, varsayılan 15)")
    p.add_argument("-o", "--cikti", help="Sonuçları kaydet (.json ya da .csv)")
    p.add_argument("-m", "--uretici", help="Üreticiye göre süz (ör. Apple, Samsung)")
    p.add_argument("-r", "--ip-araligi", help="IP aralığına göre süz (ör. 192.168.1.0/28)")
    p.add_argument("--hizli", action="store_true", help="Daha az port yokla (daha hızlı, biraz daha az isabet)")
    p.add_argument("--ping-yok", action="store_true", help="Ping yoklamasını atla")
    p.add_argument("--zaman", type=float, default=0.6, help="Port başına bekleme (sn)")
    p.add_argument("--esz", type=int, default=300, help="Eşzamanlı yoklama sayısı")
    p.add_argument("--uretici-indir", action="store_true", help="MAC üretici veritabanını indir/güncelle")
    a = p.parse_args()

    if a.uretici_indir:
        uretici_indir()
        if not a.hedef and not a.canli:
            return 0
    yerel = yerel_ip()
    if not a.hedef:
        if not yerel:
            hata("Telefonun yerel IP'si bulunamadı. Wi-Fi'a bağlı mısın? -t ile hedef ver.")
        a.hedef = [str(ipaddress.ip_network(yerel + "/24", strict=False))]
    ipler = hedefleri_coz(a.hedef)
    if not os.path.isfile(MANUF):
        uyari("Üretici veritabanı yok; üretici sütunu boş kalır. İndirmek için: --uretici-indir")
    bilgi("Bu telefon: %s · taranacak: %s (%d adres)" % (yerel or "?", ", ".join(a.hedef), len(ipler)))

    if not a.canli:
        t0 = time.time()
        liste = suz(tara(ipler, a), a)
        yazdir(liste, yerel)
        tamam("%d cihaz bulundu (%.1f sn)." % (len(liste), time.time() - t0))
        if not any(c.get("mac") for c in liste):
            print("%sMAC çoğu cihazda görünmez: Android, uygulamaların ARP tablosunu okumasını engeller. "
                  "MAC yalnızca NetBIOS'a yanıt veren (Windows/Samba) cihazlardan gelir.%s" % (R["gri"], R["s"]))
        if a.cikti:
            kaydet(liste, a.cikti)
        return 0

    gecmis = {}
    tur = 0
    try:
        while True:
            tur += 1
            simdi = time.time()
            bulunan = {c["ip"]: c for c in suz(tara(ipler, a), a)}
            for ip, c in bulunan.items():
                if ip in gecmis:
                    gecmis[ip].update(c, yeni=False, son=simdi)
                else:
                    gecmis[ip] = dict(c, ilk=simdi, son=simdi, yeni=tur > 1)
            ayrilan = [g for ip, g in gecmis.items() if ip not in bulunan]
            print("\x1b[2J\x1b[H", end="")
            print("%sCanlı izleme%s · tur %d · %s · her %d sn · durdurmak için ■ Durdur" %
                  (R["k"], R["s"], tur, time.strftime("%H:%M:%S"), a.aralik))
            yazdir(sorted(bulunan.values(), key=lambda c: tuple(int(x) for x in c["ip"].split("."))), yerel, gecmis)
            if ayrilan:
                print("\n%sAyrılan / yanıt vermeyen:%s %s" % (R["kirmizi"], R["s"],
                      ", ".join("%s (%s)" % (g["ip"], time.strftime("%H:%M", time.localtime(g["son"]))) for g in ayrilan)))
            tamam("%d cihaz çevrimiçi." % len(bulunan))
            if a.cikti:
                kaydet(list(gecmis.values()), a.cikti)
            time.sleep(max(3, a.aralik))
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
