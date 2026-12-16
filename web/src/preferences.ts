// Run before CSS paints. This small standalone bundle shares the console's storage defaults.
import { lang, preference } from './i18n.ts'
const root = document.documentElement
root.lang = lang()
root.dataset.theme = preference('theme', 'light') === 'dark' ? 'dark' : 'light'
