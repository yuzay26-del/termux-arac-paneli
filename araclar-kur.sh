#!/data/data/com.termux/files/usr/bin/bash
# Termux'ta çalışan (ve çalışma ihtimali olan) tüm araçları ek paketleriyle kurar.
#   bash araclar-kur.sh               -> hepsini kur / güncelle
#   bash araclar-kur.sh --metasploit  -> Metasploit'i de dene (~1 GB)
#   bash araclar-kur.sh --ollama      -> YZ Güvenlik Asistanı için Ollama'yı da kur
# Bir adım hata verirse diğerleri devam eder; sonda özet tablosu çıkar.

ARAC_DIZIN="${ARAC_DIZIN:-$HOME/araclar}"
mkdir -p "$ARAC_DIZIN"
export PATH="$PATH:$HOME/go/bin"
export DEBIAN_FRONTEND=noninteractive
METASPLOIT=0; OLLAMA=0
for arg in "$@"; do
  case "$arg" in --metasploit) METASPLOIT=1 ;; --ollama) OLLAMA=1 ;; esac
done
PANEL_DIZIN="$(cd "$(dirname "$0")" && pwd)"

YESIL='\033[32m'; KIRMIZI='\033[31m'; SARI='\033[33m'; MAVI='\033[36m'; KALIN='\033[1m'; SIFIR='\033[0m'
declare -a OZET

baslik() { echo; echo -e "${MAVI}${KALIN}==> $*${SIFIR}"; }
sonuc() {  # sonuc <ad> <kod>
  if [ "$2" -eq 0 ]; then OZET+=("${YESIL}✔${SIFIR} $1"); else OZET+=("${KIRMIZI}✘${SIFIR} $1"); fi
}

# pip, Termux'ta bazen "externally managed" uyarısı verir; o durumda bayrakla tekrar dene
pipk() {
  pip install --upgrade "$@" && return 0
  pip install --upgrade --break-system-packages "$@"
}

depo() {  # depo <kullanici/depo> <klasor-adi>
  local hedef="$ARAC_DIZIN/$2"
  if [ -d "$hedef/.git" ]; then
    # Termux uyarlamaları (aşağıda) dosyaları değiştirir; güncellemeden önce geri al, sonra yeniden uygula
    git -C "$hedef" checkout -q -- . 2>/dev/null
    git -C "$hedef" pull --ff-only -q || git -C "$hedef" fetch -q
  else
    git clone --depth 1 -q "https://github.com/$1.git" "$hedef"
  fi
}

goarac() {  # goarac <ad>
  go install -v "github.com/hueristiq/$1/cmd/$1@latest" 2>&1 | tail -n 3
  return "${PIPESTATUS[0]}"
}

# ------------------------------------------------------------------ 1. sistem paketleri
baslik "1/6 Termux paketleri"
yes | pkg update -y >/dev/null 2>&1
pkg upgrade -y -o Dpkg::Options::=--force-confold
pkg install -y python git golang nmap curl wget tor torsocks proxychains-ng proot less jq \
  openssl-tool clang make pkg-config libffi libxml2 libxslt binutils
sonuc "Termux paketleri" $?
pkg install -y python-pillow >/dev/null 2>&1 || true   # reportlab (AutoPentestX PDF raporu) için
pip install --upgrade pip wheel setuptools >/dev/null 2>&1

# ------------------------------------------------------------------ 2. Go araçları
baslik "2/6 Go araçları (derleme birkaç dakika sürebilir)"
for t in xsubfind3r xurlfind3r xcrawl3r; do
  echo -e "${SARI}-- $t${SIFIR}"; goarac "$t"; sonuc "$t" $?
done
echo -e "${SARI}-- katana (XSS Vibes «Gezip tara» için)${SIFIR}"
go install -v github.com/projectdiscovery/katana/cmd/katana@latest 2>&1 | tail -n 3
sonuc "katana" "${PIPESTATUS[0]}"

# ------------------------------------------------------------------ 3. pip ile kurulan komutlar
baslik "3/6 Python komut araçları"
echo -e "${SARI}-- Sherlock${SIFIR}"; pipk sherlock-project; sonuc "Sherlock" $?
echo -e "${SARI}-- phonenumbers (Telefon bilgisi)${SIFIR}"; pipk phonenumbers; sonuc "Telefon bilgisi" $?
echo -e "${SARI}-- sqlmap (AutoPentestX web taraması)${SIFIR}"; pipk sqlmap; sonuc "sqlmap" $?
echo -e "${SARI}-- User Scanner${SIFIR}"
if pipk user-scanner; then
  sonuc "User Scanner" 0
else
  # curl_cffi Android için hazır gelmeyebilir: onsuz kurmayı dene
  echo -e "${SARI}   Tam kurulum olmadı; curl_cffi olmadan deneniyor...${SIFIR}"
  pipk "httpx[http2]" socksio colorama rich && pip install --no-deps --upgrade user-scanner
  sonuc "User Scanner (curl_cffi'siz, kısmi)" $?
fi

# ------------------------------------------------------------------ 4. depolar
baslik "4/6 Depolar -> $ARAC_DIZIN"
depo s-r-e-e-r-a-j/WebSift WebSift && chmod +x "$ARAC_DIZIN/WebSift/WebSift/websift.sh"
sonuc "WebSift" $?
depo Shad0w-ops/H.I.V.E H.I.V.E && mkdir -p "$ARAC_DIZIN/H.I.V.E/output/"{shodan,intelx,sherlock}
sonuc "H.I.V.E (depo)" $?
depo faiyazahmad07/xss_vibes xss_vibes;                         sonuc "XSS Vibes (depo)" $?
depo Gowtham-Darkseid/AutoPentestX AutoPentestX;                sonuc "AutoPentestX (depo)" $?
depo HalilDeniz/TrafficWatch TrafficWatch;                      sonuc "TrafficWatch (depo)" $?
depo x4nth055/ethical-hacking-tools-python ethical-hacking-tools-python; sonuc "Ethical Hacking koleksiyonu" $?
depo yogsec/One-Liner-OSINT One-Liner-OSINT;                    sonuc "One-Liner OSINT (belge)" $?
depo dev-angelist/Ethical-Hacking-Tools Ethical-Hacking-Tools;  sonuc "Ethical Hacking Tools (belge)" $?

# ------------------------------------------------------------------ 5. depo bağımlılıkları
baslik "5/6 Depo bağımlılıkları"
echo -e "${SARI}-- H.I.V.E${SIFIR}"
pipk shodan requests pyyaml distro geocoder truecallerpy python-dotenv colorama \
  "git+https://github.com/IntelligenceX/Python"
sonuc "H.I.V.E bağımlılıkları" $?
echo -e "${SARI}-- XSS Vibes${SIFIR}"; pipk requests colorama wafw00f; sonuc "XSS Vibes bağımlılıkları" $?
echo -e "${SARI}-- AutoPentestX${SIFIR}"; pipk python-nmap requests reportlab sqlparse; sonuc "AutoPentestX bağımlılıkları" $?
echo -e "${SARI}-- TrafficWatch${SIFIR}"; pipk scapy colorama pyfiglet; sonuc "TrafficWatch bağımlılıkları" $?
echo -e "${SARI}-- Koleksiyon (ortak paketler)${SIFIR}"
pipk requests beautifulsoup4 colorama tqdm python-whois dnspython; sonuc "Koleksiyon ortak paketleri" $?

# ------------------------------------------------------------------ Termux uyarlamaları
# Kaynak kodları incelendi; Termux'ta takılan yerler root'suz karşılıklarıyla değiştiriliyor.
echo -e "${SARI}-- Termux uyarlamaları${SIFIR}"
H="$ARAC_DIZIN/H.I.V.E/hive.py"
if [ -f "$H" ]; then
  # 1) "sudo ile çalıştır" root kontrolü: araç root gerektiren tek modül (MAC değiştirme) dışında root istemiyor
  sed -i 's/^    if os.geteuid() != 0:/    if False:  # Termux: root kontrolü kapatıldı/' "$H"
  # 2) Gömülü Sherlock klasörü depoda boş geliyor: pip ile kurulan sherlock komutunu kullan
  sed -i 's#python Extras/sherlock/sherlock/sherlock.py {target}#sherlock {target}#' "$H"
  grep -q "if False:  # Termux" "$H"; sonuc "H.I.V.E uyarlaması (root kontrolü, Sherlock)" $?
fi
S="$ARAC_DIZIN/AutoPentestX/modules/scanner.py"
if [ -f "$S" ]; then
  # SYN (-sS), UDP (-sU) ve OS tespiti (-O) ham soket ister; root'suz TCP bağlantı taramasına (-sT) çevir.
  # OS tespiti, aracın kendi TTL (ping) yedeğine düşer.
  sed -i -e "s/arguments='-O -Pn'/arguments='-sT -Pn -F'/"          -e "s/arguments='-sS -sV -T4 -Pn --top-ports 1000'/arguments='-sT -sV -T4 -Pn --top-ports 1000'/"          -e "s/arguments='-sU -Pn --top-ports 20'/arguments='-sT -Pn --top-ports 20'/" "$S"
  ! grep -q -- "-sS\|-sU\|'-O " "$S"; sonuc "AutoPentestX uyarlaması (root'suz nmap)" $?
fi
W="$ARAC_DIZIN/WebSift/WebSift/websift.sh"
[ -f "$W" ] && chmod +x "$W"

echo -e "${SARI}-- Yerleşik betikler (çalışmayan araçların yerine yazılanlar)${SIFIR}"
mkdir -p "$HOME/.cache/arac-paneli"
if [ -f "$PANEL_DIZIN/yardimcilar/kanca.c" ]; then
  clang -shared -fPIC -O2 -o "$HOME/.cache/arac-paneli/kanca.so" "$PANEL_DIZIN/yardimcilar/kanca.c" -ldl
  sonuc "Trafik İzleyici kancası (kanca.so)" $?
fi
python "$PANEL_DIZIN/yardimcilar/agtara.py" --uretici-indir >/dev/null 2>&1
sonuc "Ağ Tarayıcı üretici veritabanı" $?
pipk instaloader >/dev/null 2>&1; sonuc "instaloader (OSINT-X Instagram yedeği)" $?

# ------------------------------------------------------------------ 6. isteğe bağlı
baslik "6/6 İsteğe bağlı"
if [ "$OLLAMA" = 1 ]; then
  pkg install -y ollama; sonuc "Ollama" $?
  echo "Model indirmek için: ollama serve &  ardından  ollama pull qwen2.5:1.5b"
else
  echo "Ollama atlandı (YZ Güvenlik Asistanı için: bash araclar-kur.sh --ollama)"
fi
if [ "$METASPLOIT" = 1 ]; then
  if pkg install -y metasploit; then sonuc "Metasploit" 0
  else
    echo -e "${SARI}Metasploit Termux deposunda bulunamadı. Topluluk kurulum betikleri resmi değildir;${SIFIR}"
    echo -e "${SARI}kurmadan önce betiğin içeriğini mutlaka oku.${SIFIR}"
    sonuc "Metasploit" 1
  fi
else
  echo "Metasploit atlandı (kurmak için: bash araclar-kur.sh --metasploit)"
fi
grep -q 'go/bin' "$HOME/.bashrc" 2>/dev/null || echo 'export PATH=$PATH:$HOME/go/bin' >> "$HOME/.bashrc"

# ------------------------------------------------------------------ özet
baslik "Özet"
for satir in "${OZET[@]}"; do echo -e "  $satir"; done
echo
echo -e "Kontrol:"
for k in nmap xsubfind3r xurlfind3r xcrawl3r katana sherlock user-scanner sqlmap tor torsocks proot clang ollama; do
  if command -v "$k" >/dev/null 2>&1; then echo -e "  ${YESIL}✔${SIFIR} $k"; else echo -e "  ${KIRMIZI}✘${SIFIR} $k"; fi
done
echo
echo -e "${KALIN}Bitti.${SIFIR} Panelde «↻ Listeyi yenile»ye bas; kurulan araçların yanındaki nokta yeşile döner."
