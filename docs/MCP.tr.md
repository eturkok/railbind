# LLM ve MCP için ortak guardrail

RailBind’de rota, korunan LLM’i veya MCP sunucusunu belirler. Gateway, çağrıyı iletmeden önce istemcinin hangi rotaya ve araca erişebileceğini denetler. RailBind, MCP isteklerinin içeriğini ve dönen sonuçları kontrol eder. Ayrıntılar için [gateway sözleşmesini](GATEWAY.tr.md) okuyun.

## Konsolda bağlama

1. **Politikalar** sayfasında bir kategori seçin. Doğal dilde bir kural ile engellenecek ve geçebilecek örnekler yazın. Girdi ve çıktı aşamalarını seçin. Sürümü kaydedin.
2. **Guardrails** sayfasında birden fazla politika sürümünü seçin. Örneğin ortak kurallar için `ortak@1`, durum sorgularında ek mahremiyet kontrolleri için `durum@1` oluşturun. İkinci gruba da gereken ortak politikaları ekleyin.
3. **MCP sunucuları** sayfasında sunucunun HTTPS adresini, protokol sürümünü ve süre sınırını girin. Araç keşfi sunucudan yapılır. Geliştirme ortamında örnek sunucu hazırdır.
4. **LLM’e bağla** ile sohbet rotasına, **MCP’ye bağla** ile araç rotasına aynı guardrail’i bağlayın. Her rotada Guardian seçin. MCP için varsayılanı `ortak@1` olarak bırakıp `get_status` satırına `durum@1` atayabilirsiniz. Önizleyin ve uygulayın.
5. Playground’da aracın JSON argümanlarını ve örnek sonucunu girin. Simülasyon aracı çalıştırmaz. Karar kayıtlarında çalışan guardrail ve politika sürümleri görünür.

**Araç düzeyindeki seçim varsayılanın yerini alır.** Örneğin `"tool_guardrails":{"get_status":"durum@1"}` seçilirse `search_documents` ve özel ataması olmayan tüm diğer araçlarda rota varsayılanı çalışır. `{}` tüm araçlar için ortak politikayı uygular. Özel atama yalnızca keşfedilmiş araçlara yapılabilir. Yeni araç adları otomatik erişim hakkı oluşturmaz. Araç görünürlüğü ve çalıştırma izni MCP gateway’de yönetilir.

## Yerel deneme

Yeni yerel veritabanında `operations-tools` hazırdır. Birleşik geliştirme servisinin portu 8080, Compose runtime portu 8081’dir. Keşif yanıtı sunucunun kayıtlı araç listesini döndürür.

```sh
curl -sS http://127.0.0.1:8080/v1/mcp/operations-tools \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2026-07-28' \
  -H 'Mcp-Method: tools/list' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}'
```

Aşağıdaki üç gövdeyi yeni yerel veritabanında sırayla `POST /api/action` adresine gönderin. Mevcut kurulumda her işlemden önce `GET /api/state` yanıtındaki `catalog.revision` değerini kullanın.

```json
{"kind":"guardrail","revision":1,"family":"ortak","name":"Ortak","policies":["base@1"]}
```

```json
{"kind":"bind","revision":2,"target":"staff-chat","binding":{"guardrail":"ortak@1","guardian":"guardian-demo","guarded":"assistant-demo"}}
```

```json
{"kind":"bind","revision":3,"target":"operations-tools","binding":{"guardrail":"ortak@1","guardian":"guardian-demo","guarded":"mcp-demo","tool_guardrails":{}}}
```

## Çalışma sınırları

Araç adı ve argümanları girdi kontrolüne girer. İhlalde araç çağrılmaz. Sonuçta içerik ve yapılandırılmış alanlar incelenir. Çıktı engellense de aracın daha önce yaptığı işlem geri alınamaz. Yan etki oluşturabilecek bir çağrı için gereken onay ve izinler bu nedenle gateway’de çağrıdan önce tamamlanmalıdır.

Bu sürüm HTTP üzerinden JSON yanıtlı MCP araç akışına odaklanır. Sürekli SSE akışları, resources ve prompts için genel amaçlı bir vekil sunulmaz. Belgeli soru cevaplamaya özgü kaynak kuralları MCP atamalarına eklenemez.
