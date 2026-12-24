import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { expect, test, vi } from 'vitest'
import { Confirm } from './Confirm'

function Page({ act }: { act(): Promise<void> | void }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button onClick={() => setOpen(true)}>Remove</button>
      {open && <Confirm title="Remove leave.txt?" yes="Remove it" no="Keep it" onYes={act} onClose={() => setOpen(false)}>It can’t be brought back.</Confirm>}
    </>
  )
}

test('it starts on the safe choice, Escape closes it, and focus goes back', async () => {
  const act = vi.fn(), u = userEvent.setup()
  render(<Page act={act} />)
  await u.click(screen.getByRole('button', { name: 'Remove' }))
  const box = screen.getByRole('alertdialog', { name: 'Remove leave.txt?' })
  expect(box).toHaveAccessibleDescription('It can’t be brought back.')
  expect(screen.getByRole('button', { name: 'Keep it' })).toHaveFocus()
  await u.tab()
  await u.tab()
  expect(screen.getByRole('button', { name: 'Keep it' })).toHaveFocus() // focus stays inside
  await u.keyboard('{Escape}')
  expect(screen.queryByRole('alertdialog')).toBeNull()
  expect(screen.getByRole('button', { name: 'Remove' })).toHaveFocus()
  expect(act).not.toHaveBeenCalled()
})

test('saying yes acts once and closes; a failure is shown instead', async () => {
  const act = vi.fn().mockRejectedValueOnce(new Error('x')).mockResolvedValueOnce(undefined), u = userEvent.setup()
  render(<Page act={act} />)
  await u.click(screen.getByRole('button', { name: 'Remove' }))
  await u.click(screen.getByRole('button', { name: 'Remove it' }))
  expect(await screen.findByText(/went wrong on our side/)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Remove it' }))
  expect(act).toHaveBeenCalledTimes(2)
  expect(screen.queryByRole('alertdialog')).toBeNull()
})

test('Escape still works after a click on the text', async () => {
  const u = userEvent.setup()
  render(<Page act={() => {}} />)
  await u.click(screen.getByRole('button', { name: 'Remove' }))
  await u.click(screen.getByText('It can’t be brought back.'))
  await u.keyboard('{Escape}')
  expect(screen.queryByRole('alertdialog')).toBeNull()
})
