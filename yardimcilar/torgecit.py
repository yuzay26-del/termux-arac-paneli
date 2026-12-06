#!/usr/bin/env python3
"""torgecit — GhostRoute + IPGhost'un Termux (root'suz) karşılığı.

Orijinal araçlar iptables ile TÜM sistem trafiğini Tor'a yönlendirir ve Tor'u systemd ile
yeniden başlatarak IP değiştirir; bunlar root ister. Android'de root olmadan sistem genelinde
yönlendirme mümkün değildir. Bu betik aynı işi Termux içinde yapar:

  baslat   Kendi torrc'si ile Tor'u başlatır (SocksPort 9050, ControlPort 9051, çerezle kimlik doğrulama)
  durdur   Bu betiğin başlattığı Tor'u kapatır
  durum    Tor çalışıyor mu, trafik gerçekten Tor'dan çıkıyor mu (check.torproject.org)
  ip       Tor çıkış IP'si ve konumu (GhostRoute --ip)
  yeni     Yeni kimlik / yeni çıkış IP'si (GhostRoute --new-ip) — kontrol portundan SIGNAL NEWNYM
  oto      Aralıklarla IP değiştir (GhostRoute --auto, IPGhost)
  kabuk    Tüm komutları Tor'dan geçen bir kabuk açar (torsocks --shell) — "sistem geneli"nin Termux karşılığı
  ortam    Tor'u kullanması için ortam değişkenlerini yazdırır (curl, git, pip vb. için)
"""
import argparse
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak  # noqa: E402
from ortak import R, bilgi, hata, tamam, uyari  # noqa: E402

DIZIN = os.path.join(ortak.EV, ".config", "torgecit")
VERI = os.path.join(DIZIN, "veri")
TORRC = os.path.join(DIZIN, "torrc")
PIDF = os.path.join(DIZIN, "tor.pid")
KAYIT = os.path.join(DIZIN, "tor.log")
SOCKS = ("127.0.0.1", 9050)
KONTROL = 9051


def torrc_yaz():
    os.makedirs(VERI, exist_ok=True)
    try:
        os.chmod(VERI, 0o700)
    except OSError:
        pass
    with open(TORRC, "w") as f:
        f.write(
            "SocksPort 127.0.0.1:%d\n"
            "ControlPort 127.0.0.1:%d\n"
            "CookieAuthentication 1\n"
            "DataDirectory %s\n"
            "Log notice file %s\n"
            "AvoidDiskWrites 1\n" % (SOCKS[1], KONTROL, VERI, KAYIT)
        )


def pid_oku():
    try:
        with open(PIDF) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def baslat(a):
    if ortak.tor_acik_mi(SOCKS[1]):
        pid = pid_oku()
        if pid:
            tamam("Tor zaten çalışıyor (pid %d)." % pid)
        else:
            uyari("9050 portunda zaten bir Tor çalışıyor (başka yoldan başlatılmış). Onu kullanıyorum; "
                  "'yeni' komutu için kontrol portu olmayabilir.")
        return durum(a)
    if not _komut_var("tor"):
        hata("tor kurulu değil. Termux'ta: pkg install tor torsocks")
    torrc_yaz()
    try:
        os.remove(KAYIT)
    except OSError:
        pass
    bilgi("Tor başlatılıyor…")
    p = subprocess.Popen(["tor", "-f", TORRC], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    with open(PIDF, "w") as f:
        f.write(str(p.pid))
    son = ""
    for _ in range(int(a.bekle * 2)):
        time.sleep(0.5)
        if p.poll() is not None:
            hata("Tor kapandı (çıkış kodu %s). Günlük: %s\n%s" % (p.returncode, KAYIT, _kayit_son(15)))
        satir = _kayit_son(1)
        if "Bootstrapped" in satir and satir != son:
            son = satir
            yuzde = satir.split("Bootstrapped", 1)[1].strip()
            print("  %s%s%s" % (R["gri"], yuzde, R["s"]), flush=True)
            if yuzde.startswith("100%"):
                tamam("Tor hazır: SOCKS5 127.0.0.1:%d, kontrol 127.0.0.1:%d" % (SOCKS[1], KONTROL))
                print()
                print("Trafiği Tor'dan geçirmek için:")
                print("  • tek komut      : %storsocks curl https://ornek.com%s" % (R["k"], R["s"]))
                print("  • tüm kabuk      : %spython torgecit.py kabuk%s" % (R["k"], R["s"]))
                print("  • ortam değişkeni: %seval \"$(python torgecit.py ortam)\"%s" % (R["k"], R["s"]))
                return 0
    uyari("Tor %d saniyede hazır olmadı; arka planda bağlanmaya devam ediyor. 'durum' ile kontrol et." % a.bekle)
    return 1


def durdur(a):
    pid = pid_oku()
    if not pid:
        if ortak.tor_acik_mi(SOCKS[1]):
            uyari("Çalışan Tor bu betik tarafından başlatılmamış. Kapatmak için: pkill -x tor")
        else:
            bilgi("Tor zaten çalışmıyor.")
        return 0
    os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        time.sleep(0.25)
        if not pid_oku():
            break
    try:
        os.remove(PIDF)
    except OSError:
        pass
    tamam("Tor durduruldu. Trafik artık doğrudan çıkıyor.")
    return 0


def tor_ip():
    v = ortak.http_json("https://check.torproject.org/api/ip", socks=SOCKS)
    return v.get("IP"), bool(v.get("IsTor"))


def durum(a):
    if not ortak.tor_acik_mi(SOCKS[1]):
        uyari("Tor çalışmıyor. Başlatmak için: python torgecit.py baslat")
        return 1
    pid = pid_oku()
    tamam("Tor SOCKS portu açık%s." % (" (pid %d)" % pid if pid else ""))
    try:
        ip, tor_mu = tor_ip()
    except Exception as e:  # noqa: BLE001
        uyari("Tor henüz devre kuramadı ya da ağ yok: %s" % e)
        return 1
    if tor_mu:
        tamam("Trafik Tor ağından çıkıyor. Çıkış IP'si: %s%s%s" % (R["k"], ip, R["s"]))
    else:
        uyari("Bağlantı kuruldu ama check.torproject.org bunu Tor olarak görmüyor (IP %s)." % ip)
    try:
        dogrudan = ortak.http_json("https://api.ipify.org?format=json").get("ip")
        bilgi("Tor'suz (gerçek) IP'n: %s" % dogrudan)
    except Exception:  # noqa: BLE001
        pass
    return 0


def ip_goster(a):
    if not ortak.tor_acik_mi(SOCKS[1]):
        hata("Tor çalışmıyor. Önce: python torgecit.py baslat")
    ip, tor_mu = tor_ip()
    print("%sTor çıkış IP'si%s: %s %s" % (R["k"], R["s"], ip, "(Tor ✔)" if tor_mu else "(Tor değil!)"))
    try:
        ortak.ip_konum_yaz(ortak.ip_konum(ip, socks=SOCKS))
    except Exception as e:  # noqa: BLE001
        uyari("Konum alınamadı: %s" % e)
    return 0


def yeni_kimlik(sessiz=False):
    """Kontrol portundan NEWNYM; yoksa tor sürecine SIGHUP."""
    try:
        ortak.tor_kontrol(["SIGNAL NEWNYM"], port=KONTROL,
                          cerez_yollari=[os.path.join(VERI, "control_auth_cookie")])
        if not sessiz:
            tamam("Yeni kimlik istendi (SIGNAL NEWNYM). Yeni bağlantılar yeni devre kullanır.")
        return True
    except (OSError, ConnectionError) as e:
        if subprocess.call(["pkill", "-HUP", "-x", "tor"], stderr=subprocess.DEVNULL) == 0:
            if not sessiz:
                uyari("Kontrol portu kullanılamadı (%s); tor'a SIGHUP gönderildi." % e)
            return True
        hata("Yeni kimlik istenemedi: %s" % e, kod=None)
        return False


def yeni(a):
    if not ortak.tor_acik_mi(SOCKS[1]):
        hata("Tor çalışmıyor. Önce: python torgecit.py baslat")
    try:
        eski, _ = tor_ip()
    except Exception:  # noqa: BLE001
        eski = None
    if not yeni_kimlik():
        return 1
    return _degisimi_bekle(eski)


def _degisimi_bekle(eski, deneme=6):
    # Tor yeni devreyi kurana kadar kısa bekle; aynı çıkış düğümüne denk gelmek mümkün
    for i in range(deneme):
        time.sleep(2 if i else 1)
        try:
            ip, _ = tor_ip()
        except Exception:  # noqa: BLE001
            continue
        if ip != eski:
            tamam("Yeni çıkış IP'si: %s%s%s%s" % (R["k"], ip, R["s"], "  (önceki: %s)" % eski if eski else ""))
            return 0
    uyari("IP değişmedi (Tor aynı çıkış düğümünü seçmiş olabilir; Tor NEWNYM'i ~10 sn'de bir kabul eder).")
    return 0


def oto(a):
    if not ortak.tor_acik_mi(SOCKS[1]):
        bilgi("Tor çalışmıyor; başlatılıyor.")
        if baslat(argparse.Namespace(bekle=120)) != 0:
            return 1
    aralik = max(10, a.aralik)
    sayac = 0
    bilgi("Her %d saniyede bir IP değiştirilecek%s. Durdurmak için ■ Durdur / Ctrl+C." %
          (aralik, "" if not a.sayi else " (%d kez)" % a.sayi))
    try:
        while True:
            try:
                eski, _ = tor_ip()
            except Exception:  # noqa: BLE001
                eski = None
            if yeni_kimlik(sessiz=True):
                sayac += 1
                print("%s[%s] #%d%s" % (R["gri"], time.strftime("%H:%M:%S"), sayac, R["s"]), end=" ", flush=True)
                _degisimi_bekle(eski)
                if a.konum:
                    try:
                        v = ortak.ip_konum(tor_ip()[0], socks=SOCKS)
                        print("    %s, %s — %s" % (v.get("city"), v.get("country"), v.get("isp")), flush=True)
                    except Exception:  # noqa: BLE001
                        pass
            if a.sayi and sayac >= a.sayi:
                break
            time.sleep(aralik)
    except KeyboardInterrupt:
        print()
    tamam("Otomatik IP değiştirme bitti (%d değişiklik)." % sayac)
    return 0


def kabuk(a):
    if not ortak.tor_acik_mi(SOCKS[1]):
        hata("Tor çalışmıyor. Önce: python torgecit.py baslat")
    if not _komut_var("torsocks"):
        hata("torsocks kurulu değil. Termux'ta: pkg install torsocks")
    tamam("Bu kabuktaki her komut Tor'dan geçer. Çıkmak için: exit")
    print("%sDeneme: curl -s https://check.torproject.org/api/ip%s" % (R["gri"], R["s"]), flush=True)
    os.execvp("torsocks", ["torsocks", "--shell"])


def ortam(a):
    # curl, wget (socks5h), git ve çoğu Python/Go aracı bu değişkenleri okur
    print("export ALL_PROXY=socks5h://127.0.0.1:%d" % SOCKS[1])
    print("export all_proxy=$ALL_PROXY HTTPS_PROXY=$ALL_PROXY https_proxy=$ALL_PROXY HTTP_PROXY=$ALL_PROXY http_proxy=$ALL_PROXY")
    print("# geri almak için: unset ALL_PROXY all_proxy HTTPS_PROXY https_proxy HTTP_PROXY http_proxy")
    return 0


def _komut_var(ad):
    from shutil import which
    return which(ad) is not None


def _kayit_son(n):
    try:
        with open(KAYIT, errors="replace") as f:
            return "".join(f.readlines()[-n:]).strip()
    except OSError:
        return ""


def main():
    p = argparse.ArgumentParser(description="Termux için Tor geçidi (GhostRoute + IPGhost karşılığı)")
    alt = p.add_subparsers(dest="komut")
    b = alt.add_parser("baslat", help="Tor'u başlat")
    b.add_argument("--bekle", type=int, default=120, help="Hazır olmasını bekleme süresi (sn)")
    alt.add_parser("durdur", help="Tor'u durdur")
    alt.add_parser("durum", help="Tor durumu ve sızıntı kontrolü")
    alt.add_parser("ip", help="Tor çıkış IP'si ve konumu")
    alt.add_parser("yeni", help="Yeni kimlik / IP")
    o = alt.add_parser("oto", help="Aralıklarla IP değiştir")
    o.add_argument("-a", "--aralik", type=int, default=60, help="Saniye (en az 10)")
    o.add_argument("-n", "--sayi", type=int, default=0, help="Kaç kez (0 = sonsuz)")
    o.add_argument("-k", "--konum", action="store_true", help="Her değişimde konumu da göster")
    alt.add_parser("kabuk", help="Tüm komutları Tor'dan geçiren kabuk")
    alt.add_parser("ortam", help="Vekil ortam değişkenlerini yazdır")
    a = p.parse_args()
    islevler = {"baslat": baslat, "durdur": durdur, "durum": durum, "ip": ip_goster, "yeni": yeni,
                "oto": oto, "kabuk": kabuk, "ortam": ortam}
    if not a.komut:
        p.print_help()
        return 0
    return islevler[a.komut](a) or 0


if __name__ == "__main__":
    sys.exit(main())
