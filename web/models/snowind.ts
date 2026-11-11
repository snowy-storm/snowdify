export const SnowindPageType = {
  PAGE: 'page',
  BASE: 'base',
  WORD: 'word',
  SPREADSHEET: 'spreadsheet',
  PDF: 'pdf',
} as const

export type SnowindPageType = (typeof SnowindPageType)[keyof typeof SnowindPageType]

export type SnowindPage = {
  page_id: string
  page_name: string
  parent_id: string | null
  space_id: string
  type: SnowindPageType
  has_children: boolean
  selectable: boolean
  is_bound: boolean
  updated_at?: string | null
}

export type SnowindSpace = {
  space_id: string
  space_name: string
  pages: SnowindPage[]
}
