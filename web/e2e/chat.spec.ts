import { expect, test } from '@playwright/test'

const question = 'What is the late penalty for projects?'

test('log in, ask, open a source, come back and log out', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Log in with GitHub' }).click()
  await expect(page.getByRole('banner')).toContainText('ada')

  await page.getByRole('textbox', { name: 'Question' }).fill(question)
  await page.getByRole('button', { name: 'Send' }).click()
  const answer = page.getByRole('article')
  await expect(answer).toHaveClass(/streaming/)
  await expect(answer).toHaveClass(/answered/)

  await answer.getByRole('button', { name: 'Source 1' }).first().click()
  const source = page.getByRole('complementary', { name: 'Sources' }).getByRole('listitem')
  await expect(source).toHaveAttribute('aria-current', 'true')
  await expect(source).toContainText('syllabus.md')

  await page.reload()
  const conversations = page.getByRole('navigation', { name: 'Conversations' })
  await conversations.getByRole('button', { name: question }).click()
  await expect(answer).toHaveClass(/answered/)

  await page.getByRole('button', { name: 'Log out' }).click()
  await page.reload() // the cookie is really gone
  await expect(page.getByRole('link', { name: 'Log in with GitHub' })).toBeVisible()
})
