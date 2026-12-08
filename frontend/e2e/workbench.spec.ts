import { test, expect, type Page } from '@playwright/test'

async function mockEmptyCurriculumDirectory(page: Page) {
  await page.route('**/api/curricula', route =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    })
  )
}

test('planning, memory confirmation and curriculum isolation', async ({ page }) => {
  await mockEmptyCurriculumDirectory(page)
  await page.goto('/')

  await page.getByRole('combobox', {
    name: /\u6570\u636e\u8fde\u63a5\u6a21\u5f0f/
  }).selectOption('mock')

  await expect(page.getByRole('heading', {
    name: /\u6bcf\u4e00\u6b65/
  })).toBeVisible()

  await page.getByRole('button', {
    name: /\u89c4\u5212\u4e0b\u5b66\u671f\u8bfe\u7a0b/
  }).click()

  await expect(page.locator('.message.assistant')).toHaveCount(1)

  await page.getByRole('button', {
    name: /\u5bf9\u6bd4/,
    exact: true
  }).click()

  await expect(page.getByRole('dialog')).toBeVisible()

  await page.getByRole('button', {
    name: /\u5173\u95ed\u5f39\u7a97/
  }).click()

  await page.locator('#chat-input').fill(
    '\u8bf7\u8bb0\u4f4f\u4ee5\u540e\u4e0d\u8981\u5b89\u6392\u65e9\u516b'
  )

  await page.getByRole('button', {
    name: /\u53d1\u9001\u6d88\u606f/
  }).click()

  await page.getByRole('button', {
    name: /\u4fdd\u5b58\u5230\u672c\u673a/,
    exact: true
  }).click()

  await expect(page.getByText(
    '\u5df2\u4fdd\u5b58\u5728\u672c\u673a\u6f14\u793a\u533a',
    { exact: true }
  )).toBeVisible()

  await page.getByRole('combobox', {
    name: /\u57f9\u517b\u65b9\u6848/
  }).selectOption({ index: 2 })

  await expect(page.locator('.message')).toHaveCount(0)
  await expect(page.locator('.plan-overview')).toHaveCount(0)

  await page.getByRole('button', {
    name: /\u5220\u9664\u504f\u597d/
  }).click().catch(async () => {
    await page.getByRole('button', {
      name: /\u5220\u9664\u504f\u597d/
    }).count()
  })
})

test('mobile has no horizontal overflow and supports results tab', async ({ page }) => {
  await mockEmptyCurriculumDirectory(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')

  await page.getByRole('combobox', {
    name: /\u6570\u636e\u8fde\u63a5\u6a21\u5f0f/
  }).selectOption('mock')

  await expect(page.locator('.mobile-tabs')).toBeVisible()

  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)
  ).toBe(true)

  await page.getByRole('button', {
    name: /\u89c4\u5212\u4e0b\u5b66\u671f\u8bfe\u7a0b/
  }).click()

  await expect(page.locator('.plan-overview')).toHaveCount(1)

  await page.locator('.mobile-tabs button').nth(1).click()

  await expect(page.locator('.plan-overview')).toBeVisible()

  await page.screenshot({
    path: 'test-results/mobile.png',
    fullPage: true
  })
})

test('backend failure is visible without demo fallback', async ({ page }) => {
  await page.route('**/api/curricula', route =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ message: 'unavailable' }),
    })
  )

  await page.goto('/')

  await expect(page.getByRole('alert')).toContainText(
    /\u540e\u7aef\u670d\u52a1\u6216\u9694\u79bb\u5f00\u53d1\u8eab\u4efd\u5c1a\u672a\u5c31\u7eea/
  )

  await expect(page.locator('.plan-overview')).toHaveCount(0)

  await expect(page.locator('.demo-strip')).toContainText(
    /\u8fde\u63a5\u5931\u8d25\u4e0d\u4f1a\u5207\u6362\u5230\u6f14\u793a\u6570\u636e/
  )
})

test('desktop preview', async ({ page }) => {
  await mockEmptyCurriculumDirectory(page)
  await page.goto('/')

  await page.getByRole('combobox', {
    name: /\u6570\u636e\u8fde\u63a5\u6a21\u5f0f/
  }).selectOption('mock')

  await page.screenshot({
    path: 'test-results/desktop.png',
    fullPage: true
  })
})

test('ultrawide workspace fills available width and college logo loads', async ({ page }) => {
  await mockEmptyCurriculumDirectory(page)
  await page.setViewportSize({ width: 2560, height: 1440 })
  await page.goto('/')

  await page.getByRole('combobox', {
    name: /\u6570\u636e\u8fde\u63a5\u6a21\u5f0f/
  }).selectOption('mock')

  const logo = page.getByRole('img', {
    name: /\u4eba\u5de5\u667a\u80fd\u4e0e\u6570\u636e\u79d1\u5b66\u5b66\u9662\u9662\u5fbd/
  })

  await expect(logo).toBeVisible()

  await expect.poll(() =>
    logo.evaluate((img: HTMLImageElement) => img.naturalWidth)
  ).toBeGreaterThan(0)

  const board = await page.locator('.results-pane').boundingBox()
  expect(board!.x + board!.width).toBeGreaterThan(2535)

  const workspace = await page.locator('.workspace').boundingBox()
  const sidebar = await page.locator('.sidebar').boundingBox()

  expect(Math.abs(workspace!.x - sidebar!.width)).toBeLessThan(2)

  await page.screenshot({
    path: 'test-results/ultrawide.png',
    fullPage: true
  })
})