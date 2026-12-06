#!/usr/bin/env python3
"""trafik — Deluder'ın Termux (root'suz) karşılığı: bir programın ağ trafiğini canlı izler.

Deluder Frida ile çalışan bir sürece bağlanır (root ister). trafik iki root'suz yol sunar:

  calistir -- <komut>   Programı kanca.so (LD_PRELOAD) ile başlatır. send/recv/sendto/recvfrom ve
                        SSL_read/SSL_write çağrıları yakalanır; HTTPS trafiği ŞİFRESİ ÇÖZÜLMÜŞ görünür.
                        Termux'taki curl, wget, python, git, nmap gibi programlarla çalışır.
                        Android uygulamalarını (APK) izleyemez.
  vekil                 Araya giren TCP vekili (Deluder'ın proxy modu): istemci → bu port → hedef.
                        Geçen her baytı kaydeder. Şifreli (TLS) trafik şifreli görünür.
"""
import argparse
import datetime
import ipaddress
import json
import os
import select
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak  # noqa: E402
from ortak import R, bilgi, hata, tamam, uyari  # noqa: E402

BURA = os.path.dirname(os.path.abspath(__file__))
KAYNAK = os.path.join(BURA, "kanca.c")
KUTUPHANE = os.path.join(ortak.ONBELLEK, "kanca.so")
BASLIK = struct.Struct("<IIiBBHHBB16s")
SIHIR = 0x41434E4B
_kilit = threading.Lock()


def derle(zorla=False):
    if not zorla and os.path.isfile(KUTUPHANE) and os.path.getmtime(KUTUPHANE) >= os.path.getmtime(KAYNAK):
        return KUTUPHANE
    derleyici = shutil.which("clang") or shutil.which("cc") or shutil.which("gcc")
    if not derleyici:
        hata("C derleyicisi yok. Kur: pkg install clang")
    os.makedirs(ortak.ONBELLEK, exist_ok=True)
    bilgi("kanca.so derleniyor…")
    r = subprocess.run([derleyici, "-shared", "-fPIC", "-O2", "-o", KUTUPHANE, KAYNAK, "-ldl"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr)
        hata("Derleme başarısız.")
    tamam("Derlendi: %s" % KUTUPHANE)
    return KUTUPHANE


# ------------------------------------------------------------------ gösterim

def yazdirilabilir_mi(v):
    if not v:
        return True
    try:
        m = v.decode("utf-8")
    except UnicodeDecodeError:
        return False
    iyi = sum(1 for c in m if c.isprintable() or c in "\r\n\t")
    return iyi / max(1, len(m)) > 0.9


def hexdump(v, sinir):
    satirlar = []
    for i in range(0, min(len(v), sinir), 16):
        p = v[i:i + 16]
        hx = " ".join("%02x" % b for b in p)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in p)
        satirlar.append("  %s%06x%s  %-47s  %s" % (R["gri"], i, R["s"], hx, asc))
    return "\n".join(satirlar)


def goster(kayit, veri, a):
    yon_ok = R["yesil"] + "↑ GİDEN " if kayit["yon"] == "giden" else R["mor"] + "↓ GELEN "
    tur = (R["sari"] + " TLS-çözülmüş" + R["s"]) if kayit["tur"] == "ssl" else ""
    karsi = kayit.get("karsi") or "?"
    surec = "" if kayit["pid"] == "-" else " %s(pid %s, fd %s)%s %s" % (R["gri"], kayit["pid"], kayit["fd"], R["s"], kayit.get("surec", ""))
    ust = "%s %s%s %s%s%s · %d bayt" % (kayit["zaman"][11:23], yon_ok, R["s"], karsi, surec, tur, len(veri))
    with _kilit:
        print(ust, flush=True)
        if a.sessiz:
            return
        if yazdirilabilir_mi(veri) and not a.hex:
            m = veri.decode("utf-8", "replace")
            kes = m[:a.en_fazla]
            for satir in kes.splitlines() or [""]:
                print("  " + satir)
            if len(m) > a.en_fazla:
                print("  %s… (+%d karakter)%s" % (R["gri"], len(m) - a.en_fazla, R["s"]))
        else:
            print(hexdump(veri, a.en_fazla))
            if len(veri) > a.en_fazla:
                print("  %s… (+%d bayt)%s" % (R["gri"], len(veri) - a.en_fazla, R["s"]))


def kaydet_dosya(f, kayit, veri):
    if f:
        d = dict(kayit, veri_hex=veri.hex(), metin=veri.decode("utf-8", "replace") if yazdirilabilir_mi(veri) else None)
        f.write(json.dumps(d, ensure_ascii=False) + "\n")
        f.flush()


def surec_adi(pid, onbellek={}):
    if pid not in onbellek:
        try:
            with open("/proc/%d/comm" % pid) as f:
                onbellek[pid] = f.read().strip()
        except OSError:
            onbellek[pid] = ""
    return onbellek[pid]


def zaman():
    return datetime.datetime.now().isoformat(timespec="milliseconds")


# ------------------------------------------------------------------ calistir (LD_PRELOAD)

def cmd_calistir(a):
    if not a.komut:
        hata("İzlenecek komutu ver. Ör: trafik.py calistir -- curl -s https://example.com")
    so = derle()
    ana, cocuk = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    ortam = dict(os.environ)
    ortam["KANCA_FD"] = str(cocuk.fileno())
    onceki = ortam.get("LD_PRELOAD", "")
    ortam["LD_PRELOAD"] = so + (":" + onceki if onceki else "")
    dosya = open(a.kaydet, "a", encoding="utf-8") if a.kaydet else None
    bilgi("İzleniyor: %s" % " ".join(a.komut))
    try:
        p = subprocess.Popen(a.komut, env=ortam, pass_fds=(cocuk.fileno(),))
    except FileNotFoundError:
        hata("Komut bulunamadı: %s" % a.komut[0])
    cocuk.close()
    sayac = {"giden": 0, "gelen": 0, "parca": 0}
    bitis = None
    try:
        while True:
            hazir, _, _ = select.select([ana], [], [], 0.3)
            if hazir:
                try:
                    m = ana.recv(65536)
                except OSError:
                    m = b""
                if not m:
                    break
                if len(m) < BASLIK.size:
                    continue
                sihir, pid, fd, yon, tur, uz, port, aile, _, adres = BASLIK.unpack_from(m)
                if sihir != SIHIR:
                    continue
                veri = m[BASLIK.size:BASLIK.size + uz]
                karsi = None
                if aile == 4:
                    karsi = "%s:%d" % (ipaddress.IPv4Address(adres[:4]), port)
                elif aile == 6:
                    karsi = "[%s]:%d" % (ipaddress.IPv6Address(adres), port)
                if a.port and port not in a.port:
                    continue
                if a.yalniz_tls and tur != 1:
                    continue
                kayit = {"zaman": zaman(), "pid": pid, "surec": surec_adi(pid), "fd": fd,
                         "yon": "giden" if yon == 0 else "gelen", "tur": "ssl" if tur == 1 else "soket", "karsi": karsi}
                sayac[kayit["yon"]] += len(veri)
                sayac["parca"] += 1
                goster(kayit, veri, a)
                kaydet_dosya(dosya, kayit, veri)
            elif p.poll() is not None:
                # Program bitti; alt süreçler soketi tutuyorsa kısa bir süre daha bekle.
                bitis = bitis or time.time()
                if time.time() - bitis > 1.0:
                    break
    except KeyboardInterrupt:
        p.terminate()
    finally:
        ana.close()
        if dosya:
            dosya.close()
    kod = p.wait()
    tamam("Bitti (çıkış kodu %s). %d parça · giden %d bayt · gelen %d bayt" %
          (kod, sayac["parca"], sayac["giden"], sayac["gelen"]))
    if sayac["parca"] == 0:
        uyari("Hiç trafik yakalanmadı. Program statik derlenmiş olabilir ya da read()/write() kullanıyor olabilir "
              "(kanca yalnızca send/recv ve OpenSSL'i yakalar). Go ile yazılmış araçlar (xsubfind3r vb.) izlenemez.")
    if a.kaydet:
        tamam("Kayıt: %s" % os.path.abspath(a.kaydet))
    return kod


# ------------------------------------------------------------------ vekil

def cmd_vekil(a):
    try:
        hh, hp = a.hedef.rsplit(":", 1)
        hp = int(hp)
    except ValueError:
        hata("--hedef host:port biçiminde olmalı (ör. example.com:80)")
    dosya = open(a.kaydet, "a", encoding="utf-8") if a.kaydet else None
    dinle = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    dinle.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    dinle.bind((a.adres, a.dinle))
    dinle.listen(32)
    tamam("Vekil hazır: %s:%d → %s:%d" % (a.adres, a.dinle, hh, hp))
    print("%s  Programı hedef yerine %s:%d adresine bağla. Ör: curl -H 'Host: %s' http://127.0.0.1:%d/%s" %
          (R["gri"], a.adres, a.dinle, hh, a.dinle, R["s"]))

    def aktar(kaynak, hedef, kayit):
        try:
            while True:
                v = kaynak.recv(65536)
                if not v:
                    break
                hedef.sendall(v)
                k = dict(kayit, zaman=zaman())
                goster(k, v, a)
                kaydet_dosya(dosya, k, v)
        except OSError:
            pass
        finally:
            for s in (kaynak, hedef):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def baglanti(istemci, iadr):
        try:
            uzak = socket.create_connection((hh, hp), timeout=15)
            uzak.settimeout(None)
        except OSError as e:
            uyari("Hedefe bağlanılamadı: %s" % e)
            istemci.close()
            return
        bilgi("Yeni bağlantı %s:%d" % iadr)
        ortak_ = {"pid": "-", "fd": "-", "surec": "", "tur": "soket"}
        t1 = threading.Thread(target=aktar, args=(istemci, uzak, dict(ortak_, yon="giden", karsi="%s:%d" % (hh, hp))), daemon=True)
        t2 = threading.Thread(target=aktar, args=(uzak, istemci, dict(ortak_, yon="gelen", karsi="%s:%d" % (hh, hp))), daemon=True)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        istemci.close()
        uzak.close()
        bilgi("Bağlantı kapandı %s:%d" % iadr)

    try:
        while True:
            c, adr = dinle.accept()
            threading.Thread(target=baglanti, args=(c, adr), daemon=True).start()
    except KeyboardInterrupt:
        print()
    return 0


def main():
    p = argparse.ArgumentParser(description="Ağ trafiği izleyici (Deluder'ın root'suz Termux karşılığı)")
    alt = p.add_subparsers(dest="komut_adi", required=True)
    for ad in ("calistir", "vekil"):
        s = alt.add_parser(ad)
        s.add_argument("--hex", action="store_true", help="Metin olsa bile onaltılık (hexdump) göster")
        s.add_argument("--en-fazla", type=int, default=600, help="Parça başına gösterilecek en fazla bayt/karakter")
        s.add_argument("--sessiz", action="store_true", help="Yalnızca başlık satırlarını göster (içerik yok)")
        s.add_argument("-k", "--kaydet", help="Tüm parçaları JSON Lines dosyasına ekle")
        if ad == "calistir":
            s.add_argument("--port", type=int, nargs="*", help="Yalnızca bu uzak portlar (ör. 443 80)")
            s.add_argument("--yalniz-tls", action="store_true", help="Yalnızca şifresi çözülmüş TLS içeriğini göster")
            s.add_argument("--derle", action="store_true", help="kanca.so'yu yeniden derle")
            s.add_argument("komut", nargs=argparse.REMAINDER, help="İzlenecek komut (-- sonrasına yaz)")
        else:
            s.add_argument("--dinle", type=int, default=8888, help="Dinlenecek yerel port (varsayılan 8888)")
            s.add_argument("--adres", default="127.0.0.1", help="Dinlenecek adres (varsayılan 127.0.0.1)")
            s.add_argument("--hedef", required=True, help="Asıl sunucu host:port (ör. example.com:80)")
    a = p.parse_args()
    if a.komut_adi == "calistir":
        if a.derle:
            derle(zorla=True)
        if a.komut and a.komut[0] == "--":
            a.komut = a.komut[1:]
        return cmd_calistir(a)
    return cmd_vekil(a)


if __name__ == "__main__":
    sys.exit(main())
