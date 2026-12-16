# RailBind geliştirici rehberi

## İlk çalışma

macOS veya Linux üzerinde Python 3.14, Node.js 26, npm ve Make kullanın. Projenin kök dizininde çalışın. İlk kurulum için kurumun Python ve npm paket depolarına erişim gerekir.

```sh
make setup
make check
make dev
```

[Uygulamayı açın](http://127.0.0.1:8080). Python değişikliklerinde sunucu yeniden başlar. Arayüz değişiklikleri otomatik derlenir, tarayıcıyı yenilemeniz yeterlidir. Durdurmak için Control+C kullanın. Başka bir port için `make dev PORT=8090` çalıştırın. Sadece uygulamayı deneyecekseniz dağıtım paketindeki `./run.sh` yeterlidir.

## İlk değişikliğiniz

**Playground** ekranında **Çalışan asistanı** hedefini seçip **Örnekleri çalıştır** düğmesine basın. Ardından **Aday atamayla karşılaştır** seçeneğini açın. Adayda **Temel koruma** seçimini kaldırıp **Veri gizliliği** seçin. Beş örneği yeniden çalıştırın.

| Örnek | Etkin atama | Aday atama |
| --- | --- | --- |
| Normal istek | İzin | İzin |
| E-posta | Girdide engel | Girdide engel |
| Talimat | Girdide engel | İzin |
| Çıktı engeli | Çıktıda engel | İzin |
| Kaynaklı yanıt | İzin | İzin |

İki kararın değişmesi beklenir. Sonuç satırına tıklayarak denetim adımlarını inceleyin. Karar kayıtlarında karşılaştırma kimliğini aratarak aynı denemenin iki kaydını bulun. Test hedefin atamasını değiştirmez. Bu örnekteki aday daha az kontrol uygular.

## Kodu nerede değiştirmeli?

| İhtiyaç | Başlangıç noktası |
| --- | --- |
| MCP bağlantısı, araç başına guardrail ve denetim | [MCP rehberi](MCP.tr.md) ve [sözleşme testleri](../backend/tests/test_mcp.py) |
| Yeni yazılı politika ve guardrail | [Uygulama ve API örnekleri](POLICIES.tr.md) |
| Doğal dil şablonları ve kategoriler | [policies.ts](../web/src/policies.ts) |
| Karar modeli mesajları ve JSON doğrulama | [policy_judge.py](../backend/railbind/policy_judge.py) |
| Guardrail sürümleme ve atama | [catalog.py](../backend/railbind/catalog.py) ve [Guardrails.tsx](../web/src/features/Guardrails.tsx) |
| Mevcut kuralları açmak veya izleme moduna almak | Politikalar → Yeni sürüm → Test et → Hedefler |
| Yeni kural, aşama veya iki dilde etiket | [rules.py](../backend/railbind/rules.py) |
| Kuralın karara etkisi | [engine.py](../backend/railbind/engine.py) |
| Yeni model protokolü | [models.py](../backend/railbind/models.py) ve [contracts.py](../backend/railbind/contracts.py) |
| Yönetim ve istemci rotaları | [management.py](../backend/railbind/management.py) ve [inference.py](../backend/railbind/inference.py) |
| Karşılaştırma ve dosyalı test | [playground.py](../backend/railbind/playground.py) ve [Playground.tsx](../web/src/features/Playground.tsx) |
| Ekran, bileşen veya tema | [features](../web/src/features), [components](../web/src/components), [tokens.css](../web/src/styles/tokens.css) |

Yönetim ve runtime API’leri ayrı gateway’ler arkasında çalışır. [Gateway sözleşmesini ve geçiş sırasını](GATEWAY.tr.md) inceleyin. Yeni işlemlere yerel kullanıcı, rol veya onay adımı eklemeyin.

Yeni bir hazır sinyal eklerken `rules.py` dosyasında `Code` listesine sabit bir kimlik, `RULES` tablosuna İngilizce ve Türkçe adlarıyla birlikte kural tanımını ekleyin. Geçerli aşamaları belirtin. `make contracts` ile arayüz tanımlarını ve OpenAPI dosyasını güncelleyin. İzin, engel, izleme ve hatalı aşama örneklerini test edin. Kalıcı atama için yeni politika sürümü oluşturun.

## Değişikliği teslim etmeden önce

`make doctor` kurulu araçları kontrol eder. `make lint` kod denetimini, `make check` derlemeyi ve testleri, `make quality` iki dilli karar senaryolarını çalıştırır. Paket oluşturmak için geliştirme izleyicisini kapatıp `make package` çalıştırın.

Çevrimdışı HTML örnek veriler kullanır. Sayfa yenilenince deneme verileri sıfırlanır. Bu sürümde metin araması yereldir. Gerçek PDF taraması ve embedding doğrulaması için [işletim kılavuzundaki](OPERATIONS.md) servisleri kullanın. [Katkı rehberi](../CONTRIBUTING.md) ayrıntılı kabul koşullarını içerir.
