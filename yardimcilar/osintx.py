#!/usr/bin/env python3
"""osintx — osint-X'in açık kaynaklı Termux karşılığı.

osint-X'in kodu gizlenmiş (marshal/zlib/base64 ile paketlenmiş) olduğu için ne yaptığı denetlenemez;
çalıştırılması önerilmez. Menüsündeki üç işi burada okunabilir kodla yapıyoruz:
  telefon    Numaranın ülkesi, hat türü, operatörü, saat dilimi (çevrimdışı, phonenumbers)
  ip         IP adresinin konumu, İSS'i, vekil/VPN olup olmadığı (ip-api.com)
  instagram  Herkese açık profil bilgisi: ad, biyografi, takipçi/takip/gönderi sayısı, gizli mi, doğrulanmış mı
"""
import argparse
import json
import os
import re
import subprocess
import sys

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import ortak  # noqa: E402
from ortak import R, bilgi, hata, tamam, uyari  # noqa: E402


def cmd_telefon(a):
    argv = [sys.executable, os.path.join(BURA, "telefon.py"), a.numara, "-b", a.bolge]
    return subprocess.call(argv)


def cmd_ip(a):
    hedef = a.ip or ""
    if hedef and not re.match(r"^[0-9a-fA-F:.]+$", hedef):
        import socket
        try:
            ip = socket.gethostbyname(hedef)
        except OSError:
            hata("Alan adı çözülemedi: %s" % hedef)
        bilgi("%s → %s" % (hedef, ip))
        hedef = ip
    try:
        v = ortak.ip_konum(hedef)
    except (OSError, ValueError) as e:
        hata("Sorgu başarısız: %s" % e)
    if not hedef:
        bilgi("IP verilmedi; bu telefonun internete çıktığı IP gösteriliyor.")
    ortak.ip_konum_yaz(v)
    return 0


def _sayi(n):
    try:
        return "{:,}".format(int(n)).replace(",", ".")
    except (TypeError, ValueError):
        return str(n)


def instagram_web(kullanici):
    """Instagram'ın web arayüzünün kullandığı herkese açık uç nokta (oturum açmadan)."""
    url = "https://i.instagram.com/api/v1/users/web_profile_info/?username=" + kullanici
    durum, _, govde = ortak.http_get(url, basliklar={
        "X-IG-App-ID": "936619743392459",
        "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36",
        "Accept": "application/json"})
    if durum != 200:  # 404 hem "hesap yok" hem "giriş yapmadan sorgu engellendi" anlamına gelebilir
        raise ConnectionError("Instagram HTTP %d döndürdü (çok sık sorgu ya da giriş isteniyor)." % durum)
    u = json.loads(govde.decode("utf-8", "replace"))["data"]["user"]
    if not u:
        raise LookupError("Böyle bir hesap yok.")
    return {
        "kullanici": u.get("username"), "ad": u.get("full_name"), "biyografi": u.get("biography"),
        "baglanti": u.get("external_url"), "takipci": u.get("edge_followed_by", {}).get("count"),
        "takip": u.get("edge_follow", {}).get("count"),
        "gonderi": u.get("edge_owner_to_timeline_media", {}).get("count"),
        "gizli": u.get("is_private"), "dogrulanmis": u.get("is_verified"),
        "isletme": u.get("is_business_account"), "kategori": u.get("category_name"),
        "id": u.get("id"), "foto": u.get("profile_pic_url_hd") or u.get("profile_pic_url"),
    }


def instagram_instaloader(kullanici):
    import instaloader  # isteğe bağlı: pip install instaloader
    L = instaloader.Instaloader(quiet=True)
    p = instaloader.Profile.from_username(L.context, kullanici)
    return {
        "kullanici": p.username, "ad": p.full_name, "biyografi": p.biography, "baglanti": p.external_url,
        "takipci": p.followers, "takip": p.followees, "gonderi": p.mediacount, "gizli": p.is_private,
        "dogrulanmis": p.is_verified, "isletme": p.is_business_account, "kategori": p.business_category_name,
        "id": p.userid, "foto": p.profile_pic_url,
    }


def cmd_instagram(a):
    k = a.kullanici.lstrip("@").strip()
    if not re.match(r"^[A-Za-z0-9._]{1,30}$", k):
        hata("Geçersiz Instagram kullanıcı adı.")
    v = None
    try:
        v = instagram_web(k)
    except LookupError as e:
        hata(str(e))
    except (OSError, ValueError, KeyError) as e:
        uyari("Web uç noktası yanıt vermedi: %s" % e)
        try:
            bilgi("instaloader ile deneniyor…")
            v = instagram_instaloader(k)
        except ImportError:
            hata("instaloader kurulu değil. Kur: pip install instaloader  (ya da biraz sonra tekrar dene)")
        except Exception as e:  # instaloader kendi hata sınıflarını fırlatır
            hata("instaloader da başarısız oldu: %s. Hesap yok, adı yanlış ya da Instagram "
                 "oturum açmadan sorguyu engelliyor olabilir." % e)
    if a.json:
        print(json.dumps(v, ensure_ascii=False, indent=2))
        return 0
    evet = lambda b: (R["yesil"] + "evet" + R["s"]) if b else "hayır"
    satirlar = [
        ("Kullanıcı", "@%s" % v["kullanici"]), ("Ad", v["ad"] or "-"), ("Kimlik (ID)", v["id"]),
        ("Takipçi", _sayi(v["takipci"])), ("Takip", _sayi(v["takip"])), ("Gönderi", _sayi(v["gonderi"])),
        ("Gizli hesap", evet(v["gizli"])), ("Doğrulanmış", evet(v["dogrulanmis"])),
        ("İşletme", evet(v["isletme"]) + (" (%s)" % v["kategori"] if v.get("kategori") else "")),
        ("Bağlantı", v["baglanti"] or "-"), ("Profil fotoğrafı", (v["foto"] or "-")[:90] + ("…" if v["foto"] and len(v["foto"]) > 90 else "")),
    ]
    g = max(len(x) for x, _ in satirlar)
    for x, d in satirlar:
        print("  %s%s%s : %s" % (R["yesil"], x.ljust(g), R["s"], d))
    if v["biyografi"]:
        print("  %sBiyografi%s :" % (R["yesil"], R["s"]))
        for satir in v["biyografi"].splitlines():
            print("      " + satir)
    tamam("Profil: https://www.instagram.com/%s/" % v["kullanici"])
    print("%s  Aynı kullanıcı adının başka sitelerde olup olmadığını görmek için Sherlock'u kullan.%s" % (R["gri"], R["s"]))
    return 0


def main():
    p = argparse.ArgumentParser(description="OSINT araçları (osint-X'in açık kaynaklı Termux karşılığı)")
    alt = p.add_subparsers(dest="komut", required=True)
    t = alt.add_parser("telefon", help="Telefon numarası bilgisi")
    t.add_argument("numara")
    t.add_argument("-b", "--bolge", default="TR", help="Numara + ile başlamıyorsa varsayılan ülke (TR)")
    i = alt.add_parser("ip", help="IP / alan adı konumu")
    i.add_argument("ip", nargs="?", default="", help="Boşsa kendi IP'n")
    g = alt.add_parser("instagram", help="Herkese açık Instagram profili")
    g.add_argument("kullanici")
    g.add_argument("--json", action="store_true")
    a = p.parse_args()
    return {"telefon": cmd_telefon, "ip": cmd_ip, "instagram": cmd_instagram}[a.komut](a)


if __name__ == "__main__":
    sys.exit(main())
