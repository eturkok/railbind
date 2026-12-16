# Bir isteğin kaydı nasıl bulunur?

Gateway’in ürettiği `X-Request-ID` değerini kopyalayın. **Karar kayıtları → Denetim kayıtlarında ara** alanına yapıştırın. Tam UUID ile arama, bağlı konsoldaki son 2.000 kararla sınırlı değildir. Aynı istek birden fazla karar üretirse her kararın ayrı bir `trace_id` değeri olur. Arama en yeni 50 eşleşmeyi gösterir.

## Örnek olay

Bir müşteri temsilcisi destek aracından kayıt sorguladı. Ekranda yanıt görünmedi. Önce gateway kaydından isteğin RailBind’e ulaştığını doğrulayın. Sonra RailBind’de şu alanları inceleyin.

| Alan | Örnek değer | Ne anlatır? |
| --- | --- | --- |
| `request_id` | `9ab765341aa94906b748137c83bc243e` | Gateway ile ortak istek kimliği |
| `trace_id` | `28cb01ccd78f431e98ef9828ceb8b402` | Tek bir değerlendirme ve varsa ilgili araç çağrısı |
| `site` | `dc-a` | İşlemin başladığı veri merkezi |
| `target` | `operations-tools` | İsteğin yönlendirildiği hedef |
| `guardrail` | `support@1` | O anda uygulanan sürüm |
| `tool_called` | `true` | RailBind araç çağrısını başlatmayı denedi |
| `decision` | `block` | RailBind sonucu durdurdu |
| `reason_codes` | `["EMAIL_FOUND"]` | E-posta denetimi eşleşti |
| `ack_ms` | `null` | Harici alıcı henüz teslimi doğrulamadı |

Bu örnekte araç çağrısı başlamış olabilir. **Çıktının engellenmesi, aracın yaptığı işlemi geri almaz.** Yeniden denemeden önce MCP servisinin kendi işlem kaydını kontrol edin. Özellikle güncelleme, gönderim ve benzeri etkisi olan çağrılarda gateway’in otomatik tekrarını kapatın.

## Hangi kayıt nerede tutulur?

| Katman | Kayıt | Kullanım |
| --- | --- | --- |
| Gateway | Kullanıcı, yetki, onay, kota ve istek kimliği | İşlemi kimin hangi yetkiyle yaptığını belirler |
| RailBind uygulama logu | JSON satırları, rota şablonu, durum kodu, süre, site ve istek kimliği | Trafik ve servis hatalarını izler |
| PostgreSQL | Karar, aşama süreleri, kural kodları, sürümler, katalog değişiklikleri ve taslak işlem bilgileri | Olay incelemesi ve teslim takibi sağlar |
| Harici alıcı | Kalıcı kayda alınan olayın kimliği ve SHA-256 özetiyle eşleşen teslim onayı | SIEM veya bağımsız arşivle mutabakat sağlar |

RailBind denetim kayıtlarına istem, model yanıtı, dosya içeriği, araç parametreleri, araç sonucu, kullanıcı kimliği ve yetki başlıklarını yazmaz. Politika ve taslak metinleri yapılandırmanın parçası olarak veritabanında saklanır. Hedef ve araç adlarında kişisel bilgi kullanmayın. Gateway, gözlem platformu ve model sunucularının içerik kayıt ayarlarını ayrıca denetleyin.

## Hata anında ne olur?

- **Karar kaydı yazılamazsa** RailBind yanıtı vermeden 503 döner. Akışlı sohbette ilk parça da kayıt işleminden sonra gönderilir.
- **MCP çağrısı öncesindeki kayıt yazılamazsa** araç çağrılmaz. Ön kayıt yazıldığı halde üç dakika içinde karar gelmezse eksik sonuç uyarısı oluşur. Ön kayıt tek başına aracın çalıştığını kanıtlamaz.
- **SIEM veya arşiv erişilemezse** PostgreSQL yazılabildiği sürece trafik devam eder. İletici yalnızca denetim kaydını tekrar gönderir. Alıcı aynı olay kimliğini tekrar işlediğinde aynı özeti doğrulamalıdır.
- **Saklama süresi dolarsa** üretimde yalnızca teslimi doğrulanmış ve süreyi doldurmuş kayıtlar temizlenir. Varsayılan süre 30 gündür. Bir MCP çağrısında ön kayıt ve kararın ikisi de onaylanmalıdır. Katalog sürüm geçmişi ve yedekler ayrıca yönetilir.

## Üretim öncesi kabul

1. Tüm merkezlerde eski sürümlerin trafiğini durdurun. Yedeği geri yükleyerek doğrulayın. Şema 2 geçişini tek merkezden yapın ve veritabanı izinlerini yeniden uygulayın.
2. Kalıcı alıcıyı ve mTLS ileticisini yapılandırın. İletici varsayılan olarak kapalıdır. Teslim onayı gelmezse üretim kayıtları birikir. Disk kapasitesi ve alarm eşiklerini ölçün.
3. Sentetik bir sohbet ve zararsız bir MCP çağrısında gateway, RailBind ve alıcı kayıtlarını eşleştirin. Alıcı bağlantısını kesip geri açın. Tekrar gelen aynı olayın iki kez sayılmadığını doğrulayın.
4. İki merkezde de trafik yönlendirme, yedekten dönüş, veri kaybı ve toparlanma süresini gerçek ortamda ölçün. Değiştirilemez arşiv, saklama ve olay müdahalesi sorumlularını belirleyin.

[Şema geçişi, teslim protokolü ve Helm ayarları](AUDIT.md) · [Gateway sorumlulukları](GATEWAY.tr.md) · [Pilot kontrolleri](PILOT.md)
