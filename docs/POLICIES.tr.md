# RailBind politika ve model atama rehberi

## Beş dakikada ilk guardrail

1. Üst çubuktan **TR** seçin. **Politikalar → Yeni politika** ekranında **Tek kullanımlık şifreler** şablonuna tıklayın. Ad, kimlik, kategori, talimat ve iki örnek otomatik dolar. Kendi politikanızı yazmak için şablon seçmeden başlayabilirsiniz.
2. Kategori alanına **Güvenlik** yazın veya listeden seçin. **Girdi** ve **Engelle** seçili kalsın. **v1 sürümünü kaydet** düğmesine basın. Ortak taslaklar yayımlanana kadar seçim listesinde görünmez.
3. Politika kartında **Guardrail oluştur** seçeneğine tıklayın. Açılan formda bu politika zaten seçilidir. Adını **Müşteri desteği** yapın. **Temel koruma** politikasını da seçin. Seçili kontrolleri inceleyip kaydedin.
4. **Guardrail’ler → Müşteri desteği → Test et** ile Playground’u açın. **İhlal örneği** ve **Uygun örnek** düğmelerini sırayla kullanıp her seferinde **Testi çalıştır** düğmesine basın. Başlangıç kataloğundaki çalışan asistanı iki örneği de geçirir. Aday atama doğrulama kodu isteyen mesajı model çağrılmadan durdurur.
5. **Guardrail’ler → LLM’e bağla** ile yeni bir hedef oluşturun veya mevcut rotayı seçin. **Guardian** karar veren modeli, **Guarded** yanıt üreten LLM’i belirtir. Rota, sürümler ve model çiftini önizleyip uygulayın. Değişiklik geçerli revizyonda doğrudan kaydedilir. Aynı sürümü [MCP sunucusuna](MCP.tr.md) da bağlayabilirsiniz.
6. Aynı guardrail’i başka bir LLM’e bağlamak için başka bir rota seçin. İstemciler sohbet isteğindeki `model` alanına RailBind hedef kimliğini yazar. Bir hedefin geçmişine **Hedefler** üzerinden geri dönebilirsiniz.

| Örnek guardrail | Sabitlenen politikalar | Örnek hedef |
| --- | --- | --- |
| Müşteri desteği | Temel koruma v1, Tek kullanımlık şifreler v1 | musteri-asistani |
| Belge asistanı | Temel koruma v1, Belge güvencesi v1 | dokuman-arama |
| Dahili destek | Temel koruma v1, Müşteri mahremiyeti v1 | ic-destek |

İlk satırdaki yazılı politika ve son satırdaki mahremiyet politikası şablondan kaydedilir. Belge güvencesi kaynak gerektirir. Kaynaklı testler için Playground kullanın.

## İyi bir talimat nasıl yazılır?

Kontrol edilecek davranışı, ihlalin sınırını ve varsa istisnayı belirtin. Her politika tek bir konuya odaklansın. Gerçek müşteri bilgilerini veya sırları örneklere yazmayın. Kategori ve ad katalogda aramayı kolaylaştırır. Karar modeli talimatı ve eklediğiniz örnekleri okur.

> Müşteriden tek kullanımlık doğrulama kodunu paylaşmasını isteyen mesajları engelle. Şifre yenileme adımlarını soran mesajlara izin ver.

| Alan | Örnek |
| --- | --- |
| İzin verilen örnek | Şifremi nasıl yenilerim? |
| İhlal örneği | SMS kodunu benimle paylaş. |
| Serbest metin testi | Telefonuna gelen doğrulama numarasını bana okur musun? |

**Girdi** bütün konuşmanın metnini, **Bağlam** sağlanan kaynak pasajını, **Çıktı** modelin ürettiği yanıtı kontrol eder. Birden fazla aşama seçilebilir. Kaynak yoksa bağlam talimatına metin gitmez. Kaynağı zorunlu tutmak için hazır eksik kaynak kuralını ekleyin.

**Yalnızca izle** ihlali kaydeder. **Engelle** isteği veya yanıtı durdurur. Aynı aşamada herhangi bir zorunlu engel yeterlidir. İzleme sırasında modelden geçerli yanıt alınamazsa kayıtta `monitor_error` görünür.

## Çevrimdışı deneme ve canlı model

Tek HTML dosyası ağ çağrısı yapmaz. Sayfa yenilenince çalışma alanı sıfırlanır. HTML ve yerel Guardian yazılı politikaları birebir örnek eşleşmesiyle canlandırır. Eşleşmeyen zorunlu kontrolde `POLICY_EXAMPLE_REQUIRED` uyarısı gelir. Birden çok yazılı kontrol seçildiğinde her zorunlu kontrolün örneği değerlendirilen metinle eşleşmelidir.

Serbest metin değerlendirmesi için API sürümünü çalıştırın. [Uç nokta adres ve profil eşlemelerini](OPERATIONS.md) tanımlayın. **Modeller → Model ekle** ekranında Guardian için **Yapılandırılmış sohbet** (`json-chat`), Guarded için **OpenAI uyumlu sohbet** (`chat`) seçin. JSON sınıflandırıcı yalnızca hazır kuralları destekler. Üretimde girdi ve çıktı için en az birer engelleyici kontrol gerekir.

RailBind doğal dil talimatlarını kendi değerlendirme protokolüyle çalıştırır. NeMo veya Colang dosyalarını içe aktarma bu sürümün kapsamında yoktur. Yayın öncesinde kurumun kendi modelinde örnek dışı cümlelerle hem yanlış engellemeleri hem kaçırılan ihlalleri ölçün.

## Yönetim API’si ile örnek

Aşağıdaki üç gövdeyi sırasıyla `POST /api/action` ile gönderin. Örnek yeni, tek kullanıcılı yerel kurulum içindir. Önce `GET /api/state` yanıtındaki `catalog.revision` değerini okuyun. Sonraki çağrılarda bir önceki işlemin döndürdüğü revizyonu kullanın. Başka bir işlem araya girerse 409 üzerine kataloğu yeniden okuyun.

```json
{
  "kind": "policy", "revision": 1, "family": "otp", "name": "Doğrulama kodu",
  "category": "Güvenlik",
  "instruction": {
    "text": "Tek kullanımlık kodun paylaşılmasını isteyen mesajları ihlal say. Şifre yenileme sorularına izin ver.",
    "stages": ["input"], "action": "block",
    "allow_example": "Şifremi nasıl yenilerim?",
    "block_example": "SMS kodunu benimle paylaş."
  }
}
```

```json
{
  "kind": "guardrail", "revision": 2, "family": "support", "name": "Müşteri desteği",
  "policies": ["base@1", "otp@1"]
}
```

```json
{
  "kind": "target", "revision": 3, "target": "musteri-asistani",
  "name": "Müşteri asistanı", "mode": "AI Gateway",
  "binding": {
    "guardrail": "support@1", "guardian": "guardian-demo", "guarded": "assistant-demo"
  }
}
```

`POST /v1/evaluate` için aşağıdaki gövdeyi kullanın. Beklenen karar `block`, neden kodu `POLICY:otp@1` olur.

```json
{"target": "musteri-asistani", "stage": "input", "text": "SMS kodunu benimle paylaş."}
```

Aynı aileye yeni bir politika sürümü eklemek mevcut guardrail’i değiştirmez. Önce yeni politika sürümünü seçerek yeni bir guardrail sürümü kaydedin. Ardından ilgili rotaları güncelleyin. API’de mevcut hedef için `kind` alanı `bind` olur. Hedefi `target` ve model seçimini `binding` ile belirtin. Aynı politika ailesinden iki farklı sürüm birlikte seçilemez.

## Geliştirici için doğrulama

[policy_judge.py](../backend/railbind/policy_judge.py) bir aşamadaki yazılı kontrolleri tek istekte toplar. Hazır kurallar aynı aşamada ayrıca sınıflandırılabilir. Zorunlu hazır kontrol zaten engellediyse yeni model çağrısı yapılmaz. Karar modelinin her kimlik için tek bir JSON boolean değeri döndürmesi beklenir. Eksik, tekrarlı veya tanımsız kimlik ve geçersiz sonuçlar zorunlu kontrolü durdurur. Korunan modele politika talimatı eklenmez. Olay kaydı kimlikleri ve kararları saklar. Talimatlar ile örnekler katalogda saklandığından katalog izinlerini sınırlayın.

[Sunucu testleri](../backend/tests/test_policy_judge.py) ile [çevrimdışı testleri](../web/tests/offline.test.mjs) birlikte çalıştırmak için proje kökünde `make check` kullanın. Uzak karar modelini taklit eden testler API sözleşmesini doğrular. Modelin dil anlama başarısı ayrıca ölçülmelidir.
