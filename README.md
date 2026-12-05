# Termux Araç Paneli

Termux ile tarayıcı arasında bir köprü. Telefondaki güvenlik/OSINT araçlarını bir web arayüzünden çalıştırır:

- **Araca göre şekillenen arayüz.** Bir araç seçildiğinde form, kayıttaki hazır eylemlerden (ör. Nmap → *Hızlı tarama*, *Port taraması*)
  ve aracın kendi `--help` çıktısından otomatik üretilir (argparse, Go `flag`, pflag biçimleri). Renk ve ikon kategoriye göre değişir;
  belge türü araçlarda README gösterilir, koleksiyonlarda önce betik seçilir, Terminal'de doğrudan kabuk açılır.
- **(i) bilgi.** Menüdeki her aracın yanında: ne yapar, nasıl kullanılır, root/internet gereksinimi, komut yolu, kaynak depo,
  algılanan seçenek sayısı, aracın ham `--help` çıktısı ve README.
- **Gerçek terminal.** Araçlar PTY içinde çalışır; renkli çıktı canlı akar, menülü araçlara giriş satırından yanıt verilir
  (Tab, ↑/↓, Esc, Ctrl+C, Ctrl+D tuşları). Birden çok iş aynı anda sekmelerde çalışır; sayfa yenilense de işler kaybolmaz.
- **Kur/Güncelle.** Kurulu olmayan araçlar tek düğmeyle `git clone` + `pip install -r requirements.txt` (ya da `pkg`/`go install`) ile kurulur.
- **Otomatik keşif.** `~/araclar` içine klonlanan ama kayıtta olmayan depolar da menüde "Keşfedilen" olarak çıkar.

Bağımlılık yok: yalnızca Python standart kütüphanesi.

## Kurulum (Termux)

```bash
pkg install -y git python
git clone <bu-depo> ~/arac-paneli-kaynak
bash ~/arac-paneli-kaynak/kur.sh --baslat
```

Sonraki seferlerde yalnızca:

```bash
panel            # 127.0.0.1:8095'te başlar ve tarayıcıyı açar
panel --lan      # aynı Wi-Fi'deki bilgisayardan erişim (anahtarı paylaşma!)
panel --port 9000
panel --yeni-anahtar
```

Termux:Widget kuruluysa ana ekrana **Arac-Paneli** kısayolu eklenebilir.

## Güvenlik

- Sunucu varsayılan olarak yalnızca `127.0.0.1`'i dinler.
- Her API isteği rastgele bir erişim anahtarı ister (`.token`, ilk açılışta adres çubuğundan `#t=…` ile alınır).
- Komutlar **kabuk üzerinden kurulmaz**; argv listesi olarak çalıştırılır. Form değerleri (`ali; rm -rf ~` gibi) tek argüman olarak
  geçer, komut enjeksiyonu yapılamaz. Seçim/sayı alanları sunucuda doğrulanır.
- `--lan` modunda anahtarı bilen herkes telefonda komut çalıştırabilir (Terminal aracı dahil). Yalnızca güvendiğin ağda kullan.

Araçları yalnızca kendi cihaz ve ağlarında ya da yazılı izin aldığın sistemlerde kullan.

## Araç ekleme

`araclar.json` içine bir kayıt ekle:

```json
{
  "id": "ornek", "ad": "Örnek Araç", "kategori": "OSINT",
  "konum": { "tur": "dizin", "yol": "{araclar}/ornek", "giris": "ornek.py" },
  "kaynak": "kullanici/ornek",
  "bilgi": { "ozet": "...", "ne_yapar": "...", "nasil": "...", "gereksinim": ["python"], "root": false, "internet": true },
  "eylemler": [
    { "id": "tara", "etiket": "Tara", "aciklama": "...",
      "alanlar": [ { "ad": "hedef", "etiket": "Hedef", "tur": "metin", "zorunlu": true, "ipucu": "ornek.com" },
                   { "ad": "hizli", "etiket": "Hızlı", "tur": "bayrak" } ],
      "komut": ["{giris}", { "alan": "hizli", "onek": "--fast" }, { "alan": "hedef", "onek": "-d" }] }
  ]
}
```

- `konum.tur`: `dizin` (depo), `komut` (PATH'teki program), `kabuk`, `koleksiyon` (çok betikli depo), `belge` (yalnızca README).
- Alan türleri: `metin`, `sayi`, `bayrak` (onay kutusu), `secim` (`secenekler` listesiyle).
- `eylemler` yazılmazsa form tamamen `--help` çıktısından üretilir. `"yardim_kesfi": false` bunu kapatır.
- `kur`: özel kurulum komutu (ör. `["pkg","install","-y","nmap"]`). Yoksa `kaynak` deposu klonlanır.
- Araç klasörü `ARAC_DIZIN` ortam değişkeniyle değiştirilebilir (varsayılan `~/araclar`).

## Dosyalar

| Dosya | Görev |
|---|---|
| `panel.py` | HTTP sunucusu, iş (PTY) yönetimi, canlı akış (SSE), komut kurma |
| `kesif.py` | Araç keşfi, giriş betiği tahmini, `--help` ayrıştırma, README |
| `araclar.json` | Araç kayıtları ve (i) bilgileri, kategori renkleri |
| `web/` | Arayüz (HTML/CSS/JS, çerçevesiz) |
| `kur.sh` | Termux kurulumu, `panel` komutu, widget kısayolu |
| `test_kesif.py` | `python -m unittest test_kesif` |
