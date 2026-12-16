<p align="center"><img src="docs/assets/railbind-mark.svg" width="78" alt="RailBind"></p>
<h1 align="center">RailBind</h1>
<p align="center"><strong>Bir politika yazın. Aynı sürümü LLM’lere ve MCP araçlarına bağlayın.</strong></p>
<p align="center"><a href="README.md">English</a> · <a href="docs/POLICIES.tr.md">Politika rehberi</a> · <a href="docs/MCP.tr.md">MCP</a> · <a href="docs/GATEWAY.tr.md">Gateway</a> · <a href="docs/PILOT.md">Üretim hazırlığı</a></p>

<p align="center"><a href="https://github.com/eturkok/railbind/releases/latest">Son sürüm</a> · <a href="https://github.com/eturkok/railbind/releases/latest/download/RailBind_Demo.html">Çevrimdışı demo</a> · <a href="docs/RELEASING.md">İmza doğrulama</a> · <a href="LICENSE">Apache 2.0</a></p>

![RailBind, AI Gateway ile sohbet modeli ve MCP Gateway ile MCP sunucusu arasındaki istek ve yanıtları aynı support@1 guardrail’iyle denetler.](docs/assets/railbind-flow.svg)

Kimlik doğrulama, yetkilendirme, kota, kullanıcı ve araç izinleri ile gerekli onaylar gateway’lerde yürütülür. Yönetim ekranı da kendi gateway’i arkasında çalışır. RailBind kullanıcı hesabı veya erişim anahtarı yönetmez. Yalnızca içerik ve guardrail kararlarını uygular.

**0.10 ile denetim kayıtları** · Karar kayıtlarında gateway istek kimliği veya iz kimliğiyle arama yapabilirsiniz. Canlı MCP çağrısından önce kayıt açılır. Sonucu eksik kalan çağrılar ve dış sistemin henüz teslim almadığı kayıtlar ayrıca görünür. Şema 2 geçişini ve mTLS ile teslim ayarlarını [Türkçe denetim rehberinden](docs/AUDIT.tr.md) kontrol edin. Üretimde teslim onayı gelmeyen kayıtlar saklama süresi dolsa da silinmez.

**0.5’ten geçmeden önce** yönetim, model, MCP ve araç erişimlerini gateway’lere taşıyın. Doğrudan erişimi ağ düzeyinde kapatın. [Geçiş adımlarını](docs/GATEWAY.tr.md) tamamlamadan eski veritabanı üzerinde yeni uygulamayı başlatmayın.

## LLM ve MCP atamaları

**Guardrail’ler** sayfasında aynı sürümü **LLM’e bağla** veya **MCP’ye bağla** ile birden çok rotada kullanabilirsiniz. MCP rotasındaki tüm araçlar varsayılan guardrail’den geçer. İsterseniz belirli araçlara bağımsız guardrail sürümleri atayın. **Playground → Operasyon araçları** ekranı gerçek aracı çalıştırmadan parametre ve sonuç denetimlerini gösterir. [MCP rehberi](docs/MCP.tr.md) hem ekranları hem API isteklerini anlatır.

## Politika yazma ve LLM’e bağlama

[Uygulamalı rehber ve API örnekleri](docs/POLICIES.tr.md) ile başlayın. **Politikalar → Yeni politika** ekranında bir talimat yazın veya şablon seçin. Kategoriyi, aşamaları ve eylemi belirleyin. Kaydettikten sonra **Guardrail oluştur** üzerinden diğer politikaları seçin. **Guardrail’ler → Test et** ile deneyin. **LLM’e bağla** üzerinden hedefi, karar modelini ve korunacak modeli seçin.

Yerel örnekler birebir metin eşleşmesi kullanır. Serbest metin değerlendirmesi için API sürümüne Yapılandırılmış sohbet destekli bir Guardian bağlayın.

## Nereden başlamalı?

- **Geliştirme** için [geliştirici rehberini](docs/DEVELOPMENT.tr.md) açın. İlk kurulumda `make setup`, ardından `make check` ve `make dev` çalıştırın.
- **Kurulumsuz deneme** için `dist/RailBind_Demo.html` dosyasını tarayıcıda açın. Örnek modeller, trafik ve yerel TXT araması kullanılır. Sayfayı yenilemek çalışma alanındaki denemeleri sıfırlar.
- **Yerel API** için aşağıdaki başlatıcıyı kullanın. Bu sürümde ayarlar ve karar kayıtları SQLite üzerinde kalıcıdır.

## İlk çalıştırma

Arşivi açın. Python 3.14 bulunan bir bilgisayarda railbind klasöründen aşağıdaki komutu çalıştırın. macOS’ta aynı işlem için RailBind.command dosyasına çift tıklayabilirsiniz.

```sh
./run.sh
```

Uvicorn hazır olduğunda [RailBind’i açın](http://127.0.0.1:8080). Terminal açık kalmalı. Durdurmak için Control+C kullanın. İlk kurulumda Python paketlerine erişim gerekir. Arşivde derlenmiş arayüz bulunur. HTML dosyasını doğrudan açarsanız API çalışmaz.

Ürün ilk açılışta İngilizce ve açık temayla gelir. Üst çubuktan **TR** seçin. Ay simgesi koyu temaya, güneş simgesi açık temaya geçer. İki seçimi de **Ayarlar** ekranından değiştirebilirsiniz. Tarayıcı bu tercihleri ayrı saklar. Tarayıcı depolamayı engelliyorsa tercihler yalnızca açık sayfada geçerlidir.

## İlk kontrol

1. **Playground** ekranında **Çalışan asistanı** hedefini seçin. **Normal istek**, **E-posta** ve **Çıktı engeli** örneklerini ayrı ayrı çalıştırın. E-posta örneği yanıt modeli çağrılmadan durur. Çıktı örneğinde üretilen içerik istemciye ulaşmaz.
2. **Karar kayıtları** üzerinden işlem adımlarını açın. **Genel bakış** ekranındaki değerler gerçekleşen işlemlerden hesaplanır. İlk kurulumda grafiklerin boş olması beklenir.
3. **Politikalar** ekranında bir taslak kaydedip yeniden açın. Yeni sürümü kaydettikten sonra Playground’da etkin atamayla karşılaştırın. **Hedefler** üzerinden bir veya birden çok hedefe uygulayın.
4. Hedefi önizleyip uygulayın. Atama tek işlemde kaydedilir. **Sürüm geçmişi** ekranından gateway istek kimliğine ulaşabilirsiniz. Geri alma önceki atamayı geri getirir.

## Ayrı servislerle geliştirme

```sh
python3 scripts/dev_env.py
docker compose up -d --build --wait
```

İlk komut yalnızca geliştirme veritabanı için bir parola oluşturur ve bir kez çalıştırılır. .env dosyasını paylaşmayın. Yönetim servisi 8080, runtime 8081 portunda sadece yerel bağlantı kabul eder. Dosyalı test için ek servisleri başlatın.

```sh
docker compose -f compose.yaml -f compose.files.yaml up -d --build --wait
```

Bir embedding bağlantısını doğrulayıp eksik kaynağı engelleyen politikayı seçin. TXT veya metin içeren PDF yüklenebilir. Tarayıcı dosya seçimini 30 dakika sonra temizler. Sunucuda içerik ve vektörler istek süresince bellekte tutulur. Tarama servisi çalışmıyorsa dosya işlenmez.

## Politika sürümünü ortamlara taşıma

0.9 kaynak koduyla birlikte [YAML örneğini](deploy/policies/support.yaml) düzenleyebilir veya Guardrail’ler ekranından JSON indirebilirsiniz. [Aktarım aracı](scripts/policies.py) hedef atamalarını önceden gösterir. Uygulama sırasında sürüm çakışırsa tüm işlem durur. Model bağlantıları ve araca özel atamalar her ortamda korunur.

- **Hedefler → Trafik** üzerinden aday sürümün örnekleme oranını seçin. Aynı Guardian, mevcut aşamaları aday kurallarla da değerlendirir. Model yanıtı ve MCP aracı tekrar çalıştırılmaz.
- **Genel bakış → Politika etkisi** üzerinden politika sürümü ve hedef bazında eşleşme ile engelleme sayılarını karşılaştırın.
- **MCP sunucuları** üzerinden şema değişikliklerini inceleyin. Araç erişimleri MCP Gateway üzerinde kalır.
- Sohbet için isteğe bağlı SSE çıktısı, tüm yanıt denetlenip karar kaydedildikten sonra başlar. Fonksiyon önerilerini gateway yürütür. Tarama servisi ve embedding modeli tanımlanmış belge rotalarında TXT ve metin içeren PDF kullanılabilir.

[Ölçümler ve kapsam](docs/BENCHMARKS.md) · [Kurulum ve aktarım adımları](docs/ROLLOUT.md) · [Grafana paneli](deploy/monitoring/dashboard.json) · [Prometheus alarm kuralları](deploy/monitoring/alerts.yaml)

## Pilot ve canlıya geçiş

[Örnek Helm değerleri](deploy/pilot/values.example.yaml) ve [gateway test ayarları](deploy/pilot/checks.example.json) yer tutucular içerir. Gerçek adresler, sertifikalar ve kimlikler kurum ortamından sağlanır. [Pilot rehberinde](docs/PILOT.md) kurulum sırası, veritabanı yetkileri ve geri alma akışı bulunur.

| Kontrol | Doğrulama |
| --- | --- |
| Yönetim ve runtime | Ayrı veritabanı hesapları, TLS, aynı katalog revizyonu |
| Gateway | Doğrudan erişim kapalı, model ve araç izinleri gateway’de |
| İçerik | Engellenen girdide üretim yok, engellenen çıktıda içerik yok |
| MCP | Araç görünürlüğü ve çağrı izni ayrı ayrı sınanır. Simülasyon gerçek aracı çalıştırmaz |
| Sürüm | İmzalı imaj özeti, tarama raporu, yedekten dönüş ve önceki atamaya dönüş |

Pilot ayarlarını sağladıktan sonra `.venv/bin/python scripts/pilot.py pilot.local.json` komutu üç gateway üzerinden işlev kontrollerini yürütür. `.venv/bin/python scripts/evaluate_dataset.py pilot.local.json synthetic.jsonl` komutu kuruma ait bağımsız sentetik veri setini değerlendirir. Bu araçlar erişim kararlarını gateway’lere bırakır.

Yerel portları dış ağa açmayın. Yerel yanıtlar sabittir. Üretimde yönetim ve runtime ayrı çalışır. Kurulum başına PostgreSQL ve gerçek uç noktalar gerekir. Gateway’den geçmeyen isteklerin servise ulaşamadığını doğrulayın. [İşletim kılavuzundaki](docs/OPERATIONS.md) pilot kontrollerini tamamlayın.

## Birden fazla veri merkezinde çalışma

RailBind ile iki veya daha fazla veri merkezinde aynı anda trafik alabilirsiniz. Her merkezde yerel AI Gateway ve MCP Gateway arkasında ayrı bir RailBind kurulumu çalışır. Aynı kiracıya ait tüm kurulumlar tek yazılabilir PostgreSQL veritabanını paylaşır. Güncel politikayı doğrulayamayan merkez yeni istekleri durdurur. Sağlıklı merkeze yönlendirmeyi trafik yöneticisi yapar.

[Kurulum ve geçiş rehberi](docs/MULTI_DC.md) · [Helm ayarları](deploy/multi-dc) · [Merkezleri karşılaştırma](scripts/check_sites.py)

## Sürüm paketleri ve lisans

[v0.10.0 sürümünden](https://github.com/eturkok/railbind/releases/tag/v0.10.0) derlenmiş yönetim arayüzünü içeren ZIP paketini, çevrimdışı demoyu, Linux AMD64 imajını ve Helm paketini indirebilirsiniz. Kurulumdan önce [imzayı ve SHA-256 listesini doğrulayın](docs/RELEASING.md). Canlı ortama geçerken imajı doğrulanmış digest ile sabitleyin.

```sh
docker pull ghcr.io/eturkok/railbind:0.10.0
helm pull oci://ghcr.io/eturkok/charts/railbind --version 0.10.0
```

RailBind [Apache Lisansı 2.0](LICENSE) ile yayımlanır. [Proje bildirimi](NOTICE) · [Üçüncü taraf lisansları](THIRD_PARTY_NOTICES.txt) · [Sürüm geçmişi](CHANGELOG.md)
