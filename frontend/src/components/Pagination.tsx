import { ChevronLeft, ChevronRight } from 'lucide-react'
import type { PaginationMeta } from '../types'

export function Pagination({ meta, onPage }: { meta: PaginationMeta; onPage: (page: number) => void }) {
  if (meta.total <= meta.per_page) return null
  return (
    <div className="pagination">
      <span>共 {meta.total} 条，第 {meta.page} / {Math.max(meta.pages, 1)} 页</span>
      <div className="pagination-actions">
        <button type="button" className="btn btn-sm btn-ghost" disabled={!meta.has_prev} onClick={() => onPage(meta.page - 1)}>
          <ChevronLeft size={15} /> 上一页
        </button>
        <button type="button" className="btn btn-sm btn-ghost" disabled={!meta.has_next} onClick={() => onPage(meta.page + 1)}>
          下一页 <ChevronRight size={15} />
        </button>
      </div>
    </div>
  )
}