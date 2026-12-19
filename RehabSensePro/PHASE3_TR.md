# Phase 3 — Gerçek zamanlı iletişim (WebSocket): neler değişti?

WebSocket (`/ws/live`) Phase 1'den beri vardı ama "herkese aynı mesajı gönder" seviyesindeydi. Phase 3, bağlantıyı **ölçülebilir ve dayanıklı** hale getiriyor: yavaş bir istemci sistemi kilitleyemez, her istemci kendi hızını seçer, gecikme ve kayıp sayısal olarak görünür. Yeni Python paketi yok; `requirements.txt` aynı.

## Yenilikler

| Özellik | Ne işe yarar? |
|---|---|
| **İstemci başına kuyruk** | Her tarayıcı sekmesinin kendi kuyruğu (100 mesaj ≈ 4 s) ve kendi gönderici görevi var. Bir sekme donarsa yalnızca o sekme kendi **en eski** mesajlarını kaybeder; veri toplama ve diğer sekmeler etkilenmez. |
| **Sıra numarası (`seq`)** | Her mesajda istemciye özel `seq` var. Dashboard boşlukları sayar → "lost" değeri. |
| **Görüntüleme hızı** | İşleme her zaman 100 Hz'de çalışır; her istemci ekrana gelen hızı seçer: 100 / 50 / 25 / 10 Hz. |
| **Kanal aboneliği** | İstemci yalnızca istediği kanalları alabilir: `samples`, `status`, `events`. |
| **Heartbeat + yeniden bağlanma** | Sunucu 5 s'de bir `heartbeat` gönderir. Tarayıcı 12 s hiçbir şey almazsa bağlantıyı "stale" sayar ve kendiliğinden yeniden bağlanır. |
| **Gecikme ölçümü** | İki ayrı ölçüm: **server latency** (satırın sunucuya gelişinden gönderime hazır olmasına kadar, 40 ms paketleme dahil) ve **RTT** (ping/pong, ağ gidiş-dönüş). |
| **`/api/connections`** | Bağlı tüm istemciler: hız, kanal, gönderilen/düşürülen mesaj, bayt, son RTT. |
| **`tools\ws_monitor.py`** | 1–50 test istemcisi açan yük testi aracı. |
| **Dashboard kartı** | Sağ sütunda yeni **Real-time link** kartı ve **Display rate** seçimi. |

Tam mesaj/komut tanımı: `docs\WEBSOCKET_API.md`.

### Önemli kavram: decimation ve aliasing

25 Hz görüntüleme hızı "her 4. örneği gönder" demektir (decimation). Nyquist teoremine göre 25 Hz örnekleme ancak 12.5 Hz'e kadar olan bileşenleri doğru gösterir; 10 Hz'de sınır 5 Hz'dir. Veriler zaten 15 Hz low-pass filtreden geçtiği için 50 ve 100 Hz'de sorun yok, ama 10 Hz görünümde örneğin 6 Hz tremor-benzeri salınım grafikte **yanlış frekansta** görünebilir. Bu yüzden: düşük görüntüleme hızı yalnızca ekran içindir; FFT, ROM ve tekrar sayımı (Phase 6–7) her zaman sunucuda tam 100 Hz veriyle hesaplanacak.

## Kurulum (Phase 2 üzerine)

1. Sunucu açıksa penceresinde **Ctrl+C** ile kapat.
2. `RehabSensePro_Windows_Phase3.zip` → sağ tık → Özellikler → **Engellemeyi kaldır**.
3. Tümünü ayıkla → hedef **`C:\Projects`** → "Dosyaları değiştir" seç. `.venv` ve `data\` (kayıtların) korunur.
4. **setup.bat** çift tıkla. Sonunda şunlar görünmeli:

```
  [ OK ] all 53 required files present in C:\Projects\RehabSensePro
  ...
  [ OK ] 32 modules imported successfully
  ...
 RESULT: ENVIRONMENT OK

[5/5] Running automated tests ...
143 passed in 15.xxs

  SETUP COMPLETED SUCCESSFULLY
```

5. **run_server.bat** çift tıkla. Alt başlıkta `Phase 3 · Real-time communication` ve `v0.3.0` görünmeli.
6. Tarayıcıda **Ctrl+F5** ile sayfayı yenile (eski JavaScript önbellekte kalmasın).

## Nasıl test edilir?

1. **Real-time link kartı:** Birkaç saniye sonra RTT ≈ 1–3 ms, server latency ≈ 5–10 ms, msg/s ≈ 25–30, samples/s ≈ 100, lost **0**, reconnects **0** olmalı.
2. **Display rate:** Kartta Display rate = **25 Hz** → samples/s ≈ 25'e düşer, grafikler biraz daha "köşeli" olur. **10 Hz** → ≈ 10. Tekrar **100 Hz** seç.
3. **Birden fazla istemci:** Aynı adresi ikinci bir sekmede aç → iki sekmede de **Clients 2**. Bir sekmede hızı 10 Hz yap; diğer sekme 100 Hz'de kalmalı (hız istemciye özel).
4. **Bağlantı listesi:** Üçüncü sekmede `http://127.0.0.1:8000/api/connections` aç → her istemci için `rate_hz`, `messages_sent`, `messages_dropped`, `last_rtt_ms` görünür.
5. **Yük testi:** Sunucu açıkken VS Code'da ikinci bir terminal aç:

```bat
.venv\Scripts\activate.bat
python tools\ws_monitor.py --clients 10 --seconds 15
```

Beklenen: her saniye bir satır, sonda `samples per client : ~100 /s` ve `lost messages : 0`. Benim ölçümüm (Linux, 10 istemci): RTT ≈ 1–2 ms, server latency ≈ 5–6 ms, kayıp 0.

6. **Donmuş istemci:** `python tools\ws_monitor.py --slow --seconds 20` → bir istemci 8 s okumayı bırakır. Diğer istemcilerin samples/s değeri ~100'de kalmalı (sistem kilitlenmez). Donmuş istemcinin kaybı 0 da olabilir: Windows'un TCP tamponları kısa duraklamaları yutar. "En eski mesajı düşür" davranışı `tests\test_broadcaster.py` ile kanıtlanıyor.
7. **Yeniden bağlanma:** Sunucuyu Ctrl+C ile kapat → rozet kırmızı olur. `run_server.bat` ile tekrar aç → sayfa kendiliğinden bağlanır, **reconnects** 1 artar ve seçtiğin Display rate korunur.

## Bana göndermen gerekenler

- `setup.bat` son kısmı (özellikle `143 passed` satırı)
- `ws_monitor.py --clients 10 --seconds 15` çıktısının son 6 satırı
- Real-time link kartının ekran görüntüsü
- Hata olursa: pencerenin tam çıktısı ve `data\logs\rehabsense.log`

## Bu fazda test edemediklerim

Paket Linux'ta Python 3.12 ve 3.13 ile test edildi, dashboard gerçek bir Chrome'da (headless) kontrol edildi. Windows'ta henüz çalıştırılmadı: özellikle Windows'ta ölçülen RTT/gecikme değerleri, antivirüs veya güvenlik duvarının yerel WebSocket bağlantılarına etkisi ve `.bat` dosyaları (yalnızca statik kontrol edildi) ilk kez senin bilgisayarında çalışacak.
