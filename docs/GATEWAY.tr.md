# Gateway entegrasyonu ve 0.7 geçişi

**İstemci → Gateway → RailBind → LLM veya MCP sunucusu**

Tüm kimlik doğrulama, yetkilendirme, kota, kullanıcı veya servis bazlı erişim, araç görünürlüğü ve gerekli onaylar gateway’lerde yürütülür. RailBind yalnızca kendisine iletilmiş içeriği ve yanıtı değerlendirir. Yönetim panelinin de önünde gateway bulunmalıdır. RailBind’e doğrudan ulaşan bir istemci için ikinci bir oturum veya yetki kontrolü yoktur.

## Bağlantı sözleşmesi

| Trafik | Gateway’in yönlendirdiği adres | Gateway’in iletmeden önce kontrol ettiği kapsam | RailBind’in yaptığı işlem |
| --- | --- | --- | --- |
| LLM | runtime üzerinde `POST /v1/chat/completions` | İstek gövdesindeki gerçek `model` rota kimliği | Atanmış politikalarla girdiyi inceler, gerekirse üretimi durdurur ve yanıtı dönmeden önce denetler |
| Belge | runtime üzerinde `POST /v1/documents/chat` | Rota ve dosya kullanım izni, boyut ve kota | Taranan TXT veya PDF metnini atanan embedding modeliyle sorgular |
| MCP | runtime üzerinde `POST /v1/mcp/{target}` | Rota, JSON-RPC metodu ve `tools/call` için `params.name` ile gerekli argüman kuralları | Rota veya araca atanmış guardrail’i girdi ve sonuçta uygular |
| Yalnız karar | runtime üzerinde `POST /v1/evaluate` | `target` ve `stage` | Tek aşamanın içerik kararını döndürür. Çağrıyı yapan gateway sonucu uygular |
| Yönetim | admin üzerinde `/`, `/assets/*`, `/api/*`, `/openapi.json` | Konsol, okuma, taslak, test ve değişiklik kapsamları | Kataloğu görüntüler, atamayı doğrular ve sürümü kaydeder |
| Sağlık | `/live` ve `/health` | Platform içi erişim | Canlılık, hazır olma ve yüklü revizyon bilgisi |

Her gateway yalnızca kendi yöntem ve yollarını iletmelidir. İstek gövdesini tek anlamlı JSON olarak doğrulayın. Tekrarlanan alanları reddedin. Rota ya da araç adını kontrol ettikten sonra farklı bir hedefe dönüştürmeyin. MCP yöntem ve araç başlıkları gövde ile tutarlı olmalıdır. Geçerli bir dış oturum yoksa istek RailBind’e ulaşmadan durmalıdır.

- MCP `tools/list` yanıtı kayıtlı sunucunun keşfedilmiş araçlarını içerir. Görünürlüğü gateway süzer. Bir aracı listeden çıkarmak, `tools/call` için gereken erişim kontrolünün yerini tutmaz. Yeni araçlara erişimin ilk kararını da gateway verir.
- Yönetim gateway’i `POST /api/action` için `kind`, hedef, toplu hedeflerin tamamı ve gerektiğinde atama içeriği temelinde karar verir. Önizleme kullanıcıya yapılacak değişikliği gösterir. Gateway’den geçen geçerli komut beklemeden uygulanır. Dış onay gerekiyorsa gateway yalnızca işlemi tamamlanmış komutu iletir. Revizyon değişmişse RailBind 409 döndürür.
- Playground’daki LLM karşılaştırması gerçek model çağrıları yapabilir. Gateway, `/api/test` için hedefi, aday atamayı, dosya ve embedding kullanımını da değerlendirmelidir. MCP simülasyonu aracı çalıştırmaz. Model doğrulama ve MCP kaydı ise gerçek uç noktalara gider.
- `GET /api/state` ortak katalog, taslaklar ve son karar kayıtlarını birlikte döndürür. Çalışma alanının tamamını görebilecek kişileri yönetim gateway’i belirler. İhtiyaca göre bağımsız kurulum ve veritabanı kullanın. `RB_TENANT` kurulumu tanımlar, gönderenin kimliğini belirlemez.

## Başlıklar ve izlenebilirlik

Gateway tarayıcı oturumunu ve varsa kimlik bilgilerini kendi katmanında sonlandırır. İstemciden gelen Authorization, Cookie, kullanıcı, grup ve rol başlıklarını kaldırın. RailBind’in istemci için token deposu, rol eşlemesi veya IdP çağrısı yoktur. LLM, karar modeli, embedding ve MCP bağlantıları için gereken servis kimliğini ilgili gateway sağlar. RailBind uç nokta tanımına parola ya da anahtar eklenmez.

Yönetim gateway’i konsolu ve API’yi aynı origin üzerinden sunar. `RB_PUBLIC_ORIGIN` dış HTTPS adresidir. Host değeri `RB_HOSTS` ile eşleşmelidir. Runtime’a sunucudan sunucuya iletimde tarayıcı Origin bilgisini gateway’de doğrulayıp sonlandırın. JSON POST isteklerinde geçerli Content-Length gönderin.

Gateway her çağrıya kendisinin ürettiği bir UUID’yi `X-Request-ID` olarak ekleyebilir. RailBind geçerli UUID’yi 32 küçük onaltılık karaktere dönüştürür. Eksik veya hatalıysa yeni bir kimlik üretir. Yanıttaki aynı başlık, karar kayıtlarındaki ve katalog değişikliklerindeki `request_id` ile eşleşir. Karar başına ayrıca `trace_id` üretilir. Kimin işlem yaptığı gateway’in denetim kayıtlarında kalır. Kimlik bilgilerini veya istek içeriğini izleme alanlarına yazmayın.

| Sonuç | Gateway davranışı |
| --- | --- |
| Sohbet için 403 ve `POLICY_BLOCKED` | İçerik engelini istemciye yansıtın. Yeniden oturum açtırmayın |
| Karar API’sinde HTTP 200 ve `decision: block` | İşlemi durdurun |
| MCP sonucunda `isError: true` | Araç hatasını iletin. Çağrıyı otomatik tekrar etmeyin |
| 422, 429, 503 veya eksik zorunlu karar | İsteği doğrudan modele veya araca yönlendirmeyin |

## Önceki sürümden geçiş

1. Eski rota anahtarlarının, kullanıcı ve rol kurallarının, araç izin listelerinin ve varsa onay akışlarının karşılığını önce gateway’lerde kurun. Hem araç listesi hem fiili çağrı için olumlu ve olumsuz durumları sınayın. Eski erişim kısıtları RailBind 0.6’da uygulanmaz.
2. Yönetim ve runtime servislerini dış ağdan ayırın. [Helm değerlerindeki](../deploy/railbind/values.yaml) örnek gateway namespace ve pod etiketlerini ortamınıza uyarlayın. Ağ politikalarını uygulayan altyapı, diğer ağ politikaları ve izin verilen kaynaklar birlikte kontrol edilmelidir. VM’de aynı sınırı özel ağ ve güvenlik duvarı ile kurun.
3. Ağ geçitleri dışında doğrudan erişim olmadığını kanıtlayın. Trafiği durdurun. Veritabanının geri yüklenebilir yedeğini alın ve eski pod’ları durdurun. Geçişte iki uygulama sürümünü aynı veritabanında birlikte çalıştırmayın.
4. Yönetim ve runtime ortamlarından önceki kullanıcı, token, IdP, worker anahtarı ve model sır değişkenlerini çıkarın. `RB_ENDPOINTS` içinde URL, IP ve protokol profillerini tutun. Servis kimliklerini ve gerekiyorsa çıkış gateway’ini doğrulayın.
5. Önce [şema geçişini](PILOT.md) ayrı bir işlem olarak çalıştırın, ardından yönetimi başlatın. Geçiş sırasında eski katalog `legacy_catalog` tablosuna arşivlenir. Eski bekleyen işlemler uygulanmaz. Eski özel taslaklar korunur ve ortak alana taşınmaz. Yeni taslaklar ortak kullanılır. Aktif ve geçmiş MCP atamalarındaki `tools` alanı `tool_guardrails: {}` olur. Eski araç izinleri gateway’e otomatik aktarılmaz. Eski model sır referansları etkin katalogdan çıkarılır.
6. Runtime’ı başlatın. Sağlıklı revizyonu, yetkisiz isteğin gateway’de sonlandığını, girdi engelinde LLM veya aracın çalışmadığını ve çıktı engelinde içeriğin geri dönmediğini doğrulayın. Karar kaydını gateway isteğiyle eşleştirin. Trafiği kademeli açın.

Bir atamayı geri almak için Hedefler ekranında önceki sürümü uygulayın. Uygulama sürümünü geri almak gerekirse trafiği durdurun ve geçiş öncesi veritabanı yedeğini geri yükleyin. Arşiv, geçmiş ve yedeklerin saklama ve silme sürelerini kurum politikasına göre yönetin.

[Kubernetes NetworkPolicy başvurusu](https://kubernetes.io/docs/concepts/services-networking/network-policies/) · [Dağıtım ayrıntıları](OPERATIONS.md) · [MCP örnekleri](MCP.tr.md)
