'use client'

import type { SnowindPage, SnowindPageType, SnowindSpace } from '@/models/snowind'
import { Button } from '@langgenius/dify-ui/button'
import { Checkbox } from '@langgenius/dify-ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@langgenius/dify-ui/dialog'
import { useQuery } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { get } from '@/service/base'
import { getNextSelectedPageIds } from './selection'

type SnowindImportDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  credentialId: string
  datasetId?: string
  mode: 'create' | 'append'
  onConfirm: (pages: SnowindPage[]) => void
}

export default function SnowindImportDialog({
  open,
  onOpenChange,
  credentialId,
  datasetId,
  mode,
  onConfirm,
}: SnowindImportDialogProps) {
  const { t } = useTranslation(['datasetCreation', 'datasetDocuments', 'common'])
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [previewPage, setPreviewPage] = useState<SnowindPage | null>(null)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())

  const pagesQuery = useQuery({
    queryKey: ['snowind', 'pre-import', 'pages', credentialId, datasetId ?? null],
    queryFn: () => {
      const query = new URLSearchParams({ credential_id: credentialId })
      if (datasetId) query.set('dataset_id', datasetId)
      return get<{
        snowind_info: Array<{
          space_id: string
          space_name: string
          pages: Array<{
            page_id: string
            page_name: string
            parent_id: string | null
            space_id: string
            type: SnowindPageType
            has_children: boolean
            selectable: boolean
            is_bound: boolean
            updated_at: number | null
          }>
        }>
      }>(`/snowind/pre-import/pages?${query.toString()}`)
    },
    enabled: open && !!credentialId,
  })

  const spaces = useMemo<SnowindSpace[]>(() => {
    return (pagesQuery.data?.snowind_info ?? []).map((space) => ({
      space_id: space.space_id,
      space_name: space.space_name,
      pages: space.pages.map((page) => ({
        page_id: page.page_id,
        page_name: page.page_name,
        parent_id: page.parent_id,
        space_id: page.space_id,
        type: page.type as SnowindPageType,
        has_children: page.has_children,
        selectable: page.selectable,
        is_bound: page.is_bound,
        updated_at: page.updated_at,
      })),
    }))
  }, [pagesQuery.data])

  const pagesById = useMemo(() => {
    const map = new Map<string, SnowindPage>()
    for (const space of spaces) {
      for (const page of space.pages) map.set(page.page_id, page)
    }
    return map
  }, [spaces])

  useEffect(() => {
    if (!open) return
    const bound = new Set<string>()
    const roots = new Set<string>()
    for (const space of spaces) {
      roots.add(`space:${space.space_id}`)
      for (const page of space.pages) {
        if (page.is_bound) bound.add(page.page_id)
      }
    }
    setSelectedIds(bound)
    setExpanded(roots)
    setPreviewPage(null)
  }, [open, spaces])

  const previewQuery = useQuery({
    queryKey: ['snowind', 'pages', 'preview', previewPage?.page_id, previewPage?.type, credentialId],
    queryFn: () => {
      const query = new URLSearchParams({
        credential_id: credentialId,
        page_type: previewPage!.type,
      })
      return get<{
        content: string
        page_type: string
        title: string
        file_name?: string | null
        mime_type?: string | null
        file_size?: number | null
      }>(`/snowind/pages/${previewPage!.page_id}/preview?${query.toString()}`)
    },
    enabled: open && !!previewPage && !!credentialId,
  })

  const handleToggle = useCallback(
    (page: SnowindPage, checked: boolean) => {
      if (!page.selectable || page.is_bound) return
      setSelectedIds((current) => getNextSelectedPageIds(page.page_id, checked, current, pagesById))
    },
    [pagesById],
  )

  const handleConfirm = useCallback(() => {
    const pages = [...selectedIds]
      .map((id) => pagesById.get(id))
      .filter((page): page is SnowindPage => !!page && !page.is_bound)
    onConfirm(pages)
    onOpenChange(false)
  }, [onConfirm, onOpenChange, pagesById, selectedIds])

  const selectedCount = useMemo(() => {
    let count = 0
    for (const id of selectedIds) {
      const page = pagesById.get(id)
      if (page && !page.is_bound) count += 1
    }
    return count
  }, [pagesById, selectedIds])

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[85vh] w-[960px] max-w-[95vw] flex-col gap-0 overflow-hidden p-0">
        <DialogHeader className="border-b border-divider-subtle px-6 py-4">
          <DialogTitle>
            {mode === 'create'
              ? t(($) => $['stepOne.snowindImportTitle'], { ns: 'datasetCreation' })
              : t(($) => $['list.appendSnowind'], { ns: 'datasetDocuments' })}
          </DialogTitle>
          <DialogDescription>
            {t(($) => $['stepOne.snowindImportTip'], { ns: 'datasetCreation' })}
          </DialogDescription>
        </DialogHeader>
        <div className="grid min-h-0 flex-1 grid-cols-2 gap-0 overflow-hidden">
          <div className="min-h-0 overflow-y-auto border-r border-divider-subtle p-4">
            {pagesQuery.isFetching && (
              <div className="system-sm-regular text-text-tertiary">
                {t(($) => $.loading, { ns: 'common' })}
              </div>
            )}
            {!pagesQuery.isFetching && spaces.length === 0 && (
              <div className="system-sm-regular text-text-tertiary">
                {t(($) => $['stepOne.snowindEmpty'], { ns: 'datasetCreation' })}
              </div>
            )}
            {spaces.map((space) => {
              const spaceKey = `space:${space.space_id}`
              const isExpanded = expanded.has(spaceKey)
              const rootPages = space.pages.filter((page) => !page.parent_id)
              return (
                <div key={space.space_id} className="mb-3">
                  <button
                    type="button"
                    className="system-sm-semibold mb-1 flex w-full items-center gap-1 text-left text-text-secondary"
                    onClick={() => {
                      setExpanded((current) => {
                        const next = new Set(current)
                        if (next.has(spaceKey)) next.delete(spaceKey)
                        else next.add(spaceKey)
                        return next
                      })
                    }}
                  >
                    <span>{isExpanded ? '▾' : '▸'}</span>
                    <span>{space.space_name}</span>
                  </button>
                  {isExpanded &&
                    rootPages.map((page) => (
                      <TreeNode
                        key={page.page_id}
                        page={page}
                        pages={space.pages}
                        depth={0}
                        selectedIds={selectedIds}
                        expanded={expanded}
                        onToggleExpand={(id) => {
                          setExpanded((current) => {
                            const next = new Set(current)
                            if (next.has(id)) next.delete(id)
                            else next.add(id)
                            return next
                          })
                        }}
                        onToggle={handleToggle}
                        onPreview={setPreviewPage}
                        activePreviewId={previewPage?.page_id}
                      />
                    ))}
                </div>
              )
            })}
          </div>
          <div className="min-h-0 overflow-y-auto p-4">
            {!previewPage && (
              <div className="system-sm-regular text-text-tertiary">
                {t(($) => $['stepOne.pagePreview'], { ns: 'datasetCreation' })}
              </div>
            )}
            {previewPage && (
              <div className="space-y-2">
                <div className="system-md-semibold text-text-secondary">{previewPage.page_name}</div>
                <pre className="system-xs-regular whitespace-pre-wrap break-words text-text-tertiary">
                  {previewQuery.data?.content ??
                    (previewQuery.isFetching
                      ? t(($) => $.loading, { ns: 'common' })
                      : t(($) => $['stepOne.snowindPreviewFailed'], { ns: 'datasetCreation' }))}
                </pre>
              </div>
            )}
          </div>
        </div>
        <DialogFooter className="border-t border-divider-subtle px-6 py-4">
          <Button
            variant="secondary"
            onClick={() => {
              void pagesQuery.refetch()
            }}
          >
            {t(($) => $['stepOne.snowindRefresh'], { ns: 'datasetCreation' })}
          </Button>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            {t(($) => $['stepOne.snowindClose'], { ns: 'datasetCreation' })}
          </Button>
          {mode === 'create' ? (
            <Button variant="primary" disabled={selectedCount === 0} onClick={handleConfirm}>
              {t(($) => $['stepOne.snowindCreateDataset'], { ns: 'datasetCreation' })}
            </Button>
          ) : (
            <Button variant="primary" disabled={selectedCount === 0} onClick={handleConfirm}>
              {t(($) => $['list.appendSnowindConfirm'], { ns: 'datasetDocuments' })}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

type TreeNodeProps = {
  page: SnowindPage
  pages: SnowindPage[]
  depth: number
  selectedIds: Set<string>
  expanded: Set<string>
  onToggleExpand: (id: string) => void
  onToggle: (page: SnowindPage, checked: boolean) => void
  onPreview: (page: SnowindPage) => void
  activePreviewId?: string
}

function TreeNode({
  page,
  pages,
  depth,
  selectedIds,
  expanded,
  onToggleExpand,
  onToggle,
  onPreview,
  activePreviewId,
}: TreeNodeProps) {
  const children = pages.filter((item) => item.parent_id === page.page_id)
  const isExpanded = expanded.has(page.page_id)
  const disabled = !page.selectable || page.is_bound

  return (
    <div>
      <div
        className={`flex items-center gap-2 rounded-md px-1 py-1 ${
          activePreviewId === page.page_id ? 'bg-state-base-hover' : ''
        }`}
        style={{ paddingLeft: `${depth * 16 + 4}px` }}
      >
        {children.length > 0 ? (
          <button
            type="button"
            className="system-xs-regular w-4 text-text-tertiary"
            onClick={() => onToggleExpand(page.page_id)}
          >
            {isExpanded ? '▾' : '▸'}
          </button>
        ) : (
          <span className="w-4" />
        )}
        <Checkbox
          checked={selectedIds.has(page.page_id) || page.is_bound}
          disabled={disabled}
          onCheckedChange={(value) => onToggle(page, value === true)}
        />
        <button
          type="button"
          className="system-sm-regular truncate text-left text-text-secondary"
          onClick={() => onPreview(page)}
        >
          {page.page_name}
          <span className="ml-2 text-text-tertiary">({page.type})</span>
        </button>
      </div>
      {isExpanded &&
        children.map((child) => (
          <TreeNode
            key={child.page_id}
            page={child}
            pages={pages}
            depth={depth + 1}
            selectedIds={selectedIds}
            expanded={expanded}
            onToggleExpand={onToggleExpand}
            onToggle={onToggle}
            onPreview={onPreview}
            activePreviewId={activePreviewId}
          />
        ))}
    </div>
  )
}
