import { describe, expect, it } from 'vitest'
import type { SnowindPage } from '@/models/snowind'
import { getNextSelectedPageIds } from '../selection'

const page = (
  id: string,
  parent: string | null = null,
  selectable = true,
): SnowindPage => ({
  page_id: id,
  page_name: id,
  parent_id: parent,
  space_id: 'space-1',
  type: 'page',
  has_children: false,
  selectable,
  is_bound: false,
})

describe('getNextSelectedPageIds', () => {
  const pagesById = new Map(
    [page('root'), page('child', 'root'), page('grand', 'child')].map((item) => [
      item.page_id,
      item,
    ]),
  )

  it('selects ancestors when selecting a child', () => {
    const next = getNextSelectedPageIds('grand', true, new Set(), pagesById)
    expect([...next].sort()).toEqual(['child', 'grand', 'root'])
  })

  it('does not select children when selecting a parent', () => {
    const next = getNextSelectedPageIds('root', true, new Set(), pagesById)
    expect([...next]).toEqual(['root'])
  })

  it('deselects descendants when deselecting a parent', () => {
    const current = new Set(['root', 'child', 'grand'])
    const next = getNextSelectedPageIds('root', false, current, pagesById)
    expect([...next]).toEqual([])
  })
})
