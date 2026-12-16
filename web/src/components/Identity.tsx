import { slug } from '../domain.ts'
import { L } from '../i18n.ts'

export function identity(name: string, id: string, setName: (v: string) => void, setId: (v: string) => void) {
  return (
    <div className="pair">
      <label>
        {L('Name', 'Ad')}
        <input
          required
          minLength={2}
          maxLength={64}
          value={name}
          onChange={(e) => {
            if (id === slug(name)) setId(slug(e.target.value))
            setName(e.target.value)
          }}
        />
      </label>
      <label>
        {L('Identifier', 'Kimlik')}
        <input
          value={id}
          onChange={(e) => setId(e.target.value)}
          required
          pattern="[a-z][a-z0-9\-]{1,47}"
          title={L(
            'Start with a lowercase letter. Use 2–48 lowercase letters, digits or hyphens.',
            'Küçük harfle başlayın. 2–48 karakter, küçük harf, sayı veya tire kullanın.',
          )}
        />
      </label>
    </div>
  )
}
