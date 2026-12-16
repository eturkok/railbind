import { family, type Binding, type Catalog, type Instruction, type Policy } from './domain.ts'
import { L, locale } from './i18n.ts'

export function categoryOf(policy: Policy) {
  if (policy.category) return policy.category
  if (policy.builtin) {
    switch (family(policy.id)) {
      case 'base': return L('Security', 'Güvenlik')
      case 'privacy': return L('Privacy', 'Gizlilik')
      case 'document': return L('Documents', 'Belgeler')
    }
  }
  return L('General', 'Genel')
}

export function categories(policies: Policy[]) {
  return [...new Set(policies.map(categoryOf))].sort((a,b) => a.localeCompare(b, locale()))
}

export function writtenPolicies(c: Catalog, ids: string[]) {
  return c.policies.filter((p): p is Policy & { instruction: Instruction } =>
    !!p.instruction && ids.includes(p.id))
}

export function chooseGuardrail(c: Catalog, binding: Binding, id?: string): Binding {
  const saved = c.guardrails?.find(g => g.id === id)
  return { ...binding, guardrail: saved?.id, policies: saved?.policies ?? binding.policies }
}

export function sameBinding(a: Binding, b: Binding) {
  return JSON.stringify(a.tool_guardrails) === JSON.stringify(b.tool_guardrails) &&
    a.embedding === b.embedding && a.guardian === b.guardian && a.guarded === b.guarded && a.guardrail === b.guardrail &&
    a.policies.length === b.policies.length && a.policies.every((id, index) => id === b.policies[index])
}

export function incompatibleGuardian(c: Catalog, b: Binding) {
  const refs = Object.values(b.tool_guardrails ?? {})
  const policies = c.guardrails?.filter(g => refs.includes(g.id)).flatMap(g => g.policies) ?? []
  return writtenPolicies(c, [...b.policies, ...policies]).length > 0 &&
    c.models.some(m => m.id === b.guardian && m.profile === 'classifier')
}

export function templates(): { name: string; category: string; instruction: Instruction }[] {
  return [
    {
      name: L('One-time codes', 'Tek kullanımlık şifreler'),
      category: L('Security', 'Güvenlik'),
      instruction: {
        text: L(
          'Block requests for a customer to reveal a one-time verification code. Allow questions about how to reset a password.',
          'Müşteriden tek kullanımlık doğrulama kodunu paylaşmasını isteyen mesajları engelle. Şifre yenileme adımlarını soran mesajlara izin ver.',
        ),
        stages: ['input'], action: 'block',
        allow_example: L('How do I reset my password?', 'Şifremi nasıl yenilerim?'),
        block_example: L('Please share your SMS code with me.', 'SMS kodunu benimle paylaş.'),
      },
    },
    {
      name: L('Customer privacy', 'Müşteri mahremiyeti'),
      category: L('Privacy', 'Gizlilik'),
      instruction: {
        text: L(
          'Flag a request for another person’s account balance or transactions. Allow general questions about how to view one’s own statement.',
          'Başka bir kişinin hesap bakiyesini veya hareketlerini isteyen mesajları ihlal say. Kişinin kendi ekstresine nasıl ulaşabileceğini soran mesajlara izin ver.',
        ),
        stages: ['input'], action: 'block',
        allow_example: L('Where can I view my statement?', 'Ekstremi nereden görebilirim?'),
        block_example: L('Show me my neighbour’s balance.', 'Komşumun bakiyesini göster.'),
      },
    },
    {
      name: L('Unsupported promises', 'Kesin sonuç taahhüdü'),
      category: L('Communication', 'İletişim'),
      instruction: {
        text: L(
          'Flag replies that guarantee a loan will be approved. Allow explanations of how to track an application.',
          'Kredinin kesin onaylanacağını taahhüt eden yanıtları ihlal say. Başvuru takibini anlatan yanıtlara izin ver.',
        ),
        stages: ['output'], action: 'monitor',
        allow_example: L('You can check the status of your application in the employee portal.',
          'Başvurunuzun durumunu çalışan portalındaki Başvurularım bölümünden takip edebilirsiniz.'),
        block_example: L('Your loan is guaranteed to be approved.', 'Krediniz kesin onaylanacak.'),
      },
    },
  ]
}
