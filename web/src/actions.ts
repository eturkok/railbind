import { request } from './api.ts'
import type { Catalog, Result } from './domain.ts'
import { L, type Language } from './i18n.ts'
import type { Controls } from './ui.tsx'

type Context = Pick<Controls, 'catalog' | 'session' | 'busy' | 'notice' | 'drafts' | 'lab'> & {
  language: Language
  refresh: () => Promise<void>
  wait: (value: boolean) => void
  onError: (error: unknown) => void
  replaceCatalog: (catalog: Catalog) => void
}

// Keep transport and error handling out of the editor components.
export function workspaceActions({
  catalog, session, busy, notice, drafts, lab, language, refresh, wait, onError, replaceCatalog,
}: Context): Controls {
  const revision = catalog.revision
  async function update(path: string, command: object) {
    wait(true)
    try {
      const updated = await request<Catalog>(path, { ...command, revision })
      replaceCatalog(updated)
      notice(L('Changes saved.', 'Değişiklikler kaydedildi.'))
      return true
    } catch (e) {
      onError(e)
      return false
    } finally {
      wait(false)
    }
  }
  const ui: Controls = {
    catalog,
    session,
    busy,
    notice,
    drafts,
    async saveDraft(draft, discard = false) {
      wait(true)
      try {
        if (discard) await request('drafts/discard', { family: draft.family, version: draft.version })
        else await request('drafts', draft)
        await refresh()
        notice(
          discard ? L('Draft discarded.', 'Taslak silindi.') : L('Draft saved.', 'Taslak kaydedildi.'),
        )
        return true
      } catch (e) {
        onError(e)
        return false
      } finally {
        wait(false)
      }
    },
    lab,
    async save(cmd) {
      const success = await update('action', cmd)
      if (success && cmd.kind === 'policy' && cmd.draft_version) await refresh()
      return success
    },
    async test(trial, signal) {
      wait(true)
      try {
        const result = await request<Result[]>('test', { ...trial, revision, language }, signal)
        // Logs and overview refresh on navigation. Do not refetch the entire log per example.
        return result
      } catch (e) {
        if (!signal?.aborted) onError(e)
        return null
      } finally {
        wait(false)
      }
    },
    async verify(id) {
      wait(true)
      try {
        await request('verify/' + id, {})
        notice(session.mode === 'offline'
          ? L('Profile format checked locally. No connection was made.', 'Profil biçimi yerel olarak kontrol edildi. Bağlantı kurulmadı.')
          : L('Connection checked.', 'Bağlantı kontrol edildi.'))
      } catch (e) {
        onError(e)
      } finally {
        wait(false)
      }
    },
  }
  return ui
}
