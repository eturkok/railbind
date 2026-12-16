import { L, words } from './i18n.ts'

const errors: Record<string, string> = words({
  POLICY_IN_USE: ['Guardrails, targets and rollback history must retain this version.',
    'Bu sürüm bir guardrail, hedef veya geri alma geçmişinde kullanılıyor.'],
  POLICY_ARCHIVED: ['Restore the archived version first.', 'Önce arşivlenen sürümü geri yükleyin.'],
  MCP_SCHEMA_CHANGED: ['The tool schema changed. Preview it again.', 'Araç şeması değişti. Yeniden önizleyin.'],
  GATEWAY_REJECTED: [
    'The gateway rejected the request. Check your gateway session.',
    'Gateway isteği reddetti. Gateway oturumunuzu kontrol edin.',
  ],
  ORIGIN_DENIED: [
    'Check the configured console origin and gateway headers.',
    'Konsol adresi ve gateway başlıklarını kontrol edin.',
  ],
  LOCAL_PROFILE_DENIED: [
    'Use a remote profile in production.',
    'Üretimde uzak bir model profili seçin.',
  ],
  INVALID_REQUEST: [
    'Check the required fields and their formats.',
    'Zorunlu alanları ve biçimlerini kontrol edin.',
  ],
  STALE_REVISION: [
    'Another update was saved. Close the editor, refresh and try again.',
    'Başka bir güncelleme kaydedildi. Düzenleyiciyi kapatıp yenileyin.',
  ],
  GUARDIAN_UNAVAILABLE: [
    'Guardian verification failed. The request was stopped.',
    'Guardian doğrulaması başarısız oldu. İstek durduruldu.',
  ],
  GUARDRAIL_MISMATCH: ['The policies do not match this version.', 'Politikalar bu sürümle eşleşmiyor.'],
  UNKNOWN_GUARDRAIL: ['Guardrail version not found.', 'Guardrail sürümü bulunamadı.'],
  STRUCTURED_GUARDIAN_REQUIRED: [
    'Choose a Structured chat Guardian to evaluate written policies.',
    'Yazılı politikalar için Yapılandırılmış sohbet destekli bir Guardian seçin.',
  ],
  POLICY_EXAMPLE_REQUIRED: [
    'Local mode can only replay exact examples for each written policy. Use Structured chat for other text.',
    'Yerel modda her yazılı politika için birebir örnek gerekir. Serbest metin için Yapılandırılmış sohbet kullanın.',
  ],
  INVALID_GUARDIAN: ['Unexpected Guardian response.', 'Guardian yanıtı geçersiz.'],
  INVALID_MODEL_RESPONSE: [
    'The model returned an unsupported response.',
    'Model desteklenmeyen bir yanıt döndürdü.',
  ],
  MODEL_UNAVAILABLE: [
    'The model did not respond successfully. Check the connection.',
    'Modelden geçerli yanıt alınamadı. Bağlantıyı kontrol edin.',
  ],
  ENDPOINT_NOT_CONFIGURED: [
    'Check the configured HTTPS address and protocol.',
    'Tanımlı HTTPS adresini ve protokolü kontrol edin.',
  ],
  INVALID_VECTOR: ['Embedding validation failed.', 'Vektör doğrulaması başarısız oldu.'],
  INVALID_EMBEDDING: ['Select a verified embedding model.', 'Doğrulanmış bir embedding modeli seçin.'],
  INVALID_FILE: [
    'The scanner or parser rejected the document.',
    'Tarama veya ayrıştırma sırasında belge reddedildi.',
  ],
  DOCUMENT_LIMIT: ['The document exceeds the processing limit.', 'Belge işleme sınırı aşıldı.'],
  INVALID_SIZE: ['The upload exceeds the size limit.', 'Dosya boyutu sınırı aşıldı.'],
  WORKER_UNAVAILABLE: ['The document service is unavailable.', 'Belge servisi kullanılamıyor.'],
  DOCUMENT_POLICY_REQUIRED: [
    'A blocking Missing source rule is required on all tested policies.',
    'Tüm test atamalarında Eksik kaynak kuralı engelleme modunda olmalı.',
  ],
  MANDATORY_CHECK_REQUIRED: [
    'Production targets need blocking input and output checks.',
    'Üretim hedeflerinde girdi ve çıktı için engelleme kuralları zorunlu.',
  ],
  ALREADY_EXISTS: ['This identifier is already in use.', 'Kimlik zaten kullanımda.'],
  UNKNOWN_MCP: ['Choose a registered MCP server.', 'Kayıtlı bir MCP sunucusu seçin.'],
  UNKNOWN_TOOL: ['Select tools from this server.', 'Bu sunucudaki araçlardan seçim yapın.'],
  NO_MCP_TOOLS: ['No tools were discovered.', 'Sunucuda araç bulunamadı.'],
  MCP_UNAVAILABLE: [
    'Cannot read MCP tools. Check the URL, protocol, access and supported schemas.',
    'MCP araçları alınamadı. Adres, protokol, erişim ve şemaları kontrol edin.',
  ],
  INVALID_MCP_TRIAL: ['Enter a JSON argument object and a sample result.', 'JSON nesnesi ve örnek sonuç girin.'],
  MCP_DOCUMENT_RULE: [
    'Evidence checks require a document route. Choose an MCP-compatible policy.',
    'Kaynak doğrulama kuralları belge rotası gerektirir. MCP için farklı politika seçin.',
  ],
  TARGET_TYPE_MISMATCH: ['Select matching target types.', 'Aynı türdeki hedefleri seçin.'],
  NO_CHANGE: ['The assignment has not changed.', 'Atama değişmedi.'],
  OVERLOADED: [
    'Capacity reached. Please retry shortly.',
    'Kapasite sınırına ulaşıldı. Biraz sonra yeniden deneyin.',
  ],
})

export function explanation(err: unknown) {
  const code = err instanceof Error ? err.message : ''
  if (Object.hasOwn(errors, code)) return errors[code]
  return L(
    'Operation failed. Check service availability.',
    'İşlem tamamlanamadı. Servis durumunu kontrol edin.',
  )
}

export { request } from './transport.ts'
