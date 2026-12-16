// Run only against a disposable local instance and its seeded catalog.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')

async function main() {
  const browser = await chromium.launch({ headless: true })
  try {
    for (const width of [1440, 390, 320]) {
      const page = await browser.newPage({
        viewport: { width, height: 920 },
        locale: 'tr-TR',
        colorScheme: 'dark',
      })
      const failures = []
      page.on('pageerror', (err) => failures.push(err.message))
      page.on('response', (res) => {
        if (res.status() >= 400) failures.push(res.status() + ': ' + res.url())
      })
      page.on('console', (msg) => {
        if (msg.type() === 'error') failures.push(msg.text())
      })
      const button = (name) => page.getByRole('button', { name, exact: true }).first()
      const heading = (name) => page.getByRole('heading', { name, exact: true, level: 1 }).waitFor()
      const expectFit = async () => {
        const overflow = await page.evaluate(() =>
          Math.max(0, document.documentElement.scrollWidth - innerWidth),
        )
        assert.ok(overflow <= 1, 'unexpected page overflow ' + width + ' ' + overflow)
      }
      const nav = async (name) => {
        if (width < 901) await button('Open menu').click()
        await page.locator('aside').getByRole('button', { name, exact: true }).click()
      }
      await page.goto('http://127.0.0.1:8080')
      await heading('Overview')
      await expectFit()
      assert.equal(await page.locator('html').getAttribute('lang'), 'en')
      assert.equal(await page.locator('html').getAttribute('data-theme'), 'light')
      await button('Dark').click()
      await page.getByRole('combobox', { name: 'Language' }).selectOption('tr')
      await heading('Genel bakış')
      await page.reload()
      await heading('Genel bakış')
      assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
      await page.getByRole('combobox', { name: 'Dil' }).selectOption('en')
      await heading('Overview')
      await button('Light').click()
      await page.reload()
      await heading('Overview')
      assert.equal(await page.locator('html').getAttribute('data-theme'), 'light')
      await button('Open Playground').click()
      await heading('Playground')
      await button('Email').click()
      await button('Run test').click()
      await page.getByText('The request stopped before the model was called.', { exact: true }).waitFor()
      await button('Output block').click()
      await button('Run test').click()
      await page.getByText('The output was blocked.', { exact: true }).waitFor()
      await expectFit()
      await button('Run examples (5)').click()
      await page.getByRole('heading', { name: 'Example results', exact: true }).waitFor()
      await page.locator('button.scenario-row').nth(4).waitFor()
      assert.equal(await page.locator('button.scenario-row').count(), 5)
      await page.locator('button.scenario-row').nth(1).click()
      await page.getByText('The request stopped before the model was called.', { exact: true }).waitFor()
      await expectFit()
      if (process.env.CI) {
        await page.screenshot({ path: 'reports/playground-' + width + '.png', fullPage: true, animations: 'disabled' })
      }
      await nav('Policies')
      await heading('Policies')
      await button('New policy').click()
      const dialog = page.getByRole('dialog')
      await dialog.getByLabel('Name', { exact: true }).fill('Checks ' + width)
      await dialog.getByRole('button', { name: 'One-time codes' }).click()
      await dialog.getByRole('button', { name: 'Save draft' }).click()
      await button('Continue editing').click()
      await dialog.getByRole('button', { name: /Save version/ }).click()
      await dialog.waitFor({ state: 'hidden' })
      await page.getByRole('heading', { name: 'Checks ' + width }).waitFor()
      for (const name of [
        'Guardrails',
        'Targets',
        'Models',
        'MCP servers',
        'Release history',
        'Decision logs',
        'API guide',
        'Settings',
      ]) {
        await nav(name)
        await heading(name)
        await expectFit()
        if (name === 'Decision logs') {
          await page.getByText('Local audit journal', { exact: true }).waitFor()
          await page.getByLabel('Request or trace ID').fill('a'.repeat(32))
          await button('Find in journal').click()
          await page.getByText('No matching records.', {exact: true}).waitFor()
          await expectFit()
        }
        if (name === 'Targets') {
          await button('Traffic').click()
          await dialog.getByRole('heading', { name: 'Shadow comparison' }).waitFor()
          await expectFit()
          await dialog.getByRole('button', { name: 'Cancel' }).click()
          await dialog.waitFor({ state: 'hidden' })
        }
      }
      await nav('Playground')
      await page.getByRole('combobox', {name:'Target', exact:true}).selectOption('operations-tools')
      await button('Sensitive result').click()
      await button('Run simulation').click()
      await page.getByText('Tool input or result blocked.', {exact:true}).waitFor()
      await expectFit()
      if (process.env.CI) {
        await page.screenshot({ path: 'reports/mcp-' + width + '.png', fullPage: true, animations: 'disabled' })
      }
      assert.deepEqual(failures, [])
      await page.close()
    }
  } finally {
    await browser.close()
  }
}
main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
