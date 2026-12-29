# FLICKSIDE · SoccerStars Online (Tam Ekran & Çok Oyunculu)

Masa üstü flick futbol oyununun **gerçek zamanlı online multiplayer** ve **tam ekran (Fullscreen + PWA)** destekli sürümü.

## Dosyalar
- `index.html` — Oyun istemcisi (WebSocket sunucu modu + sunucusuz P2P Oda Kodu + Manuel WebRTC yedeği + Tam Ekran modu)
- `server.py` — FastAPI + WebSocket çok oyunculu sunucusu (Hızlı Eşleş, Oda Kodu, Açık Odalar listesi, ping, canlı nişan, emoji, rövanş)
- `manifest.json` — Android/mobil cihazlarda "Ana Ekrana Ekle" ile doğrudan tam ekran PWA açılışı
- `requirements.txt` — Python sunucu bağımlılıkları

## Online Multiplayer Özellikleri
1. **Hızlı Eşleş (Quick Match)**: Sunucu açıkken tek tıkla bekleyen başka bir oyuncuyla otomatik eşleşir.
2. **Kısa Oda Kodu (5 Haneli) ve Davet Linki (`?room=XXXXX`)**:
   - **Sunucu ile (`server.py`)**: Tüm ağlarda (4G/5G/NAT arkası dahil) WebSocket üzerinden kesintisiz çalışır, Açık Odalar listesinde görünür.
   - **Sunucusuz (statik `index.html` / GitHub Pages / Android WebView)**: Sunucu yoksa otomatik olarak PeerJS P2P Oda Kodu moduna geçer — yine sadece 5 haneli oda koduyla bağlanılır.
3. **Oyuncu Adı ve Pul Tasarımı Senkronizasyonu**: İki oyuncu da birbirinin seçtiği isim, bayrak/desen veya özel resmi görür.
4. **Canlı Oyun Deneyimi**: Rakibin nişan alma önizlemesi, ping göstergesi (`ms`), hızlı emoji tepkileri, karşılıklı rövanş onayı (`1/2`) ve sekme değiştirildiğinde online maçın donmaması.

## Tam Ekran Modu
- Üst sağdaki **Tam Ekran** simgesi, **Ana Menü** veya **Duraklatma Menüsü** düğmeleri ya da **`F`** kısayol tuşu ile açılıp kapanır.
- Ana menüdeki **"Maçta otomatik tam ekran"** seçeneği işaretlenirse maç başlarken otomatik tam ekrana geçer.
- Native Fullscreen API desteklemeyen tarayıcılarda (ör. iOS Safari / gömülü çerçeveler) otomatik tam ekran yerleşim yedeği devreye girer.
- `manifest.json` sayesinde Android Chrome üzerinden **"Ana ekrana ekle"** yapıldığında adres çubuğu olmadan tam ekran uygulama gibi çalışır.

## Çalıştırma

### 1. Bilgisayarda / Sunucuda (Önerilen — Hızlı Eşleş + Açık Odalar)
```bash
pip install -r requirements.txt
python server.py
```
Tarayıcıda `http://localhost:8000` adresini açın. Render, Railway, Fly.io veya herhangi bir VPS'e doğrudan dağıtılabilir (`PORT` ortam değişkenini otomatik okur).

### 2. Google Colab Üzerinden Anında Online Yayınlama
Colab hücresinde sunucuyu başlatıp bir tünel (ör. `cloudflared`) ile herkese açık HTTPS linki alabilirsiniz; linki arkadaşınıza göndererek iki farklı telefondan/bilgisayardan hemen oynayabilirsiniz.

### 3. Sunucusuz (Sadece `index.html`)
`index.html` dosyasını doğrudan açabilir veya GitHub Pages / Netlify üzerine yükleyebilirsiniz. Online modda otomatik olarak **P2P Oda Kodu** ile çalışır; dilerseniz gelişmiş ayarlardan özel bir sunucu adresi de girebilirsiniz.
