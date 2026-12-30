import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import App from './App.tsx'

test('shows the CourseMate heading', () => {
  render(<App />)
  expect(screen.getByRole('heading').textContent).toBe('CourseMate')
})
