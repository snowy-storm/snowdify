import type { SnowindPage } from '@/models/snowind'

export function getAncestorIds(pageId: string, pagesById: Map<string, SnowindPage>): string[] {
  const ancestors: string[] = []
  let current = pagesById.get(pageId)
  while (current?.parent_id) {
    ancestors.push(current.parent_id)
    current = pagesById.get(current.parent_id)
  }
  return ancestors
}

export function getDescendantIds(pageId: string, pagesById: Map<string, SnowindPage>): string[] {
  const childrenByParent = new Map<string | null, string[]>()
  for (const page of pagesById.values()) {
    const list = childrenByParent.get(page.parent_id) ?? []
    list.push(page.page_id)
    childrenByParent.set(page.parent_id, list)
  }
  const result: string[] = []
  const queue = [...(childrenByParent.get(pageId) ?? [])]
  while (queue.length > 0) {
    const id = queue.shift()!
    result.push(id)
    queue.push(...(childrenByParent.get(id) ?? []))
  }
  return result
}

/**
 * Selecting a page selects all ancestors. Selecting a parent does not select children.
 * Deselecting a page also deselects all descendants.
 */
export function getNextSelectedPageIds(
  pageId: string,
  checked: boolean,
  currentSelected: Set<string>,
  pagesById: Map<string, SnowindPage>,
): Set<string> {
  const next = new Set(currentSelected)
  if (checked) {
    next.add(pageId)
    for (const ancestorId of getAncestorIds(pageId, pagesById)) next.add(ancestorId)
    return next
  }
  next.delete(pageId)
  for (const descendantId of getDescendantIds(pageId, pagesById)) next.delete(descendantId)
  return next
}
