# RehabSense Pro — Windows Kurulum Rehberi (v1.1, tam sistem + WiFi)

RehabSense Pro, el ve bilek rehabilitasyonu için giyilebilir sensör (ESP32 + MPU6050 + FSR406) tabanlı bir izleme ve analiz platformudur. Bu paket **v1.0, tam sistemdir (Faz 1–12)**. Bu dosya **kurulumu** anlatır; tüm özellikler ve her birinin nasıl test edileceği **`COMPLETE_TR.md`** dosyasındadır.

> **Uyarı:** RehabSense Pro bir mühendislik değerlendirme aracıdır, klinik olarak doğrulanmış bir tıbbi/tanı cihazı değildir. Simülasyon verisi her zaman "SIMULATED DATA" olarak işaretlenir.

---

## 1. Bu pakette neler var?

| Bileşen | Açıklama |
|---|---|
| Veri kaynakları | Simülatör (9 senaryo, hata enjeksiyonu), kayıt tekrar oynatma (replay), **ESP32 donanım modu: WiFi (TCP) veya USB** (otomatik yeniden bağlanma, bağlantı testi) — ayrıntı `WIFI_TR.md` |
| Protokol | ESP32 ile ortak JSON paket şeması, parser, sequence/zaman kontrolü (`docs/PROTOCOL.md`) |
| Sinyal işleme | Dinlenme ve maksimum kavrama kalibrasyonu, gyro bias düzeltme, complementary filtre, 15 Hz low-pass |
| Analiz | ROM, fleksiyon/ekstansiyon/kavrama tekrarları, SPARC akıcılık, tutma stabilitesi, FFT (Welch) 3–12 Hz salınım bandı, bilek–kavrama cross-correlation |
| Dashboard | 12 sayfa: Overview, Live Signals, 3D Hand, Wrist & ROM, Grip, Frequency Spectrum, Coordination, Sessions & Reports, History & Trends, Recordings, Calibration, Hardware, System |
| Seanslar | Takma kodlu katılımcılar, otomatik kaydedilen ve analiz edilen seanslar, SQLite geçmiş ve trendler, **PDF rapor** |
| Donanım | `firmware\RehabSense_ESP32` Arduino kodu (WiFi veya USB), donanımsız test için `tools\fake_esp32.py`, `wifi_firewall.bat` |
| Kalite | 188 otomatik test, `tools\validate_algorithms.py` ile ground-truth doğrulaması (`docs\VALIDATION.md`) |
| Windows script'leri | `setup.bat`, `run_server.bat`, `run_tests.bat`, `tools\check_environment.py` |

---

## 2. Gereksinimler

- Windows 10 veya 11 (64-bit)
- **Python 3.13 veya 3.12, 64-bit** — https://www.python.org/downloads/windows/
  - Kurulumda **"Add python.exe to PATH"** kutusunu işaretle.
  - "py launcher" seçeneği açık kalsın (varsayılan).
- Visual Studio Code + Microsoft "Python" eklentisi (önerilir)
- İlk kurulum için internet bağlantısı (paketler indirilir, ~150 MB)

Python sürümünü kontrol etmek için CMD'de:

```bat
py -0
```

Listede `3.13` veya `3.12` görmelisin (`-V:3.13 *` gibi).

---

## 3. Kurulum (adım adım)

> **Önceki faz kuruluysa (Faz 1–3):** ZIP'i yine `C:\Projects` içine çıkar ve "dosyaları değiştir" seç. `.venv` ve `data\` (kayıtların) korunur. Bu sürümde **3 yeni paket** var (PDF için `fpdf2`, `pillow`, `fonttools`), bu yüzden `setup.bat`'ı **mutlaka bir kez daha çalıştır**; yeni paketleri kurar ve 188 testi çalıştırır.

### Adım 1 — ZIP'in engelini kaldır (önerilir)

İnternetten indirilen ZIP'lerdeki `.bat` dosyaları Windows SmartScreen uyarısı verebilir.
`RehabSensePro_Windows_Complete.zip` → sağ tık → **Özellikler (Properties)** → alttaki **Engellemeyi kaldır (Unblock)** kutusunu işaretle → **Tamam**.

### Adım 2 — ZIP'i çıkar

ZIP'in içinde `RehabSensePro` adında tek bir klasör var. ZIP'e sağ tık → **Tümünü ayıkla (Extract All)** → hedef olarak **`C:\Projects`** yaz → **Ayıkla**.

Sonuç şöyle olmalı:

```
C:\Projects\RehabSensePro\setup.bat
C:\Projects\RehabSensePro\run_server.bat
C:\Projects\RehabSensePro\rehabsense\...
```

Dikkat: `C:\Projects\RehabSensePro\RehabSensePro\setup.bat` gibi **çift klasör** olmamalı. Olduysa içteki klasörü bir üst seviyeye taşı.

Komut satırıyla yapmak istersen (CMD, ZIP `İndirilenler` klasöründeyse):

```bat
mkdir C:\Projects
tar -xf "%USERPROFILE%\Downloads\RehabSensePro_Windows_Complete.zip" -C C:\Projects
dir C:\Projects\RehabSensePro
```

### Adım 3 — `setup.bat` dosyasına çift tıkla

`C:\Projects\RehabSensePro\setup.bat` dosyasına çift tıkla. "Windows bilgisayarınızı korudu" uyarısı çıkarsa: **Ek bilgi (More info)** → **Yine de çalıştır (Run anyway)**.

`setup.bat` sırasıyla şunları yapar:

1. Python 3.13 veya 3.12 (64-bit) bulur
2. `.venv` sanal ortamını oluşturur (bozuksa yeniden oluşturur)
3. pip'i günceller ve tüm paketleri `requirements-dev.txt`'den kurar
4. `tools\check_environment.py` ile ortamı kontrol eder
5. Tüm otomatik testleri çalıştırır

Beklenen çıktı (sürüm numaraları ve yollar biraz farklı olabilir):

```
================================================================
  RehabSense Pro - Windows setup (complete system v1.0)
  Folder: C:\Projects\RehabSensePro
================================================================

[1/5] Looking for Python 3.12 or 3.13 ...
      Found a supported Python using: py -3.13
Python 3.13.x

[2/5] Creating virtual environment .venv ...

[3/5] Upgrading pip ...
...
[3/5] Installing dependencies from requirements-dev.txt ...
      This can take a few minutes the first time.
...
Successfully installed fastapi-0.165.2 fpdf2-2.9.0 numpy-2.5.5 scipy-1.18.1 uvicorn-0.55.0 ...

[4/5] Checking the environment ...
================================================================
 RehabSense Pro - environment check
================================================================

1) Python
  [ OK ] Python 3.13.x (64-bit) at C:\Projects\RehabSensePro\.venv\Scripts\python.exe
  [ OK ] virtual environment active (C:\Projects\RehabSensePro\.venv)

2) Packages
  [ OK ] fastapi     0.165.2
  [ OK ] uvicorn     0.55.0
  [ OK ] numpy       2.5.5
  [ OK ] scipy       1.18.1
  [ OK ] pyserial    3.5
  [ OK ] fpdf2       2.9.0
  [ OK ] pillow      13.0.0
  [ OK ] fonttools   4.69.1
  [ OK ] websockets  17.4
  [ OK ] pytest      9.2.0
  [ OK ] httpx2      2.18.0

3) Project structure
  [ OK ] all 88 required files present in C:\Projects\RehabSensePro

4) Configuration
  [ OK ] sample rate 100.0 Hz
  [ OK ] low-pass cut-off 15.0 Hz < Nyquist 50.0 Hz
  [ OK ] serial baud rate 460800
  [ OK ] default mode 'simulation'
  [ OK ] default scenario 'combined_exercise'
  [ OK ] frontend folder C:\Projects\RehabSensePro\frontend
  [ OK ] server 127.0.0.1:8000
  [ OK ] folder writable (C:\Projects\RehabSensePro\data)
  [ OK ] folder writable (C:\Projects\RehabSensePro\data\recordings)
  [ OK ] folder writable (C:\Projects\RehabSensePro\data\logs)

5) Application modules
  [ OK ] 52 modules imported successfully

6) Network port
  [ OK ] port 8000 on 127.0.0.1 is free

7) Serial ports (information only, hardware not required)
  [INFO] no COM ports found (normal without the ESP32)

================================================================
 RESULT: ENVIRONMENT OK
================================================================

[5/5] Running automated tests ...
........................................................................ [ 41%]
........................................................................ [ 82%]
...............................                                          [100%]
188 passed in 50.xxs

================================================================
  SETUP COMPLETED SUCCESSFULLY

  Next step: double-click run_server.bat
  Dashboard: http://127.0.0.1:8000
================================================================

Press any key to continue . . .
```

COM port bölümünde bilgisayarına göre `COM1` gibi portlar görünebilir; bu normaldir.

### Adım 4 — `run_server.bat` dosyasına çift tıkla

Beklenen çıktı:

```
================================================================
  RehabSense Pro server

  Dashboard : http://127.0.0.1:8000
  API docs  : http://127.0.0.1:8000/docs

  The browser opens automatically when the server is ready.
  Press Ctrl+C in this window to stop the server.
================================================================

INFO:     Started server process [12345]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     127.0.0.1:5xxxx - "GET / HTTP/1.1" 200 OK
...
INFO:     127.0.0.1:5xxxx - "WebSocket /ws/live" [accepted]
INFO:     connection open
```

Tarayıcı otomatik açılır. Açılmazsa adresi elle yaz: **http://127.0.0.1:8000**

Windows Güvenlik Duvarı soru sorarsa "İzin ver" de; sunucu yalnızca bu bilgisayardan (127.0.0.1) erişilebilir.

Sunucuyu durdurmak: bu pencerede **Ctrl+C**. "Terminate batch job (Y/N)?" sorusuna **Y** yaz.

**Önemli:** Sunucu çalıştığı sürece bu pencere açık kalmalı.

---

## 4. Tarayıcıda ne görmelisin?

`http://127.0.0.1:8000` adresinde soldaki menüyle 12 sayfalık dashboard açılır, ilk sayfa **Overview**:

- **Sağ üstte rozetler:** mor **SIMULATION MODE**, yeşil **Live link**, yeşil **Backend online**
- **Mor "SIMULATED DATA" şeridi:** verinin sentetik olduğunu belirtir
- Canlı açı, kavrama, tekrar sayıları, ROM ve bağlantı kalitesi kartları

Her sayfanın ne gösterdiği ve **adım adım nasıl test edileceği `COMPLETE_TR.md`** dosyasındadır.

---

## 5. Testleri çalıştırmak

`run_tests.bat` dosyasına çift tıkla. Beklenen son satırlar:

```
tests/test_windows_compat.py::test_console_output_of_tools_is_ascii PASSED   [100%]

============================= 188 passed in 50.xxs =============================

================================================================
  ALL TESTS PASSED
================================================================
```

VS Code terminalinden çalıştırırken sonda tuşa basmamak için: `run_tests.bat --no-pause`

---

## 6. VS Code ile çalışmak

1. VS Code → **File → Open Folder** → `C:\Projects\RehabSensePro`
2. Terminali CMD yap: `Ctrl+Shift+P` → **Terminal: Select Default Profile** → **Command Prompt**, sonra yeni terminal aç.
3. Python yorumlayıcısını seç: `Ctrl+Shift+P` → **Python: Select Interpreter** → `.\.venv\Scripts\python.exe`
4. Terminal komutları:

```bat
.venv\Scripts\activate.bat
python tools\check_environment.py
run_tests.bat --no-pause
run_server.bat --reload
```

`--reload` ile kod dosyalarını kaydettiğinde sunucu otomatik yeniden başlar (geliştirme için).

Veri seti dosyası üretmek için (sunucu gerekmez):

```bat
python tools\generate_dataset.py
python tools\generate_dataset.py --scenario tremor_like_oscillation --seconds 120 --seed 7
python tools\generate_dataset.py --all --seconds 30
```

Simülasyonu tarayıcı olmadan terminalde görmek için:

```bat
python tools\stream_console.py
python tools\stream_console.py --scenario faulty_link --seconds 5
python tools\stream_console.py --scenario tremor_like_oscillation --raw
```

---

## 7. Elle kurulum (setup.bat yerine)

```bat
cd /d C:\Projects\RehabSensePro
py -3.13 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python tools\check_environment.py
python -m pytest -v
python -m uvicorn rehabsense.main:app --host 127.0.0.1 --port 8000
```

(Python 3.12 kullanıyorsan `py -3.13` yerine `py -3.12` yaz.)

---

## 8. Proje yapısı

```
RehabSensePro\
├── setup.bat, run_server.bat, run_tests.bat, wifi_firewall.bat    Windows script'leri
├── requirements.txt, requirements-dev.txt      Sabitlenmiş paket sürümleri
├── README.md, README_TR.md, COMPLETE_TR.md, WIFI_TR.md, PHASE2_TR.md, PHASE3_TR.md
├── docs\                      ARCHITECTURE, PROTOCOL, RECORDING_FORMAT, WEBSOCKET_API,
│                              ANALYSIS_METHODS, VALIDATION
├── rehabsense\                Python backend paketi
│   ├── main.py, config.py     Uygulama ve tüm ayarlar
│   ├── protocol\              schema.py, parser.py, sequence.py
│   ├── sources\               simülatör, replay, dataset, serial_source.py (USB), wifi_source.py (WiFi)
│   ├── processing\            calibration.py, filters.py, orientation.py, pipeline.py
│   ├── analysis\              engine (canlı), offline, repetitions, smoothness, stability,
│   │                          rom, spectrum, correlation
│   ├── storage\               recordings.py (.jsonl), database.py (SQLite)
│   ├── reports\               pdf_report.py, fonts\ (DejaVu)
│   ├── core\                  acquisition.py, broadcaster.py, sessions.py
│   └── api\                   REST ve WebSocket uç noktaları
├── frontend\                  index.html, css\, js\pages\ (13 sayfa modülü), vendor\ (Chart.js, three.js)
├── firmware\                  RehabSense_ESP32\RehabSense_ESP32.ino, README.md
├── tests\                     15 test dosyası, 188 test
├── tools\                     check_environment, stream_console, open_browser, generate_dataset,
│                              ws_monitor, fake_esp32, validate_algorithms
└── data\                      (çalışınca oluşur)
    ├── recordings\            kayıtlar (.jsonl)
    ├── logs\                  rehabsense.log
    └── rehabsense.db          SQLite veritabanı (katılımcılar, seanslar)
```

**Temel fikir:** Simülatör, ESP32'nin gönderdiği JSON satırlarının **aynısını** üretir ve bu satırlar aynı `PacketParser`'dan geçer. Donanım modu (`sources\serial_source.py`) sadece satırların kaynağını değiştirir; işleme, analiz ve dashboard aynı kalır.

### Simülasyon senaryoları

| Anahtar | İçerik |
|---|---|
| `rest_calibration` | El hareketsiz, kavrama yok (kalibrasyon/bias kontrolü) |
| `flexion_extension_slow` | Yavaş fleksiyon/ekstansiyon |
| `flexion_extension_fast` | Hızlı fleksiyon/ekstansiyon |
| `grip_release` | Bilek sabit, sık-tut-bırak döngüleri |
| `combined_exercise` | Bilek fleksiyonu ile senkron kavrama, kavrama 150 ms gecikmeli (varsayılan) |
| `tremor_like_oscillation` | Combined + 6 Hz, 1.5° sentetik salınım |
| `faulty_link` | Combined + %2 kayıp, %1 bozuk, %0.5 tekrar eden paket |
| `unstable_timing` | Combined + 4 ms zaman damgası sapması (timing warning testi) |
| `device_reset` | Combined; simüle ESP32 her 15 s'de yeniden başlar (reset testi) |

Aynı senaryo + aynı seed = birebir aynı veri (tekrarlanabilir testler için).

---

## 9. Sorun giderme

| Belirti | Çözüm |
|---|---|
| `[ERROR] Python 3.12 or 3.13 [64-bit] was not found.` | python.org'dan Python 3.13 (64-bit) kur, "Add python.exe to PATH" işaretle, pencereyi kapatıp `setup.bat`'ı tekrar çalıştır. |
| `python` yazınca Microsoft Store açılıyor | Ayarlar → Uygulamalar → Gelişmiş uygulama ayarları → **Uygulama yürütme diğer adları** → `python.exe` ve `python3.exe` kapat. (`py` launcher varsa gerek yok.) |
| `[ERROR] Installing packages failed.` | İnternet bağlantısını kontrol et; okul/şirket ağında proxy olabilir. Çıktının tamamını gönder. |
| `[ERROR] Port 8000 is already in use.` | Sunucu başka bir pencerede zaten çalışıyor; o pencereyi kapat veya doğrudan http://127.0.0.1:8000 aç. |
| Pencere hemen kapanıyor | `setup.bat`'ı CMD içinden çalıştır: `cd /d C:\Projects\RehabSensePro` sonra `setup.bat`. Hata mesajını gönder. |
| SmartScreen uyarısı | Adım 1'deki "Engellemeyi kaldır" veya "Ek bilgi → Yine de çalıştır". |
| Sayfa açılıyor ama grafikler boş | Rozetleri kontrol et. "Live link lost" ise sunucu penceresine bak. Tarayıcıda F12 → Console'daki hataları gönder. |
| Proje başka klasöre taşındı | `.venv` klasörünü sil ve `setup.bat`'ı tekrar çalıştır. |

Herhangi bir hatada: **çalıştırdığın komutu ve terminal çıktısının tamamını** gönder. Sunucu hataları ayrıca `data\logs\rehabsense.log` dosyasına yazılır; bu dosyayı da gönderebilirsin.

---

## 10. Bilinen sınırlamalar

- **Gerçek Windows'ta çalıştırılmadı:** yazılım Linux'ta Python 3.12 ve 3.13 ile test edildi; `.bat` dosyaları yalnızca statik olarak kontrol edildi.
- **Gerçek ESP32 ile test edilmedi:** donanım modu (USB ve WiFi) `loop://` ve `tools\fake_esp32.py` ile uçtan uca test edildi. Firmware ESP32 derleyicisiyle derlenmedi ve kartta çalıştırılmadı.
- **FSR yüzdesi** göreli bir değerdir (ADC'nin %'si ya da kişinin kendi maksimumunun %'si); kuvvet (Newton) değildir.
- Tek MPU6050 eklem açısını doğrudan ölçmez; ROM için tanımlı sensör yerleşimi ve sabit önkol gerekir (`firmware\README.md`).
- FFT bir salınım frekansı bildirir, tremor teşhisi koymaz. Cross-correlation iki sinyalin zaman ilişkisidir, klinik koordinasyon skoru değildir.
- Kayıt sırasında bilgisayar kapanırsa dosya "incomplete" olarak işaretlenir ama okunabilir kalır.
