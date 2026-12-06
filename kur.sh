#!/data/data/com.termux/files/usr/bin/bash
# Termux Araç Paneli kurulumu
#   bash kur.sh            -> kurar, 'panel' komutunu oluşturur
#   bash kur.sh --baslat   -> kurduktan sonra paneli başlatır
#   bash kur.sh --araclar  -> paneli kurar, ardından tüm araçları kurar (araclar-kur.sh)
#   Seçenekler birlikte verilebilir: bash kur.sh --araclar --baslat
set -e
BASLAT=0; ARACLAR=0; EK=()
for arg in "$@"; do
  case "$arg" in --baslat) BASLAT=1 ;; --araclar) ARACLAR=1 ;; --metasploit|--ollama) EK+=("$arg") ;; esac
done
KAYNAK="$(cd "$(dirname "$0")" && pwd)"
HEDEF="$HOME/arac-paneli"

echo "[1/4] Paketler"
yes | pkg update -y >/dev/null 2>&1 || true
pkg install -y python git >/dev/null

echo "[2/4] Dosyalar -> $HEDEF"
if [ "$KAYNAK" != "$HEDEF" ]; then
  mkdir -p "$HEDEF"
  # Kullanıcının araclar.json üzerinde yaptığı değişiklikleri ezme
  if [ -f "$HEDEF/araclar.json" ] && ! cmp -s "$KAYNAK/araclar.json" "$HEDEF/araclar.json"; then
    cp "$HEDEF/araclar.json" "$HEDEF/araclar.json.yedek"
    echo "      eski araclar.json -> araclar.json.yedek"
  fi
  cp -r "$KAYNAK/panel.py" "$KAYNAK/kesif.py" "$KAYNAK/araclar.json" "$KAYNAK/araclar-kur.sh" \
        "$KAYNAK/web" "$KAYNAK/yardimcilar" "$HEDEF/"
fi

echo "[3/4] 'panel' komutu"
cat > "$PREFIX/bin/panel" <<EOF
#!/data/data/com.termux/files/usr/bin/bash
exec python "$HEDEF/panel.py" --ac "\$@"
EOF
chmod +x "$PREFIX/bin/panel"

echo "[4/4] Termux:Widget kısayolu (~/.shortcuts/Arac-Paneli)"
mkdir -p "$HOME/.shortcuts"
cat > "$HOME/.shortcuts/Arac-Paneli" <<EOF
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock 2>/dev/null || true
exec python "$HEDEF/panel.py" --ac
EOF
chmod +x "$HOME/.shortcuts/Arac-Paneli"

grep -q 'go/bin' "$HOME/.bashrc" 2>/dev/null || echo 'export PATH=$PATH:$HOME/go/bin' >> "$HOME/.bashrc"

echo
echo "Panel kuruldu. Başlatmak için:  panel"
echo "Yerel ağdan erişim için:        panel --lan"
if [ "$ARACLAR" = 1 ]; then
  echo; echo "Araçlar kuruluyor (10-30 dk)…"
  set +e
  bash "$HEDEF/araclar-kur.sh" "${EK[@]}"
  set -e
fi
[ "$BASLAT" = 1 ] && exec panel
exit 0
