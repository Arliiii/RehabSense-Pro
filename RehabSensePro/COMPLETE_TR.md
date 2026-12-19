# RehabSense Pro v1.1 — Tam Sistem Rehberi (Faz 4–12 + WiFi)

Bu paket kalan tüm fazları (4–12) tek seferde içerir. Bu rehber **her özelliğin ne yaptığını
ve nasıl test edileceğini** adım adım anlatır. Kurulum ayrıntıları `README_TR.md`'de.

> **Uyarı:** RehabSense Pro bir mühendislik değerlendirme aracıdır, tıbbi/tanı cihazı değildir.
> Simülasyon verisi her yerde (dashboard, veritabanı, PDF) "SIMULATED" olarak işaretlenir.
> Analizdeki eşikler (ör. 10° tekrar başlangıcı) gürültüyü hareketten ayırmak için seçilmiş
> mühendislik parametreleridir, **klinik eşik değildir** (`docs\ANALYSIS_METHODS.md`).

---

## 0. Kurulum (önceki fazın üzerine)

1. Sunucu açıksa penceresinde **Ctrl+C** ile kapat.
2. `RehabSensePro_Windows_Complete.zip` → sağ tık → Özellikler → **Engellemeyi kaldır** → Tamam.
3. ZIP'i `C:\Projects` içine çıkar, "dosyaları değiştir" seç (`.venv` ve `data\` korunur).
4. **`setup.bat`'a çift tıkla.** Bu sürümde 3 yeni paket var (`fpdf2`, `pillow`, `fonttools`
   — PDF rapor için). Beklenen sonuç:
   - `[4/5]` bölümünde `RESULT: ENVIRONMENT OK`
   - `[5/5]` bölümünde `188 passed`
   - `SETUP COMPLETED SUCCESSFULLY`
5. **`run_server.bat`'a çift tıkla** → tarayıcı `http://127.0.0.1:8000` açar.

Testler yaklaşık 50 saniye sürer (seri port ve sahte ESP32 testleri gerçek zamanlı çalışır).
Windows Güvenlik Duvarı bir Python uyarısı gösterirse **İzin ver** de; testler yalnızca
`127.0.0.1` (bu bilgisayar) kullanır.

---

## 1. Fazlar ve nerede bulunur

| Faz | Ne eklendi | Dashboard sayfası |
|---|---|---|
| 4 | 12 sayfalı profesyonel dashboard, sol menü, ortak durum çubuğu | Hepsi |
| 5 | Kalibrasyon (dinlenme + maksimum kavrama), gyro bias düzeltme, complementary filtre | Calibration, Live Signals |
| 6 | ROM, fleksiyon/ekstansiyon/kavrama tekrarları, SPARC akıcılık, tutma stabilitesi | Wrist & ROM, Grip |
| 7 | FFT (Welch PSD), 3–12 Hz salınım bandı | Frequency Spectrum |
| 8 | Bilek–kavrama cross-correlation (gecikme ve r) | Coordination |
| 9 | three.js 3D el modeli, ölçülen açılarla hareket eder | 3D Hand |
| 10 | SQLite veritabanı, katılımcılar, seanslar, geçmiş/trend, PDF rapor | Sessions & Reports, History & Trends |
| 11 | ESP32 donanım modu (COM port), port testi, firmware, sahte ESP32 | Hardware (ESP32) |
| 12 | 32 yeni test, doğrulama aracı, dokümanlar | System, `docs\VALIDATION.md` |
| v1.1 | **WiFi bağlantısı** (TCP), 10 yeni test (toplam 188) — ayrıntı `WIFI_TR.md` | Hardware (ESP32) |

---

## 2. Sayfa sayfa test listesi

Aşağıdaki adımları sırayla yaparsan tüm sistemi denemiş olursun (~20 dakika).
Her adımın sonunda **beklenen sonuç** yazılı; farklı bir şey görürsen ekran görüntüsü gönder.

### 2.1 Overview (genel bakış)

1. Sunucu açılınca simülasyon otomatik başlar (`combined_exercise`, seed 42).
2. **Beklenen:** sağ üstte mor **SIMULATION MODE**, yeşil **Live link** ve **Backend online**;
   mor **SIMULATED DATA** şeridi; canlı açı ve kavrama grafiği; küçük 3D el; tekrar sayıları
   birkaç saniyede bir artar; **Recent events** listesinde `flexion repetition`,
   `grip repetition` gibi satırlar görünür.

### 2.2 Live Signals (canlı sinyaller)

1. Grafikler: **Wrist angle** (complementary filtre + yalnız ivmeölçer), **Angular velocity**
   (bias düzeltilmiş), **Acceleration**, **Grip pressure**.
2. **Data source** kartında senaryo **Faulty link test** → **Start simulation**.
   **Beklenen:** Link quality %100'ün altına iner, `lost` / `corrupt` sayıları artar.
3. Senaryoyu tekrar **Combined wrist + grip** yap → Start.
4. **Real-time link** kartı: RTT ~1–3 ms, `lost 0`. **Display rate** = 25 Hz →
   "samples/s shown" ≈ 25 olur (analiz yine 100 Hz ile çalışır).

### 2.3 Calibration (kalibrasyon) — Faz 5

Kalibrasyon, açıları nötr pozisyona göre ölçmek ve kavramayı kişinin kendi maksimumuna
göre yüzde vermek için yapılır.

1. **Step 1 · Rest calibration** kartında **Simulator: rest scenario** düğmesine bas
   (simülatörü hareketsiz el senaryosuna alır). Sonra **Start rest calibration**.
2. **Beklenen:** 3 saniyelik ilerleme çubuğu, ardından yeşil mesaj; **Current calibration**
   tablosunda gyro bias değerleri (yaklaşık 0–1.5 °/s), nötr pitch/roll ve FSR dinlenme seviyesi.
3. **Hata testi:** Senaryoyu **Combined** yapıp tekrar **Start rest calibration** →
   **Beklenen:** kırmızı "movement detected ... hold the hand still" mesajı. Yani hareket
   varken kalibrasyon reddedilir.
4. **Step 2 · Max grip:** **Simulator: grip scenario** → **Start max-grip calibration**
   (4 s). **Beklenen:** grip ölçeği "% of max grip" olur.
   Kavrama yokken denersen "grip too weak" hatası gelir.
5. **Reset calibration** her şeyi sıfırlar. Veri kaynağı tipi değişince (simülatör →
   donanım) kalibrasyon otomatik silinir, çünkü başka bir sensöre aittir.

### 2.4 Wrist & ROM — Faz 6

1. Senaryo **Combined wrist + grip** (Live Signals sayfasından) çalışırken bu sayfayı aç.
2. **Beklenen:**
   - Max flexion ≈ 45°, max extension ≈ 35° (simülatör değerleri), total arc ≈ 80°
   - ROM göstergesi (gauge) anlık açıyı gösterir
   - **Detected repetitions** tablosunda her tekrar: tip, tepe açı, süre, tepe hız,
     hız tepe sayısı, SPARC
   - **Smoothness and stability**: SPARC ortalaması ≈ −1.4 (yumuşak hareket),
     tutma (hold) sırasında açı SD'si < 0.2°
3. Live Signals'da **Add tremor-like oscillation** işaretle → Start. SPARC daha negatif
   olur (≈ −3), yani hareket "daha az akıcı" ölçülür.
4. **Reset counters** sayaçları sıfırlar (seans sırasında kilitlidir).

### 2.5 Grip — Faz 6

1. **Beklenen:** kavrama grafiği, tepe/ortalama, kavrama tekrar sayısı, tutma süresi,
   yükselme süresi (rise time). Ölçek: kalibrasyon yoksa "% of ADC", varsa "% of max grip".
2. FSR değeri **göreli basınçtır, Newton değildir** — sayfadaki "About the grip value" kartı bunu açıklar.

### 2.6 Frequency Spectrum (FFT) — Faz 7

1. Live Signals'da **Add tremor-like oscillation** işaretle (Frequency 6, Amplitude 1.5) → Start.
   ~10 saniye bekle.
2. **Beklenen:** PSD grafiğinde gölgeli 3–12 Hz bandında **6 Hz'de belirgin tepe**;
   "Peak frequency" ≈ 6.0 Hz, "Amplitude" ≈ 1.5°, **Distinct peak: yes**.
3. Tremor'u kapat → Start. ~10 s sonra **Distinct peak: no**.
4. Frequency'yi 9 Hz yap → tepe 9 Hz'e kayar.

"Distinct peak" = o frekansta periyodik bir salınım ölçüldü. **Tremor teşhisi değildir.**

### 2.7 Coordination (cross-correlation) — Faz 8

1. Senaryo **Combined wrist + grip** (kavrama bilekten 150 ms sonra gelir).
2. **Beklenen:** r(lag) eğrisi; **Lag ≈ +0.15 s** (pozitif = kavrama bilek hareketini takip
   ediyor), r ≈ 0.9; altta bilek ve kavrama sinyalleri üst üste.
3. Senaryo **Grip and release** (bilek sabit) → "one of the signals does not change"
   mesajı: bilek hareket etmediği için korelasyon hesaplanmaz (doğru davranış).

### 2.8 3D Hand — Faz 9

1. **Beklenen:** önkol sabit, el bilekten ölçülen açıyla yukarı-aşağı hareket eder;
   kavrama arttıkça parmaklar kapanır. **Live orientation** kartında pitch/roll/grip değerleri.
2. Fareyle sürükle → kamera döner; tekerlek → yakınlaştırma; **Reset camera**.
3. Model yalnızca ölçülen bilek açısını ve kavramayı gösterir; parmakların tek tek
   ölçümü yoktur (sensörde yok).

### 2.9 Sessions & Reports (seans ve PDF) — Faz 10

1. Live Signals'da senaryoyu **Combined wrist + grip** yap (çalışıyor olmalı).
2. **Measurement session** kartında Subject code = `S001`, egzersiz seç, not yaz (isteğe bağlı)
   → **▶ Start session**.
3. **Beklenen:** üst çubukta kırmızı seans rozeti ve süre; seans sırasında analiz sıfırlama
   ve aynı anda ikinci kayıt engellenir.
4. ~30 saniye bekle → **■ Stop**. Kayıt otomatik analiz edilir (1 saniyeden kısa).
5. **Beklenen:** **All sessions** tablosunda yeni satır, durum `completed`, `sim` etiketi.
   Satırdaki **Open** → ROM, tekrarlar, SPARC, tutma, kavrama, spektrum, korelasyon,
   doğrulama (simülatörde gerçek açıyla karşılaştırma: RMSE < 1°).
6. **PDF** düğmesi → rapor indirilir/açılır. **Beklenen içerik:** "SIMULATED DATA" bandı,
   metrik kartları, açı/kavrama grafikleri, tekrar tablosu, PSD ve korelasyon grafikleri,
   tutma stabilitesi, trend (birden fazla seans varsa), doğrulama, yöntemler ve sınırlamalar.
7. Kodlar takma addır (`S001`); isim isteğe bağlıdır ve yalnızca bu bilgisayardaki
   veritabanında (`data\rehabsense.db`) tutulur.

### 2.10 History & Trends (geçmiş) — Faz 10

1. Aynı `S001` koduyla 2–3 seans daha yap (bir tanesinde hızı 1.5× yap, birinde tremor aç).
2. History sayfasında **Subject** = S001.
3. **Beklenen:** ROM, tekrar, SPARC ve kavrama trend grafiklerinde her seans bir nokta;
   alttaki tabloda seanslar, her birinde **Open** ve **PDF**.
4. Sağdaki kartta katılımcı adını/notunu düzenle → **Save**; **New subject** ile yeni kod oluştur.

### 2.11 Recordings & Datasets

1. **Generate a simulated dataset**: Scenario = Tremor-like oscillation, 60 s → **Generate dataset**.
2. Tabloda yeni kayıt → **Analyse** (üstte "Analyse as subject" = `S002`).
   **Beklenen:** kayıt bir seans olarak analiz edilir ve Sessions sayfasında görünür.
3. **Replay** → kaydı canlı gibi tekrar oynatır (rozet REPLAY MODE). **Download** → `.jsonl`.

### 2.12 Hardware (ESP32) — Faz 11, ESP32 olmadan test (USB yolu)

**WiFi** ile bağlanma ve WiFi testi için: **`WIFI_TR.md`** (bölüm 4 ve 5). Aşağıdaki adımlar USB yolunu test eder.

Gerçek kart olmadan donanım modunu **sahte ESP32** ile deneyebilirsin. Sahte ESP32,
gerçek firmware ile aynı satırları bir TCP portundan gönderir; yazılım aynı seri port
kodunu (`pyserial`) kullanır.

1. İkinci bir CMD penceresi aç:
   ```bat
   cd /d C:\Projects\RehabSensePro
   .venv\Scripts\activate.bat
   python tools\fake_esp32.py
   ```
   **Beklenen:** `Fake ESP32 listening on 127.0.0.1:7777 ...`
2. Dashboard → **Hardware (ESP32)** → **USB cable** → Port alanına `socket://127.0.0.1:7777` yaz.
3. **Test connection** → **Beklenen:** verdict **ok**, sample rate ≈ 100 Hz, cihaz adı
   ve boot log satırları.
4. **Connect** → **Beklenen:** rozet **HARDWARE MODE**, canlı veri akar; sahte ESP32
   kendini "simulated" olarak bildirdiği için **SIMULATED DATA** şeridi yine görünür
   (gerçek ölçüm gibi gösterilmez).
5. Sahte ESP32 penceresinde **Ctrl+C** → dashboard bağlantı kopmasını gösterir ve 2 saniyede
   bir yeniden bağlanmayı dener; `python tools\fake_esp32.py`'yi tekrar başlatınca kendiliğinden
   bağlanır.
6. **Disconnect** → simülasyona dönmek için Live Signals'da **Start simulation**.

Hata senaryoları: Port alanına `COM99` yaz → **Test connection** → verdict
`cannot_open` ve ipuçları (port adı, portu başka bir program kullanıyor vb.).

### 2.13 Hardware — gerçek ESP32 ile USB kablosuyla (WiFi için `WIFI_TR.md`)

1. `firmware\README.md`'deki bağlantıları yap (MPU6050: SDA 21, SCL 22; FSR406: GPIO34 +
   10 kΩ GND'ye).
2. Kodun başında `#define LINK_MODE LINK_USB` yap (varsayılan WiFi'dır), sonra Arduino IDE 2 ile `firmware\RehabSense_ESP32\RehabSense_ESP32.ino`'yu yükle
   (ESP32 Dev Module). Serial Monitor 460800 baud'da hello satırı ve saniyede 100 JSON
   satırı görünmeli. **Sonra Serial Monitor'u kapat** (Windows'ta bir portu tek program açabilir).
3. Dashboard → Hardware → **Refresh ports** → CP210x/CH340 olarak işaretli portu seç
   (ör. `COM5`) → **Test connection** → verdict **ok** → **Connect**.
4. Elin sırtına sensörü yerleştir: +x parmak uçlarına, +y başparmağa, +z elin sırtından
   dışarı. Farklı takılırsa `rehabsense\config.py` → `SensorMountingConfig` değiştirilir.
5. **Calibration** sayfasında önce dinlenme kalibrasyonu (eli masada hareketsiz tut),
   sonra maksimum kavrama kalibrasyonu yap.
6. Bir seans kaydet ve PDF'i kontrol et. Rapor "SIMULATED" bandı **olmadan** gelmeli.

**Bu adımlar henüz gerçek kartla denenmedi.** İlk denemede sorun çıkarsa Hardware
sayfasındaki **Test connection** sonucunun ekran görüntüsünü ve `data\logs\rehabsense.log`
dosyasını gönder.

### 2.14 System

Çalışma ortamı, kütüphane sürümleri, açık WebSocket bağlantıları (istemci no, hız,
gönderilen/düşürülen mesaj), mimari ve protokol tablosu.

---

## 3. Komut satırı araçları

| Komut | Ne yapar |
|---|---|
| `python tools\check_environment.py` | Python, paketler, 88 dosya, ayarlar, modüller, port kontrolü |
| `python tools\validate_algorithms.py` | Her senaryoyu üretir, analiz eder, gerçek değerlerle karşılaştırır (~5 s) |
| `python tools\fake_esp32.py` | Sahte ESP32 (`--scenario tremor_like_oscillation`, `--port 7777`) |
| `python tools\generate_dataset.py --all --seconds 30` | Tüm senaryolardan veri seti |
| `python tools\ws_monitor.py --clients 5` | WebSocket yük ve gecikme testi |
| `python tools\stream_console.py` | Veriyi terminalde göster |
| `run_tests.bat` | 188 otomatik test |

`validate_algorithms.py` beklenen çıktı (özet, `docs\VALIDATION.md`'de tam tablo):

```
combined_exercise           0.80    1.48   9/9     8/8      9    44.8/45.0   -1.43 ...  0.151
tremor_like_oscillation     1.56    4.22   9/9     9/9      9    47.6/46.5   -3.22    6.00    1.50  yes ...
```

---

## 4. Ne doğrulandı, ne doğrulanmadı (dürüst liste)

**Doğrulandı (Linux, Python 3.12 ve 3.13):**

- 188 otomatik testin tamamı iki Python sürümünde de geçti; ZIP'ten temiz çıkarılmış kopyada da.
- Algoritmalar simülatörün gerçek değerleriyle: açı RMSE 0.6–1.6°, tekrar sayıları gerçekle
  aynı (cihaz reset'inde o anki tekrar bilerek atılır), 6 Hz salınım 6.00 Hz / 1.50° bulundu,
  kavrama gecikmesi 0.151 s (gerçek 0.150 s), salınımsız senaryolarda yanlış "distinct peak" yok.
- Seans akışı: başlat → durdur → analiz → veritabanı → PDF (açılıp sayfa sayfa görsel kontrol edildi).
- Donanım modu: `loop://` sanal port ve sahte ESP32 ile `socket://` üzerinden uçtan uca
  (100 Hz akış, port testi, bağlantı kopunca yeniden bağlanma).
- Dashboard'un 12 sayfası headless Chrome'da açıldı, ekran görüntüleriyle kontrol edildi,
  JavaScript hatası yok.

**Doğrulanmadı:**

- **Gerçek Windows'ta çalıştırma.** `.bat` dosyaları yalnızca statik kontrol edildi
  (ASCII, CRLF, parantez dengesi); Windows'ta çalıştırılmadı.
- **Gerçek ESP32, MPU6050, FSR406 ve Windows COM portu.** Sürücüler, DTR/RTS davranışı,
  USB kopmaları gerçek kartla denenmedi.
- **Firmware** ESP32 derleyicisiyle derlenmedi ve kartta çalıştırılmadı (yalnızca PC'de
  g++ ile sözdizimi kontrolü).
- 3D görünüm (WebGL) yalnızca headless Chrome'un yazılımsal grafik sürücüsüyle denendi.
- İnsan bileğinde doğruluk (gonyometre karşılaştırması gerekir) ve Newton cinsinden kuvvet.

---

## 5. Sorun giderme (yeni özellikler)

| Belirti | Çözüm |
|---|---|
| `setup.bat` `fpdf2` kurarken hata | İnternet bağlantısı; çıktının tamamını gönder |
| PDF düğmesi 409 hatası | Seans `completed` değil (ör. 50'den az örnek). Daha uzun bir seans kaydet |
| Kalibrasyon "movement detected" | Simülatörde **rest scenario**'ya geç; gerçek sensörde eli tamamen hareketsiz tut |
| Hardware "cannot_open" | Port adı yanlış veya Arduino Serial Monitor / başka program portu açık |
| Hardware "invalid_data" | Baud hızı farklı (firmware 460800 olmalı) |
| Hardware "no_data" | Firmware çalışmıyor; karttaki EN/RST düğmesine bas; şarj-only kablo olabilir |
| 3D el görünmüyor | Tarayıcı WebGL desteklemiyor; Chrome/Edge güncelle, donanım hızlandırmayı aç |
| Seans sırasında sunucu kapandı | Seans `failed` olarak işaretlenir; ham kayıt `data\recordings`'de kalır ve **Analyse** ile yeniden analiz edilebilir |

Herhangi bir hatada **çalıştırdığın komutu, terminal çıktısının tamamını** ve
`data\logs\rehabsense.log` dosyasını gönder.
