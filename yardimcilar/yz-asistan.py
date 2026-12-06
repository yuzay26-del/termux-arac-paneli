#!/usr/bin/env python3
"""yz-asistan — Neutron'un Termux karşılığı: yerel yapay zekâ güvenlik asistanı.

Neutron, PyTorch + büyük bir dil modelini telefonda çalıştırmaya çalışır (Termux'ta kurulamaz).
Aynı işi Ollama yapar: model telefonda (ya da aynı ağdaki bir bilgisayarda) çalışır, bu betik
sohbet eder. İnternete veri gitmez.

  Kurulum:  pkg install ollama && ollama serve &   ardından  ollama pull qwen2.5:1.5b
  Kullanım: yz-asistan.py "SQL enjeksiyonu nedir?"
            yz-asistan.py -d nmap-sonuc.txt "Bu taramada riskli ne var?"
            yz-asistan.py              (soru vermezsen sohbet modu)
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import R, bilgi, hata, uyari  # noqa: E402

SISTEM = (
    "Sen Türkçe konuşan bir siber güvenlik asistanısın. Kullanıcı Termux (Android) üzerinde etik hackleme, "
    "OSINT ve ağ güvenliği öğreniyor. Kısa, net ve adım adım anlat; komut örneklerini Termux'ta çalışacak "
    "biçimde ver (root yok, pkg ile kurulum). Tarama çıktısı verilirse bulguları önem sırasıyla özetle ve "
    "nasıl kapatılacağını söyle. Yalnızca kullanıcının kendi sistemleri ya da yazılı izinli hedefler için "
    "yardım et; başkasına zarar verecek saldırı, kötü amaçlı yazılım ya da kimlik avı için yardım etme."
)


def istek(sunucu, yol, govde=None, sure=10):
    veri = json.dumps(govde).encode() if govde is not None else None
    r = urllib.request.Request(sunucu.rstrip("/") + yol, data=veri, headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(r, timeout=sure)


def modeller(sunucu):
    with istek(sunucu, "/api/tags") as y:
        return [m["name"] for m in json.load(y).get("models", [])]


def sunucu_yok(sunucu):
    hata("Ollama sunucusuna ulaşılamadı (%s).\n"
         "    Kurmak için:   pkg install ollama\n"
         "    Başlatmak için: ollama serve &\n"
         "    Model indir:   ollama pull qwen2.5:1.5b   (az RAM: qwen2.5:0.5b)\n"
         "    Başka cihazdaki Ollama için: --sunucu http://192.168.1.20:11434" % sunucu)


def sohbet(sunucu, model, mesajlar, sicaklik):
    govde = {"model": model, "messages": mesajlar, "stream": True, "options": {"temperature": sicaklik}}
    yanit = []
    try:
        with istek(sunucu, "/api/chat", govde, sure=600) as y:
            for satir in y:
                if not satir.strip():
                    continue
                p = json.loads(satir)
                if p.get("error"):
                    hata(p["error"], kod=None)
                    break
                parca = p.get("message", {}).get("content", "")
                yanit.append(parca)
                print(parca, end="", flush=True)
                if p.get("done"):
                    break
    except urllib.error.HTTPError as e:
        hata("Ollama hatası: %s %s" % (e.code, e.read().decode(errors="replace")[:300]), kod=None)
    except KeyboardInterrupt:
        print("\n%s(yanıt kesildi)%s" % (R["gri"], R["s"]))
    print()
    return "".join(yanit)


def dosya_ekle(yollar, sinir=12000):
    parcalar = []
    for y in yollar or []:
        try:
            with open(os.path.expanduser(y), encoding="utf-8", errors="replace") as f:
                icerik = f.read()
        except OSError as e:
            hata("Dosya okunamadı: %s (%s)" % (y, e))
        if len(icerik) > sinir:
            uyari("%s çok uzun; ilk %d karakter gönderiliyor." % (y, sinir))
            icerik = icerik[:sinir]
        parcalar.append("--- %s ---\n%s" % (os.path.basename(y), icerik))
    return "\n\n".join(parcalar)


def main():
    p = argparse.ArgumentParser(description="Yerel yapay zekâ güvenlik asistanı (Neutron'un Ollama ile Termux karşılığı)")
    p.add_argument("soru", nargs="*", help="Sorun. Boş bırakırsan sohbet modu açılır")
    p.add_argument("-m", "--model", help="Ollama modeli (boşsa kurulu ilk model)")
    p.add_argument("-d", "--dosya", nargs="+", help="Soruya eklenecek dosya(lar), ör. tarama çıktısı")
    p.add_argument("--sunucu", default=os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"), help="Ollama adresi")
    p.add_argument("--sicaklik", type=float, default=0.3, help="Yaratıcılık 0-1 (varsayılan 0.3)")
    p.add_argument("--modeller", action="store_true", help="Kurulu modelleri listele")
    a = p.parse_args()
    if not a.sunucu.startswith("http"):
        a.sunucu = "http://" + a.sunucu

    try:
        kurulu = modeller(a.sunucu)
    except (urllib.error.URLError, OSError):
        sunucu_yok(a.sunucu)
    if a.modeller:
        for m in kurulu:
            print(m)
        return 0
    if not kurulu:
        hata("Hiç model yok. İndir: ollama pull qwen2.5:1.5b")
    model = a.model or kurulu[0]
    if a.model and a.model not in kurulu and a.model + ":latest" not in kurulu:
        uyari("'%s' kurulu değil; Ollama indirmeyi deneyecek (ollama pull %s)." % (a.model, a.model))

    mesajlar = [{"role": "system", "content": SISTEM}]
    ek = dosya_ekle(a.dosya)
    soru = " ".join(a.soru).strip()
    if soru or ek:
        icerik = (soru or "Bu çıktıyı incele ve önemli bulguları özetle.") + ("\n\n" + ek if ek else "")
        mesajlar.append({"role": "user", "content": icerik})
        bilgi("Model: %s" % model)
        sohbet(a.sunucu, model, mesajlar, a.sicaklik)
        return 0

    bilgi("Sohbet modu · model: %s · komutlar: /model AD, /modeller, /temizle, /dosya YOL, /cik" % model)
    bekleyen = ""
    while True:
        try:
            satir = input("%sSen ›%s " % (R["yesil"], R["s"])).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not satir:
            continue
        if satir in ("/cik", "/çık", "/q", "exit"):
            break
        if satir == "/temizle":
            mesajlar = mesajlar[:1]
            bilgi("Sohbet geçmişi silindi.")
            continue
        if satir == "/modeller":
            print("\n".join(modeller(a.sunucu)))
            continue
        if satir.startswith("/model "):
            model = satir.split(None, 1)[1]
            bilgi("Model: %s" % model)
            continue
        if satir.startswith("/dosya "):
            bekleyen = dosya_ekle([satir.split(None, 1)[1]])
            bilgi("Dosya bir sonraki soruna eklenecek.")
            continue
        mesajlar.append({"role": "user", "content": satir + ("\n\n" + bekleyen if bekleyen else "")})
        bekleyen = ""
        print("%sAsistan ›%s " % (R["mavi"], R["s"]), end="", flush=True)
        yanit = sohbet(a.sunucu, model, mesajlar, a.sicaklik)
        mesajlar.append({"role": "assistant", "content": yanit})
    return 0


if __name__ == "__main__":
    sys.exit(main())
