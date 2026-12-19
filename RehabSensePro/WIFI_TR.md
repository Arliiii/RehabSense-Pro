# RehabSense Pro v1.1 — WiFi bağlantısı ve verilerin değerlendirilmesi

Bu sürümde ESP32'nin verisi **WiFi ile** gelebiliyor. USB kablosu da hâlâ çalışıyor.
İki bağlantıda da ESP32 aynı JSON satırlarını gönderiyor ve yazılım bunları aynı parser,
aynı işleme ve aynı analizden geçiriyor. Yani dashboard, seanslar, PDF raporlar ve analizler
WiFi'de de aynen çalışır.

---

## 1. Ne değişti?

| Dosya | Değişiklik |
|---|---|
| `rehabsense\sources\wifi_source.py` | Yeni WiFi (TCP) veri kaynağı, otomatik yeniden bağlanma |
| Dashboard → **Hardware (ESP32)** | "USB cable / WiFi" seçimi, ESP32 adresi, PC'nin IP adresleri, WiFi bağlantı testi |
| `firmware\RehabSense_ESP32\RehabSense_ESP32.ino` | WiFi desteği (v1.1.0): `LINK_MODE`, `WIFI_SSID`, `WIFI_PASSWORD`, `PC_IP` |
| `wifi_firewall.bat` | Windows Güvenlik Duvarı kuralı (sadece "ESP32 PC'ye bağlanır" modu için) |
| `tools\fake_esp32.py` | `--connect` seçeneği: sahte ESP32 PC'ye WiFi istemcisi gibi bağlanır |
| `tests\test_wifi.py` | 10 yeni test (toplam 188) |
| `docs\PROTOCOL.md` | Bölüm 3b: WiFi taşıma kuralları |

Kurulum: sunucuyu kapat, ZIP'i `C:\Projects` içine çıkar ("dosyaları değiştir"),
**`setup.bat`'ı bir kez çalıştır** (yeni paket yok; 188 testi çalıştırır), sonra `run_server.bat`.

---

## 2. Hangi yöntemi seçtim ve neden?

**TCP** kullanılıyor, varsayılan yön de **"PC, ESP32'ye bağlanır"**.

- **Neden TCP?** 100 Hz × ~150 bayt ≈ saniyede 15 KB eder, bu WiFi için çok az. TCP her
  satırı bir kez ve sırasıyla teslim eder. UDP yoğun bir ağda paketleri sessizce kaybedebilir
  ya da sırasını karıştırabilir. WebSocket ise tek yönlü bir veri akışında ESP32'ye yalnızca
  ek kütüphane yükü getirir.
- **Neden PC bağlanıyor?** Dışarı giden bağlantı için Windows Güvenlik Duvarı'na kural eklemek
  gerekmez. Ayrıca firmware'in PC'nin IP adresini bilmesi gerekmez (PC'nin IP'si her ağa
  bağlanışta değişebilir).
- **Zaman ekseni:** Analiz, ESP32'nin kendi zaman damgasını (`timestamp_ms`) kullanır.
  WiFi gecikmesi verinin PC'ye *ne zaman* geldiğini değiştirir ama ölçülen açıyı, frekansı
  ya da gecikmeyi (lag) değiştirmez.
- **Kopmalar:** 3 saniye veri gelmezse yazılım bağlantıyı kapatıp yeniden açar. Bu arada
  kaybolan paketler "lost" olarak sayılır ve link quality'de görünür.

İkinci seçenek olan **"ESP32, PC'ye bağlanır"** da destekleniyor (`LINK_WIFI_CLIENT`). Bunun
için firmware'e PC'nin IP'sini yazmak ve güvenlik duvarı kuralı eklemek gerekir.

---

## 3. Takım arkadaşının yapacakları (firmware ayarları)

`firmware\RehabSense_ESP32\RehabSense_ESP32.ino` dosyasının en üstündeki **USER SETTINGS** bölümü:

```cpp
#define LINK_MODE LINK_WIFI_SERVER          // önerilen
static const char *WIFI_SSID = "YOUR_WIFI_NAME";        // WiFi adı (2.4 GHz!)
static const char *WIFI_PASSWORD = "YOUR_WIFI_PASSWORD"; // WiFi şifresi
static const char *PC_IP = "192.168.1.100";             // sadece LINK_WIFI_CLIENT için
```

1. `WIFI_SSID` ve `WIFI_PASSWORD`'u doldur. ESP32 **sadece 2.4 GHz** ağlara bağlanabilir.
2. **Okul WiFi'si (eduroam vb.) genelde çalışmaz:** kullanıcı adıyla giriş ister ve cihazların
   birbirini görmesini engeller. En kolayı **telefonun hotspot'u** (iPhone'da "Uyumluluğu
   en üst düzeye çıkar" açık olsun) ya da evdeki modem. PC de **aynı ağa** bağlı olmalı.
3. Arduino IDE 2'de kartı seç (ESP32 Dev Module) → **Upload**.
4. **Serial Monitor**'u 460800 baud'da aç. Şuna benzer bir satır görünmeli:
   ```
   WiFi connected. Dashboard: Hardware -> WiFi -> PC connects to ESP32, address 192.168.43.57 (or rehabsense.local), port 3333. Signal -55 dBm
   ```
   Bu IP adresini Behar'a gönder. Sinyal −70 dBm'den kötüyse (ör. −80) ESP32'yi yönlendiriciye yaklaştır.
5. WiFi şifresini paylaşılan bir Git deposuna gönderme.

**`LINK_WIFI_CLIENT` kullanılacaksa:** Dashboard → Hardware → WiFi → **ESP32 connects to PC**
sayfasında "This PC's address" yazan IP'yi `PC_IP`'ye yaz, ardından yükle.

---

## 4. Dashboard'da bağlanma (Behar)

**Önerilen mod (PC → ESP32):**

1. Dashboard → **Hardware (ESP32)** → **WiFi** → **PC connects to ESP32**.
2. ESP32 address: Serial Monitor'daki IP'yi yaz (ör. `192.168.43.57`) ya da `rehabsense.local`
   dene. Port: `3333`.
3. **Test connection** → beklenen sonuç: "Valid data received", yaklaşık 100 Hz, cihaz adı `rehabsense-esp32`.
4. **Connect** → rozet **HARDWARE MODE** olur ve canlı veri akar. Bu gerçek ölçüm olduğu için
   SIMULATED şeridi **görünmez**.
5. Sonra **Calibration** sayfasında önce dinlenme, sonra maksimum kavrama kalibrasyonunu yap.

`rehabsense.local` bulunamazsa IP adresini kullan (bu ad bazı Windows/ağ kombinasyonlarında çözülemiyor).

**Alternatif mod (ESP32 → PC):**

1. Bir kez: `wifi_firewall.bat` → sağ tık → **Yönetici olarak çalıştır**. Bu, TCP 5005 portunu
   yalnızca yerel ağdan gelen bağlantılara açar. Kaldırmak için yönetici olarak `wifi_firewall.bat remove` çalıştır.
2. Hardware → WiFi → **ESP32 connects to PC** → **Connect** (dinlemeye başlar).
3. ESP32'yi aç ya da resetle. Birkaç saniye içinde bağlanır.

---

## 5. ESP32 olmadan WiFi testi

İkinci bir CMD penceresinde:

```bat
cd /d C:\Projects\RehabSensePro
.venv\Scripts\activate.bat
python tools\fake_esp32.py
```

Dashboard → Hardware → WiFi → PC connects to ESP32 → address `127.0.0.1`, port `7777`
→ Test connection → Connect. Beklenen: 100 Hz akış (sahte veri olduğu için SIMULATED şeridi görünür).

Alternatif modu test etmek için önce dashboard'da **ESP32 connects to PC** → Connect, sonra:

```bat
python tools\fake_esp32.py --connect 127.0.0.1:5005
```

Kopma testi: sahte ESP32 penceresinde Ctrl+C → dashboard "disconnected" gösterir. Tekrar
başlatınca birkaç saniye içinde kendiliğinden bağlanır.

---

## 6. Gelen verilerle ne yapabilirim, nasıl değerlendiririm?

### 6.1 Yazılım her pakette otomatik olarak ne hesaplıyor?

ESP32 sadece ham değer gönderir (ivme, açısal hız, FSR). Yazılım bunlardan şunları çıkarır:

| Ölçüt | Ne anlatır | Nasıl okunur | Sayfa |
|---|---|---|---|
| Bilek açısı, ROM | Fleksiyon/ekstansiyon açıklığı (°) | Aynı kişide seanslar arasında artış = daha geniş hareket | Wrist & ROM |
| Tekrar sayısı | Fleksiyon, ekstansiyon ve kavrama tekrarları | Egzersiz protokolüne uyum | Wrist, Grip |
| SPARC | Hareketin akıcılığı | 0'a yakın = daha akıcı (minimum-jerk ≈ −1.4); daha negatif = kesik kesik | Wrist & ROM |
| Hız tepe sayısı | Bir harekette kaç "duraklama-hızlanma" var | 1 = tek parça, düzgün hareket | Wrist & ROM |
| Tutma stabilitesi | Pozisyonu tutarken açının SD'si ve hız RMS'si | Küçük = daha sabit tutuş | Wrist & ROM |
| Kavrama | Tepe ve ortalama, tutma süresi, yükselme süresi | % kendi maksimumu (kalibrasyonla) | Grip |
| Spektrum (FFT) | 3–12 Hz bandında periyodik salınım | Frekans (Hz) ve genlik (°); **tanı değildir** | Frequency Spectrum |
| Cross-correlation | Kavramanın bilek hareketine göre gecikmesi | Lag (s) ve r; zamanlama tutarlılığı | Coordination |
| Link quality | Kaybolan paket oranı | %99'un altı = WiFi sorunu, sonuçlara dikkat | Live Signals |

### 6.2 Önerilen değerlendirme akışı

1. **Standart bir egzersiz protokolü belirle** ve her seansta aynısını uygula. Örneğin önkol
   masada, avuç içi aşağı; 10 fleksiyon-ekstansiyon, 5 sn ara, 10 kavrama-bırakma, 3 × 5 sn
   tutma. Protokol aynı olmazsa seanslar karşılaştırılamaz.
2. **Her seansın başında kalibrasyon** yap (dinlenme + maksimum kavrama). Sensör çıkarılıp
   takıldığında kalibrasyonu tekrarla.
3. **Sessions & Reports** → katılımcı kodu (`S001`) → Start session → protokol → Stop.
4. **PDF raporu** kaydet; her seansın ölçütleri veritabanına da yazılır.
5. **History & Trends** → aynı katılımcının seanslarını karşılaştır. Değerlendirme **kişinin
   kendi önceki seanslarına göre** yapılır. Yazılımda "normal değer" ya da klinik eşik yok ve
   olmamalı: bunlar ancak bir klinik çalışmayla belirlenebilir.

### 6.3 Projen için doğrulama deneyleri (raporuna yazabileceğin kısım)

Bunlar, sistemin ne kadar doğru ölçtüğünü göstermek için mühendislik deneyleridir:

| Deney | Nasıl | Sonuç olarak ne yazılır |
|---|---|---|
| Açı doğruluğu | Gonyometre ile eli 0°, ±20°, ±40°, ±60°'de sabitle, her açıda 5 s ölç (3 tekrar) | Ortalama fark ve SD (Bland-Altman grafiği) |
| Tekrar sayımı | Sayılı 20 tekrar yap (yavaş, normal, hızlı) | Yazılımın saydığı / gerçek sayı |
| Tekrarlanabilirlik | Aynı kişi, aynı gün, 3 seans | ROM ve SPARC için seanslar arası fark (CV %) |
| FSR kalibrasyonu | Bilinen ağırlıklar (ör. 100 g – 2 kg) koy, ham değeri kaydet | Kuvvet–ADC eğrisi (doğrusal değildir) |
| WiFi güvenilirliği | 1 m, 5 m, 10 m ve duvar arkasında 5'er dakika kayıt | Link quality %, kayıp paket sayısı |
| Algoritma doğrulaması | `python tools\validate_algorithms.py` | Simülatöre göre hata (`docs\VALIDATION.md`) |

### 6.4 Ham veriyi kendin analiz etmek istersen

Her seans `data\recordings\` altında `.jsonl` dosyası olarak saklanır (Recordings sayfasında
**Download**). Bu dosyalar Python ile açılabilir (format: `docs\RECORDING_FORMAT.md`):

```python
import json
rows = [json.loads(l) for l in open("kayit.jsonl", encoding="utf-8")]
```

Ayrıca bir kaydı **Analyse** düğmesiyle yeniden analiz edip seans olarak kaydedebilirsin.

---

## 7. Ne doğrulandı, ne doğrulanmadı?

**Doğrulandı (Linux, Python 3.12 ve 3.13):**

- WiFi kaynağı iki yönde de sahte ESP32 ile uçtan uca test edildi: 100 Hz akış, cihaz bilgisi,
  bağlantı testi.
- Bağlantının kopması, hiç bağlanamama ve "bağlı ama veri gelmiyor" (ESP32'nin kapanması)
  durumlarında otomatik yeniden bağlanma test edildi.
- 188 otomatik testin hepsi geçti.
- Firmware'in üç modu da (USB, WiFi server, WiFi client) PC'de taklit başlık dosyalarıyla
  C++ sözdizimi açısından kontrol edildi.

**Doğrulanmadı:**

- Gerçek ESP32 ile WiFi (radyo, modem/hotspot, sinyal gücü).
- Firmware'in ESP32 derleyicisiyle derlenmesi ve kartta çalışması.
- Windows Güvenlik Duvarı kuralı ve `rehabsense.local` adının Windows'ta çözülmesi.
- Gerçek Windows'ta çalıştırma (`.bat` dosyaları sadece statik olarak kontrol edildi).

İlk gerçek denemede sorun çıkarsa şunları gönder: Serial Monitor çıktısı, Hardware sayfasındaki
**Test connection** sonucunun ekran görüntüsü ve `data\logs\rehabsense.log`.
