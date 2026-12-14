# Gıda Rapor Ajanı

Türkiye ve dünyadaki gıda güvenliği olaylarını her gün toplayan ve **günlük, haftalık, aylık** rapor üreten bir Python projesi.

Raporlarda şunlar yer alıyor:

- **Türkiye:** hangi ilde, hangi firmanın hangi ürününde hangi taklit/tağşiş tespit edildi (il haritası ile)
- **Sağlığı tehlikeye düşürecek gıdalar** ve **diğer uygunsuzluklar** (Bakanlığın diğer iki listesi)
- **Dünya:** AB (RASFF) ve ABD (FDA) geri çağırmaları, menşe ülkeye göre dünya haritası
- **Türkiye menşeli ürünler için AB bildirimleri** (RASFF)
- **Mevzuat:** Resmi Gazete'de yayımlanan gıda ile ilgili başlıklar
- Önceki döneme göre karşılaştırma, kategori dağılımı, tekrar eden firmalar
- İsteğe bağlı **LLM yönetici özeti**. Özetteki her sayı veriyle karşılaştırılır; veride olmayan bir sayı varsa özet rapora eklenmez.

Çıktılar `reports/<daily|weekly|monthly>/` klasörüne yazılır: `.html` (haritalı tam rapor), `.md` (kısa özet), `.csv` (dönemin tüm kayıtları).

## Veri kaynakları

| Kaynak | Ne veriyor | Erişim |
|---|---|---|
| Tarım ve Orman Bakanlığı – Gıda Kamuoyu Duyurusu | Taklit/tağşiş, sağlığı tehlikeye düşürecek ve diğer uygunsuzluk listeleri; firma, marka, ürün, il, ilçe | Sitenin kendi tablosunun kullandığı JSON uç noktası (`/GuvenilirGida/GKD/DataTablesList`) |
| AB RASFF Window | AB'deki gıda/yem bildirimleri, menşe ülke, risk | RASFF Window'un herkese açık API'si (CC BY 4.0) |
| openFDA food/enforcement | ABD gıda geri çağırmaları, sınıf (Class I–III) | Resmi açık API |
| Resmi Gazete | Günlük fihristte gıda ile ilgili başlıklar | Günlük HTML fihrist |

Bu uç noktaların yapısı 14.12.2026'da tarayıcıdan incelenerek belirlendi. `tests/fixtures/` klasöründeki örnek yanıtlar o gün alınmış gerçek yanıtlardır. Tek istisna Resmi Gazete fixture'ındaki "Bal Tebliği" satırı: filtreyi test etmek için eklenmiş örnek bir satır.

### Bilinmesi gereken sınırlamalar

- **Ceza tutarları:** Bakanlık ürün bazında ceza tutarı yayımlamıyor. Rapordaki kayıt türü (taklit/tağşiş, sağlığı tehlikeye düşürme, diğer uygunsuzluk) yaptırımın gerekçesini gösterir.
- **RASFF:** Herkese açık bölümde marka ve firma adı yer almıyor. Kullanılan API belgelenmiş resmi bir API değil. Yapısı değişirse toplayıcı açık bir hata verir ve diğer kaynaklar çalışmaya devam eder.
- **openFDA** haftalık güncellenir. Günlük raporda FDA bölümünün boş görünmesi normaldir.
- **Mevzuat filtresi** anahtar kelimeyle çalışır (`collectors/resmigazete.py` → `KEYWORDS`). İlgili bir başlığı kaçırabilir.
- **Kategoriler** kural tabanlıdır (`classify.py`). Kuralların kapsamadığı kayıtlar "Diğer" kategorisine düşer.
- **Firma adları:** Raporu herkese açık yayımlayacaksanız her kaydın kaynağını ve tarihini korumanız önerilir.

## Kurulum

Python 3.10 veya üstü gerekir.

```bash
cd gida-rapor-agent
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
pip install -e ".[dev]"          # LLM özeti de isterseniz: pip install -e ".[dev,llm]"
pytest -q                        # 21 test geçmeli
```

## Kullanım

```bash
gida-agent collect                       # bütün kaynakları topla (ilk çalıştırma ~1-3 dk)
gida-agent report daily                  # dünün raporu
gida-agent report weekly                 # geçen haftanın raporu
gida-agent report monthly --date 2026-12-01
gida-agent run                           # günlük iş: topla + dünkü rapor (+pazartesi haftalık, ayın 1'i aylık)
gida-agent reclassify                    # kural değişince kategorileri güncelle
gida-agent status                        # son çalıştırmalar ve hatalar
```

İlk `collect` çalıştırmasında Bakanlık listelerinin tamamı ile RASFF ve FDA'nın son 62 günü alınır. Sonraki çalıştırmalarda yalnızca son 3 gün taranır. Mükerrer kayıtlar otomatik olarak ayıklanır.

### LLM özeti (isteğe bağlı)

```bash
export ANTHROPIC_API_KEY=...             # Windows: set ANTHROPIC_API_KEY=...
export GIDA_LLM_MODEL=claude-sonnet-5-5  # isteğe bağlı
```

Anahtar tanımlı değilse rapor özetsiz üretilir. `--no-llm` seçeneği özeti kapatır.

## Her gün otomatik çalıştırma

**Windows (Görev Zamanlayıcı):** `scripts\run_daily.bat` dosyasındaki proje yolunu düzenleyin, sonra:

```bat
schtasks /Create /SC DAILY /ST 08:30 /TN "GidaRaporAjani" /TR "C:\yol\gida-rapor-agent\scripts\run_daily.bat"
```

**macOS / Linux (cron):** `crontab -e` ile şu satırı ekleyin:

```
30 8 * * * /yol/gida-rapor-agent/scripts/run_daily.sh >> /yol/gida-rapor-agent/data/cron.log 2>&1
```

**Alternatif:** Terminal açık kalacaksa `gida-agent schedule --at 08:30 --now` komutu da kullanılabilir.

Bilgisayar 08:30'da kapalıysa o günün çalıştırması atlanır. Ertesi gün son 3 gün tarandığı için veri kaybolmaz, yalnızca o günün raporu üretilmez. İstediğiniz zaman `gida-agent report daily --date YYYY-MM-DD` ile geriye dönük üretebilirsiniz.

## Web paneli (herkese açık)

`streamlit_app.py`, Türkiye ve dünya haritaları, filtreler, arama, CSV indirme ve rapor arşivi içeren bir panel sunar. Panel veritabanını değil, `gida-agent export` ile üretilen `public/` klasörünü okur.

```bash
streamlit run streamlit_app.py            # yerelde açmak için
```

Yayınlama: `yayinla.bat` projeyi GitHub'a yükler. Ardından share.streamlit.io adresinde GitHub hesabıyla giriş yapılır ve depo ile `streamlit_app.py` seçilerek panel yayınlanır. Bundan sonra `scripts\run_daily.bat` her gün yeni veriyi GitHub'a gönderir, panel de kendiliğinden güncellenir.

Bakanlık bir kaydı listeden kaldırdığında, kayıt bir sonraki toplamada işaretlenir ve panelden kaldırılır.

## Veri alımında sorun çıkarsa

| Durum | Sistem ne yapıyor | Sizin yapacağınız |
|---|---|---|
| Site geçici olarak yanıt vermiyor | 4 kez yeniden dener; diğer kaynaklar devam eder; ertesi gün son 3 gün yeniden taranır | Genelde hiçbir şey. Uzun kesintide: `gida-agent collect --since YYYY-MM-DD` |
| Site yapısı değişti | Açık hata verir (`gida-agent status`), panelde kaynak kırmızı görünür | Toplayıcıyı güncellemek gerekir |
| Bakanlık listesi eksik geldi | Gelen kayıt aktif kayıtların yarısından azsa kaldırma işlemi yapılmaz, uyarı kaydedilir | `status` çıktısındaki uyarıyı kontrol edin |
| Bilgisayar kapalıydı | Görev açılışta çalışır; panelde 2 günden eski kaynak sarı görünür | — |
| Kodda ayrıştırma hatası bulundu | Ham yanıtlar `data/raw/` altında 90 gün saklanır | Düzeltmeden sonra eski yanıtlar yeniden işlenebilir |
| Veritabanı bozuldu | Her pazartesi `data/backup/` altına yedek alınır (son 8 kopya) | Son yedeği `data/gida.sqlite` olarak kopyalayın |

## Proje yapısı

```
src/gida_agent/
  collectors/        tr_gkd.py, rasff.py, openfda.py, resmigazete.py
  schema.py          ortak kayıt şeması (Record) ve mükerrer kayıt anahtarı (uid)
  classify.py        kural tabanlı tehlike / tağşiş kategorileri
  storage.py         SQLite (data/gida.sqlite)
  pipeline.py        toplama hattı; bir kaynak hata verirse diğerleri devam eder
  maps.py            folium: Türkiye il haritası, dünya ülke haritası
  report.py          dönem hesaplama, istatistikler, HTML/MD/CSV
  llm.py             isteğe bağlı özet + uydurma sayı kontrolü
  publish.py         panel için public/ dışa aktarımı
  cli.py             komut satırı
  assets/            il ve ülke sınırları (GeoJSON)
  templates/         rapor şablonları (Jinja2)
tests/               21 test, gerçek yanıtlardan fixture'lar
```

## Yeni kaynak eklemek

1. `collectors/` altına `parse(payload) -> list[Record]` ve `fetch(since, session) -> list[Record]` fonksiyonlarını içeren bir modül yazın.
2. Modülü `collectors/__init__.py` içindeki `COLLECTORS` sözlüğüne ekleyin.
3. Gerçek bir yanıtı `tests/fixtures/` klasörüne kaydedip `parse` için test yazın.

Aday kaynaklar: UK FSA alerts API, Kanada CFIA recalls, EUR-Lex (AB mevzuatı).

## Kullanılan açık kaynak bileşenler

[requests](https://github.com/psf/requests), [tenacity](https://github.com/jd/tenacity), [pandas](https://github.com/pandas-dev/pandas), [beautifulsoup4](https://www.crummy.com/software/BeautifulSoup/), [folium](https://github.com/python-visualization/folium), [jinja2](https://github.com/pallets/jinja), [schedule](https://github.com/dbader/schedule), [anthropic-sdk-python](https://github.com/anthropics/anthropic-sdk-python).

Harita verileri: Türkiye illeri [cihadturhan/tr-geojson](https://github.com/cihadturhan/tr-geojson), ülkeler [johan/world.geo.json](https://github.com/johan/world.geo.json) (ISO kodları [datasets/geo-countries](https://github.com/datasets/geo-countries) ile eşlendi).
