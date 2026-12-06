"""Araç keşfi: kayıt dosyasını okur, kurulu araçları bulur, giriş betiğini
tahmin eder ve aracın --help çıktısından form alanları üretir."""
import json
import os
import re
import shutil
import signal
import subprocess
import threading

EV = os.path.expanduser("~")
ARAC_DIZIN = os.environ.get("ARAC_DIZIN", os.path.join(EV, "araclar"))
GO_BIN = os.path.join(EV, "go", "bin")

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[()][A-Z0-9]")
ATLA = {
    "setup.py", "install.py", "install.sh", "setup.sh", "kur.sh", "update.sh",
    "uninstall.sh", "__init__.py", "conftest.py", "requirements.py",
}
YARDIM_BAYRAKLARI = {"-h", "--help", "-help", "-?", "--version", "-version", "-V"}
SAYI_METAVAR = {"int", "n", "num", "number", "integer", "float", "uint", "count", "port"}
BAYRAK_METAVAR = {"bool", "boolean"}
KOK = os.path.dirname(os.path.abspath(__file__))

_kilit = threading.Lock()
_yardim_onbellek = {}


def genislet(yol):
    return os.path.expanduser(yol.replace("{araclar}", ARAC_DIZIN))


# ---------------------------------------------------------------- kayıt

def kayit_yukle(yol):
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def araclari_listele(kayit):
    """Kayıttaki araçlar + ARAC_DIZIN içinde bulunup kayıtta olmayanlar."""
    araclar = []
    bilinen_dizinler = set()
    for a in kayit["araclar"]:
        a = dict(a)
        konum = a.get("konum", {})
        if "yol" in konum:
            bilinen_dizinler.add(os.path.normcase(os.path.realpath(genislet(konum["yol"]))))
        # Termux'ta çalışmayan araçlar yalnızca klasörleri varsa (kullanıcı klonladıysa) görünür
        if a.get("calismaz") and not os.path.isdir(genislet(konum.get("yol", ""))):
            continue
        araclar.append(durum_ekle(a))
    if os.path.isdir(ARAC_DIZIN):
        for ad in sorted(os.listdir(ARAC_DIZIN)):
            yol = os.path.join(ARAC_DIZIN, ad)
            if ad.startswith(".") or not os.path.isdir(yol):
                continue
            if os.path.normcase(os.path.realpath(yol)) in bilinen_dizinler:
                continue
            araclar.append(durum_ekle({
                "id": "kesif-" + re.sub(r"[^A-Za-z0-9_.-]", "_", ad),
                "ad": ad,
                "kategori": "Keşfedilen",
                "konum": {"tur": "dizin", "yol": yol},
                "bilgi": {
                    "ozet": readme_ozet(yol) or "Kayıtta tanımı olmayan, araç klasöründe bulunan bir depo.",
                    "nasil": "Bu araç kayıtta yok; seçenekleri --help çıktısından otomatik çıkarıldı. "
                             "Kalıcı bilgi eklemek için araclar.json dosyasına bir kayıt ekle.",
                },
                "otomatik": True,
            }))
    return araclar


def durum_ekle(a):
    konum = a.get("konum", {})
    tur = konum.get("tur", "dizin")
    a["tur"] = tur
    a["kurulu"] = False
    a["giris"] = None
    a["calisma_dizini"] = EV
    if tur == "yerlesik":
        betik = os.path.join(KOK, "yardimcilar", konum["betik"])
        a["kurulu"] = (os.path.isfile(betik) and all(_python_modulu_var(m) for m in konum.get("moduller", []))
                       and all(shutil.which(p) for p in konum.get("programlar", [])))
        a["giris"] = yorumlayici(betik)
        return a
    if tur == "kabuk":
        a["kurulu"] = True
        a["giris"] = [os.environ.get("SHELL") or shutil.which("bash") or "sh"]
        if os.path.basename(a["giris"][0]) == "bash":
            a["giris"].append("-l")
    elif tur == "komut":
        yol = shutil.which(konum["ad"]) or _go_bin(konum["ad"])
        if yol:
            a["kurulu"] = True
            a["giris"] = [yol]
    else:
        dizin = genislet(konum.get("yol", ""))
        a["dizin"] = dizin
        if os.path.isdir(dizin):
            a["kurulu"] = True
            a["calisma_dizini"] = dizin
            if tur == "dizin":
                if konum.get("giris_argv"):
                    a["giris"] = list(konum["giris_argv"])
                elif konum.get("giris"):
                    a["giris"] = yorumlayici(os.path.join(dizin, konum["giris"]))
                else:
                    a["giris"] = giris_bul(dizin, a.get("ad", ""))
    return a


def _python_modulu_var(ad):
    import importlib.util
    try:
        return importlib.util.find_spec(ad) is not None
    except (ImportError, ValueError):
        return False


def _go_bin(ad):
    yol = os.path.join(GO_BIN, ad)
    return yol if os.path.isfile(yol) and os.access(yol, os.X_OK) else None


# ---------------------------------------------------------------- giriş betiği

def yorumlayici(yol):
    uz = os.path.splitext(yol)[1].lower()
    if uz == ".py":
        return ["python", yol]
    if uz == ".sh":
        return ["bash", yol]
    return [yol]


def giris_bul(dizin, ad):
    anahtar = re.sub(r"[^a-z0-9]", "", ad.lower())
    adaylar = []
    for f in sorted(os.listdir(dizin)):
        y = os.path.join(dizin, f)
        if not os.path.isfile(y) or f in ATLA or f.startswith((".", "test")):
            continue
        govde, uz = os.path.splitext(f)
        if uz.lower() not in (".py", ".sh"):
            continue
        k = re.sub(r"[^a-z0-9]", "", govde.lower())
        if k == anahtar:
            puan = 100
        elif k in ("main", "run", "app", "cli", "start"):
            puan = 80
        elif anahtar and k and (k in anahtar or anahtar in k):
            puan = 60
        else:
            puan = 10
        if uz.lower() == ".py":
            puan += 1
        adaylar.append((puan, f))
    if adaylar:
        adaylar.sort(key=lambda x: (-x[0], x[1]))
        return yorumlayici(os.path.join(dizin, adaylar[0][1]))
    for f in sorted(os.listdir(dizin)):
        if os.path.isfile(os.path.join(dizin, f, "__main__.py")):
            return ["python", "-m", f]
    return None


def betikleri_listele(dizin, sinir=300):
    """Koleksiyon türü araçlar için çalıştırılabilir betikler (göreli yol)."""
    sonuc = []
    for kok, dizinler, dosyalar in os.walk(dizin):
        dizinler[:] = sorted(d for d in dizinler if not d.startswith((".", "__")))
        for f in sorted(dosyalar):
            if f.endswith((".py", ".sh")) and f not in ATLA:
                sonuc.append(os.path.relpath(os.path.join(kok, f), dizin).replace(os.sep, "/"))
                if len(sonuc) >= sinir:
                    return sonuc
    return sonuc


def guvenli_alt_yol(dizin, goreli):
    tam = os.path.realpath(os.path.join(dizin, goreli))
    kok = os.path.realpath(dizin)
    if os.path.commonpath([tam, kok]) != kok or not os.path.isfile(tam):
        raise ValueError("Geçersiz betik yolu")
    return tam


# ---------------------------------------------------------------- README

def readme_bul(dizin):
    if not dizin or not os.path.isdir(dizin):
        return None
    for f in os.listdir(dizin):
        if f.lower().startswith("readme"):
            return os.path.join(dizin, f)
    return None


def readme_oku(dizin, sinir=6000):
    yol = readme_bul(dizin)
    if not yol:
        return ""
    with open(yol, encoding="utf-8", errors="replace") as f:
        metin = f.read(sinir * 2)
    metin = re.sub(r"<[^>]+>", "", metin)                 # html etiketleri
    metin = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", metin)    # resimler/rozetler
    metin = re.sub(r"\n{3,}", "\n\n", metin).strip()
    return metin[:sinir]


def readme_ozet(dizin):
    for satir in readme_oku(dizin, 3000).splitlines():
        s = satir.strip().strip("#*>_ `-").strip()
        if len(s) > 25 and not s.lower().startswith(("http", "[", "|")):
            return s[:220]
    return ""


# ---------------------------------------------------------------- --help ayrıştırma

def _girinti(satir):
    return len(satir.expandtabs(8)) - len(satir.expandtabs(8).lstrip())


def yardim_coz(metin):
    """argparse / click / Go flag tarzı yardım metninden alan listesi çıkarır."""
    metin = ANSI.sub("", metin).replace("\r", "")
    alanlar, gorulen = [], set()
    bolum = None
    son, son_girinti = None, 0
    for ham in metin.splitlines():
        satir = ham.expandtabs(8).rstrip()
        if not satir.strip():
            son = None
            continue
        g = _girinti(satir)
        govde = satir.strip()

        if g == 0 and govde.endswith(":") and len(govde) < 60:
            bolum = "konumsal" if ("positional" in govde.lower() or "argüman" in govde.lower()) else "secenek"
            son = None
            continue

        if son is not None and g > son_girinti + 1 and not govde.startswith("-"):
            son["yardim"] = (son["yardim"] + " " + govde).strip()
            continue

        if 0 < g <= 12 and govde.startswith("-") and len(govde) > 1 and govde[1] != " ":
            alan = _secenek_satiri(govde)
            if alan and alan["ad"] not in gorulen:
                gorulen.add(alan["ad"])
                alanlar.append(alan)
                son, son_girinti = alan, g
            else:
                son = None
            continue

        if bolum == "konumsal" and 0 < g <= 12:
            m = re.match(r"^(\{[^}]*\}|[A-Za-z_][\w.-]*)(?:\s{2,}(.*))?$", govde)
            if m:
                ad = m.group(1)
                alan = {
                    "ad": ad, "etiket": ad, "tur": "metin", "yardim": (m.group(2) or "").strip(),
                    "konumsal": True, "zorunlu": True,
                }
                if ad.startswith("{"):
                    alan.update(ad="konum%d" % len(alanlar), etiket="seçim", tur="secim",
                                secenekler=[s.strip() for s in ad[1:-1].split(",") if s.strip()])
                if alan["ad"] not in gorulen:
                    gorulen.add(alan["ad"])
                    alanlar.append(alan)
                    son, son_girinti = alan, g
                continue
        son = None
    return alanlar[:60]


def _secenek_satiri(govde):
    parcalar = re.split(r"\s{2,}", govde, maxsplit=1)
    bas = parcalar[0]
    yardim = parcalar[1].strip() if len(parcalar) > 1 else ""
    secenekler = None
    m = re.search(r"\{([^}]*)\}", bas)
    if m:
        secenekler = [s.strip() for s in m.group(1).split(",") if s.strip()]
        bas = bas[:m.start()] + " SECIM " + bas[m.end():]
    bas = bas.replace("[", " ").replace("]", " ")
    simgeler = [t for t in re.split(r"[,\s=]+", bas) if t]
    bayraklar = [t for t in simgeler if re.match(r"^-{1,2}[A-Za-z0-9?][\w.-]*$", t)]
    if not bayraklar:
        return None
    if any(b in YARDIM_BAYRAKLARI for b in bayraklar):
        return None
    metavarlar = [t for t in simgeler if not t.startswith("-") and t != "..."]
    uzun = [b for b in bayraklar if b.startswith("--")]
    ad = max(uzun, key=len) if uzun else bayraklar[0]
    alan = {
        "ad": ad, "bayrak": ad, "etiket": " / ".join(bayraklar), "yardim": yardim,
        "konumsal": False, "zorunlu": False,
    }
    if secenekler:
        alan.update(tur="secim", secenekler=secenekler)
    elif metavarlar and metavarlar[0].lower() in BAYRAK_METAVAR:
        alan["tur"] = "bayrak"
    elif metavarlar:
        mv = metavarlar[0].replace("[]", "")
        alan["metavar"] = mv
        alan["tur"] = "sayi" if mv.lower() in SAYI_METAVAR else "metin"
    else:
        alan["tur"] = "bayrak"
    return alan


def yardim_al(giris, cwd, yenile=False):
    """Aracı -h / --help ile çalıştırıp alanları döndürür (önbellekli)."""
    try:
        anahtar = (tuple(giris), os.path.getmtime(giris[-1]) if os.path.exists(giris[-1]) else 0)
    except OSError:
        anahtar = (tuple(giris), 0)
    with _kilit:
        if not yenile and anahtar in _yardim_onbellek:
            return _yardim_onbellek[anahtar]
    sonuc = {"alanlar": [], "ham": ""}
    for bayrak in ("-h", "--help"):
        cikti = _kisa_calistir(list(giris) + [bayrak], cwd)
        alanlar = yardim_coz(cikti)
        if len(alanlar) > len(sonuc["alanlar"]) or not sonuc["ham"]:
            sonuc = {"alanlar": alanlar, "ham": ANSI.sub("", cikti)[:8000]}
        if alanlar:
            break
    with _kilit:
        _yardim_onbellek[anahtar] = sonuc
    return sonuc


def _kisa_calistir(argv, cwd, sure=8):
    ortam = dict(os.environ, TERM="dumb", NO_COLOR="1", COLUMNS="110", PYTHONIOENCODING="utf-8")
    ortam["PATH"] = ortam.get("PATH", "") + os.pathsep + GO_BIN
    ek = {"start_new_session": True} if os.name == "posix" else {}
    try:
        p = subprocess.Popen(argv, cwd=cwd, env=ortam, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **ek)
    except OSError as e:
        return "Çalıştırılamadı: %s" % e
    try:
        cikti, _ = p.communicate(timeout=sure)
    except subprocess.TimeoutExpired:
        try:
            if os.name == "posix":
                os.killpg(p.pid, signal.SIGKILL)
            else:
                p.kill()
        except OSError:
            pass
        cikti, _ = p.communicate()
        cikti = (cikti or b"") + "\n[zaman aşımı: araç --help ile kapanmadı]".encode()
    return (cikti or b"").decode("utf-8", "replace")
