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

- **Adım adım kullanım.** Her araç sayfasında «Nasıl kullanılır?» adımları, «Ne yapmak istiyorsun?» eylem kartları ve
  «✎ Örneği doldur» düğmesi var. Soru soran araçlarda (WebSift) panel yanıtları formdan alıp sırayla yazar; menülü araçlarda
  (H.I.V.E, Metasploit) terminalin üstünde hazır menü düğmeleri çıkar.
- **Tek düğmeyle kurulum.** Ana sayfadaki «Tüm araçları kur» düğmesi `araclar-kur.sh`'yi çalıştırır.

Panelin kendisi için bağımlılık yok: yalnızca Python standart kütüphanesi.

## Araçlar

| Araç | Ne işe yarar | Termux |
|---|---|---|
| Termux Terminali | Tarayıcıdan bash | ✔ |
| Sherlock | Kullanıcı adını 400+ sitede arar | ✔ |
| User Scanner | Kullanıcı adı / e-posta, 2700+ platform | ✔ (curl_cffi derlenemezse kısmi) |
| Telefon bilgisi | Numaranın ülke/hat türü/operatörü (çevrimdışı) | ✔ yerleşik |
| WebSift | Siteden e-posta, telefon, bağlantı çıkarır | ✔ |
| H.I.V.E | Çok modüllü OSINT menüsü | ✔ sahte root ile (MAC değiştirme hariç) |
| xsubfind3r / xurlfind3r / xcrawl3r | Alt alan adı, URL keşfi, site gezme | ✔ |
| Nmap | Ağ ve port tarama | ✔ (SYN/UDP/OS tespiti root ister) |
| TrafficWatch | PCAP dosyası analizi | ✔ |
| XSS Vibes | XSS testi | ✔ |
| AutoPentestX | Otomatik tarama + PDF rapor | ⚠ tam tarama gerçek root ister |
| Tor Geçidi | Tor'u başlat, IP göster/değiştir, otomatik IP değiştirme, Tor kabuğu | ✔ yerleşik |
| Metasploit | Sızma testi çerçevesi | ⚠ Termux deposunda olmayabilir (`--metasploit`) |
| Ethical Hacking Tools (Python) | Betik koleksiyonu | ✔ (betiğe göre) |
| One-Liner OSINT, Ethical Hacking Tools listesi | Belgeler | ✔ |

## Çalışmayan araçların yerine yazılan betikler

Bazı araçlar Termux'ta çalışmaz (root, systemd, Frida, PyTorch isterler). Kaynak kodları incelendi ve aynı işi aynı mantıkla
yapan, **root istemeyen** betikler `yardimcilar/` klasörüne yazıldı. Panel bunları kendisiyle getirir; orijinal aracın klasörü
varsa «Çalışmayanlar» altında nedeniyle birlikte görünür ve «→ … aracını aç» düğmesi karşılığına götürür.

| Orijinal | Neden çalışmaz | Yerine | Nasıl aynı işi yapar |
|---|---|---|---|
| NetProbe | scapy ile ham ARP (root) | **Ağ Tarayıcı** `agtara.py` | TCP yoklaması + ping ile ayaktaki cihazlar; NetBIOS/mDNS/ters DNS ile ad, NetBIOS'tan MAC, Wireshark veritabanından üretici. Canlı izleme (`-l`), üretici (`-m`) ve aralık (`-r`) süzgeci, CSV/JSON kaydı |
| GhostRoute, IPGhost | iptables, sudo, systemd | **Tor Geçidi** `torgecit.py` | Kendi torrc'si ile Tor; yeni IP için kontrol portuna `SIGNAL NEWNYM`; aralıklarla otomatik IP değiştirme; check.torproject.org ile sızıntı kontrolü; `torsocks --shell` ile Tor kabuğu |
| Deluder | Frida + root | **Trafik İzleyici** `trafik.py` + `kanca.c` | LD_PRELOAD kancasıyla `send/recv/sendto/recvfrom` ve `SSL_read/SSL_write` yakalanır (HTTPS şifresi çözülmüş görünür); araya giren TCP vekili modu |
| Neutron | PyTorch, 32 GB RAM | **YZ Güvenlik Asistanı** `yz-asistan.py` | Model Ollama ile çalışır; Türkçe güvenlik asistanı talimatı, dosya (tarama çıktısı) ekleme, sohbet modu |
| ToolHunt | PyTorch + FAISS | **Araç Bulucu** `aracbul.py` | Aynı 2860 araçlık liste; ToolHunt'taki BM25 puanlaması + Türkçe→İngilizce eş anlamlılar + bulanık ad eşleşmesi |
| osint-X | Gizlenmiş kod (denetlenemez) | **OSINT-X (açık kod)** `osintx.py` | Telefon numarası (çevrimdışı), IP konumu, herkese açık Instagram profili |
| Webspoilt | DDoS seçeneği içeriyor | **Site Bilgi** `site-bilgi.py` | DNS (DoH), HTTP yönlendirme + güvenlik başlıkları, TLS sertifikası, robots.txt, yaygın portlar, IP konumu, WHOIS. **DDoS kısmı yazılmadı.** |

Sınırlar: root olmadan telefonun *tüm* trafiği Tor'a yönlendirilemez (yalnızca Tor kabuğundaki komutlar); Android ARP tablosunu
gizlediği için MAC çoğu cihazda görünmez; Trafik İzleyici yalnızca Termux'ta başlatılan, OpenSSL/libc kullanan programları izler
(Android uygulamaları ve Go ile yazılmış araçlar izlenemez).

Hepsini kurmak için panelde ana sayfadaki düğme ya da:

```bash
bash ~/arac-paneli/araclar-kur.sh             # Metasploit hariç
bash ~/arac-paneli/araclar-kur.sh --metasploit
bash ~/arac-paneli/araclar-kur.sh --ollama     # YZ Güvenlik Asistanı için
```

## Kurulum (Termux)

İlk kurulum (panel + tüm araçlar, ardından panel açılır) — Termux'a tek satır olarak yapıştır:

```bash
pkg update -y && pkg install -y git python && git clone https://github.com/yuzay26-del/termux-arac-paneli ~/arac-paneli-kaynak && bash ~/arac-paneli-kaynak/kur.sh --araclar --baslat
```

Güncelleme:

```bash
cd ~/arac-paneli-kaynak && git pull && bash kur.sh --araclar --baslat
```

Yalnızca panel (araçları sonra panelden kurmak için): `bash ~/arac-paneli-kaynak/kur.sh --baslat`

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

- `konum.tur`: `dizin` (depo), `komut` (PATH'teki program), `kabuk`, `koleksiyon` (çok betikli depo), `belge` (yalnızca README),
  `yerlesik` (`yardimcilar/` içindeki betik; `moduller` ve `programlar` kurulu mu diye denetlenir).
- `calismaz`: Termux'ta çalışmama nedeni; `yerine`: karşılığı olan aracın `id`'si.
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
| `yardimcilar/` | Yerleşik betikler (telefon, agtara, torgecit, trafik + kanca.c, yz-asistan, aracbul, osintx, site-bilgi) ve ortak.py |
| `test_kesif.py`, `test_yardimcilar.py` | `python -m unittest test_kesif test_yardimcilar` |
