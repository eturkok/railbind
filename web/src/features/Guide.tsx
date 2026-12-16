import { L } from '../i18n.ts'
import { CopyButton, Head, pages } from '../ui.tsx'

export function Guide() {
  const endpoints = [
    [
      '/v1/evaluate',
      L('Decision API', 'Karar API’si'),
      L(
        'The gateway calls each stage and applies the content decision.',
        'Gateway her aşamayı ayrı çağırır ve dönen içerik kararını uygular.',
      ),
      {
        target: 'staff-chat',
        stage: 'input',
        text: L('Email test@example.org', 'E-posta test@example.org'),
      },
    ],
    [
      '/v1/chat/completions',
      L('Chat proxy', 'Sohbet proxy’si'),
      L(
        'Use the target ID as the model. SSE starts after the full output passes checks and audit.',
        'Model alanına hedef kimliğini yazın. SSE, tüm yanıt denetlenip karar kaydedildikten sonra başlar.',
      ),
      { model: 'staff-chat', messages: [{ role: 'user', content: L('Hello', 'Merhaba') }], stream: false },
    ],
    [
      '/v1/mcp/operations-tools',
      L('MCP tool catalog', 'MCP araç kataloğu'),
      L('List tools without invoking them. The MCP gateway manages which tools the caller can see.',
        'Araçları çalıştırmadan listeleyin. Kullanıcının hangi araçları göreceğini MCP gateway yönetir.'),
      { jsonrpc: '2.0', id: 1, method: 'tools/list', params: { _meta: {
        'io.modelcontextprotocol/protocolVersion': '2026-07-28',
        'io.modelcontextprotocol/clientCapabilities': {},
        'io.modelcontextprotocol/clientInfo': {name:'railbind-example', version:'1.0'},
      } } },
    ],
  ] as const
  return (
    <>
      <Head
        title={pages.guide}
        sub={L(
          'Set RB_URL to the external gateway. Follow its authentication and access rules.',
          'RB_URL için dış gateway adresini kullanın. Kimlik ve erişim kurallarını gateway uygular.',
        )}
      />
      {endpoints.map(([path, name, desc, body]) => {
        const code = [
          'curl -X POST "$RB_URL' + path + '"',
          "  -H 'Content-Type: application/json'",
          ...(path.startsWith('/v1/mcp/') ? [
            "  -H 'Accept: application/json, text/event-stream'",
            "  -H 'MCP-Protocol-Version: 2026-07-28'",
            "  -H 'Mcp-Method: tools/list'",
          ] : []),
          "  -d '" + JSON.stringify(body, null, 2) + "'",
        ].join(' \\\n')
        return (
          <section className="panel formpanel" key={path}>
            <h2>{name}</h2>
            <p>{desc}</p>
            <div className="between">
              <span className="row">
                <span className="tag green">POST</span>
                <code>{path}</code>
              </span>
              <CopyButton value={code} />
            </div>
            <pre>{code}</pre>
          </section>
        )
      })}
      <p className="note">
        {L(
          'Decisions return HTTP 200. The proxy uses 403 for blocks, 422 for invalid requests and 503 for required checks that could not run.',
          'Karar API’si 200 döndürür. Proxy engel için 403, geçersiz istek için 422, zorunlu kontrol çalışmadığında 503 döndürür.',
        )}
      </p>
    </>
  )
}
