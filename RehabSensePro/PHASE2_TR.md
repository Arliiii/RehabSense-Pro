# Phase 2 — Backend ve sensör simulator: neler değişti?

Phase 1'de simulator, WebSocket ve canlı dashboard zaten vardı. Phase 2, backend'e **veri yönetimi** ekliyor ve simulator'ü algoritma doğrulamasına hazır hale getiriyor. Yeni Python paketi yok; `requirements.txt` aynı.

## Yenilikler

| Özellik | Ne işe yarar? |
|---|---|
| **Kayıt (recording)** | Canlı akışın ham satırları (bozuk satırlar ve log satırları dahil) `data\recordings\*.jsonl` dosyasına yazılır. En fazla 30 dakika. |
| **Replay modu** | Bir kayıt, canlı veriyle **aynı** parser ve işleme zincirinden tekrar oynatılır (0.5×–8× hız, döngü). Phase 11'de gerçek ESP32 kayıtları da böyle oynatılabilecek: algoritmaları donanım yanında olmadan geliştirebiliriz. |
| **Veri seti üretimi** | Simulator verisi gerçek zamanı beklemeden dosyaya yazılır (60 s veri < 1 s). Dashboard'dan veya `tools\generate_dataset.py` ile. |
| **Ground truth** | Simulator her örneğe gerçek bilek açısını, açısal hızı ve kavrama kuvvetini ekler. Phase 5–8'de filtre, ROM, FFT ve korelasyon sonuçlarını bu "doğru cevaplarla" sayısal olarak karşılaştıracağız. |
| **Hareket parametreleri** | Fleksiyon/ekstansiyon açısı, bekleme süresi ve gürültü seviyesi (0 = gürültüsüz) ayarlanabilir. |
| **Yeni hata senaryoları** | `unstable_timing` (4 ms zaman damgası sapması) ve `device_reset` (simüle ESP32 her 15 s'de yeniden başlar). |
| **Log dosyası** | `data\logs\rehabsense.log`: pencere kapansa bile hatalar burada kalır. |
| **Yeni API uçları** | `/api/recordings` (liste, başlat, durdur, üret, indir, sil), `/api/config`, `/api/simulation/parameters` |

Kayıt dosyası formatı: `docs\RECORDING_FORMAT.md`.

### Önemli kavram: neden işlenmiş değerleri değil ham satırları kaydediyoruz?

İşlenmiş değerler (filtrelenmiş açı vb.) o anki algoritmaya bağlıdır. Ham satırları saklarsak, ileride algoritmayı iyileştirdiğimizde eski kayıtları da yeni algoritmayla yeniden analiz edebiliriz. Bu, biyomedikal sinyal işlemede standart bir yaklaşımdır: ham veri kalıcıdır, analiz yeniden üretilebilir.

## Kurulum (Phase 1 üzerine)

1. Sunucu açıksa penceresinde **Ctrl+C** ile kapat.
2. `RehabSensePro_Windows_Phase2.zip` → sağ tık → Özellikler → **Engellemeyi kaldır**.
3. Tümünü ayıkla → hedef **`C:\Projects`** → "Dosyaları değiştir" seç.
4. **setup.bat** çift tıkla. Mevcut `.venv` kullanılır, sonunda şunlar görünmeli:

```
  [ OK ] all 50 required files present in C:\Projects\RehabSensePro
  ...
  [ OK ] 32 modules imported successfully
  ...
 RESULT: ENVIRONMENT OK

[5/5] Running automated tests ...
129 passed in 10.xxs

  SETUP COMPLETED SUCCESSFULLY
```

5. **run_server.bat** çift tıkla. Alt başlıkta `Phase 2 - Backend and simulator · v0.2.0` görünmeli.

## Nasıl test edilir?

1. **Kayıt:** Sağdaki **Recording** kartında **● Start recording** → kırmızı **REC** yanıp söner, süre / satır / boyut artar. ~10 s sonra **Stop** → "Recordings & datasets" tablosunda yeni satır (etiketler: *simulated*, *ground truth*).
2. **Replay:** O satırda **Replay** → rozet **REPLAY MODE**, mor şerit "Replay of a recording that contains simulated sensor signals" der, grafikler kaydı tekrar çizer, ilerleme çubuğu dolar; sonunda Stream state **Finished**.
3. **Veri seti:** Tablonun üstünde Scenario = *Tremor-like oscillation*, Duration = 60 → **Generate dataset** → 1 saniyeden kısa sürede yeni satır. **Replay** + Playback speed 4× → 60 s veri ~15 s'de oynar; grafiklerde 6 Hz salınım görünür.
4. **Hata senaryoları:** Data source → Scenario = *Device reset test* → Start. ~15 s sonra olay günlüğünde kırmızı *device reset detected* ve Link quality kartında `resets 1` görünür. *Unstable device timing* senaryosunda `timing warn` sayısı artar.
5. **Hareket parametreleri:** *Advanced movement settings* → Flexion 20, Extension 10, Noise 0 → Start simulation → eğim grafiği yaklaşık +20° / −10° arasında, gürültüsüz.
6. **İndir / sil:** **Download** ile `.jsonl` iner (Not Defteri ile açılabilir: ilk satır `"type":"header"`). **Delete** onay sorar ve siler. Oynatılan ya da kaydedilen bir dosyayı silmek istersen "recording is in use" uyarısı gelir (beklenen davranış).
7. **Terminal aracı:** VS Code terminalinde

```bat
.venv\Scripts\activate.bat
python tools\generate_dataset.py --all --seconds 30
```

9 senaryonun hepsi için dosya oluşur; dashboard'u yenileyince tabloda görünür.

8. **Log dosyası:** `data\logs\rehabsense.log` dosyasını aç; "RehabSense Pro 0.2.0 starting", "Recording saved" gibi satırlar olmalı.

## Bana göndermen gerekenler

- `setup.bat` son kısmı (özellikle `129 passed` satırı)
- Recordings tablosu ve replay sırasında dashboard'un ekran görüntüsü
- Hata olursa: pencerenin tam çıktısı ve `data\logs\rehabsense.log`

## Bu fazda test edemediklerim

Paket Linux'ta Python 3.12 ve 3.13 ile test edildi. Windows'ta henüz çalıştırılmadı: özellikle dosya kilitleri (oynatılan/kaydedilen dosyayı silme), Türkçe karakterli etiketlerin dosya adına dönüşmesi (`ı` → `_`) ve tarayıcıdan dosya indirme ilk kez senin bilgisayarında çalışacak.
