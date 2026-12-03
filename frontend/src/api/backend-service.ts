import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, RoutingDecision } from '@/data/types'

export { moduleMeta }

export type EntryDetail = EntryRow & {
  分流判定?: RoutingDecision
  分流凭据?: EntryRow | null
  预测记录?: EntryRow | null
  当前判定?: RoutingDecision
  重新核算?: Record<string, unknown>
  凭据核对?: string
  曲线解析?: Record<string, unknown>
  门槛数值?: number | null
  配套状态?: string
  生效校准曲线?: string
  生效门槛?: string
}

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function getEntryDetail(key: string, id: number): Promise<EntryDetail> {
  const response = await request(`/api/${key}/${id}`)
  if (!response.ok) throw new Error('业务详情读取失败')
  return await response.json()
}

export async function updateEntry(
  key: string,
  id: number,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function lookupCredential(credentialId: string): Promise<EntryDetail> {
  const response = await request(`/api/routing/lookup/${encodeURIComponent(credentialId)}`)
  if (response.status === 404) throw new Error(`未找到分流凭据 ${credentialId}`)
  if (!response.ok) throw new Error('分流凭据读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
