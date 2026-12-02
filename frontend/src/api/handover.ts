import { request } from './client'

/** 交接接班领域接口：覆盖核对、签认、更正、接班、现场签收、暂扣与旧清单重发。 */

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  const payload = await response.json()
  if (!response.ok) throw new Error(payload?.detail ?? '操作失败')
  return payload as T
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    throw new Error(payload?.detail ?? '数据读取失败')
  }
  return (await response.json()) as T
}

export type CoverageVoyage = {
  航次id: number
  船舶名称: string
  登记编号: string
  轨迹时间: string
  途经航段: string
  命中航段: string[]
}

export type CoverageItem = {
  路线id: number
  路线名称: string
  包含航段: string[]
  命中航次: CoverageVoyage[]
  命中航次数: number
  已覆盖航段: string[]
  未覆盖航段: string[]
  全部覆盖: boolean
  可接班: boolean
}

export type RouteState = {
  路线id: number
  路线名称: string
  待重新核对: boolean
  办理人: string | null
  办理依据: string | null
  现场签收编号: string | null
  当前命中航次数: number
  可接班: boolean
  未覆盖航段: string[]
}

export type FieldReceipt = {
  签收编号: string
  路线id: number
  路线名称: string
  签收人: string
  签收时间: string
  状态: string
  值守已开始: boolean
  签收时覆盖: CoverageVoyage[]
  签收时航段: string[]
}

export type HandoverRecord = {
  交接编号: string
  交班人: string
  接班人: string | null
  签认时间: string
  航次筛选: Record<string, string>
  路线: { 路线id: number; 路线名称: string; 命中航次: CoverageVoyage[]; 可接班: boolean }[]
  快照是否过期: boolean
  状态: string
}

export function routeCoverage(routes: string[], vesselFilters: Record<string, string> = {}) {
  const params = new URLSearchParams()
  routes.forEach((name) => params.append('路线', name))
  Object.entries(vesselFilters).forEach(([key, value]) => {
    if (value.trim()) params.set(key, value.trim())
  })
  return getJson<{ items: CoverageItem[] }>(`/api/route-coverage?${params.toString()}`)
}

export function createHandover(body: {
  交班人: string
  接班人?: string
  路线: string[]
  航次筛选?: Record<string, string>
}) {
  return postJson<HandoverRecord>('/api/handovers', body)
}

export function listHandovers() {
  return getJson<{ items: HandoverRecord[] }>('/api/handovers')
}

export function correctRecord(body: {
  模块: 'vessel' | 'route'
  id: number
  changes: Record<string, string>
}) {
  return postJson<{ 已更正: Record<string, unknown>; 受影响路线: number[]; 过期交接编号: string[] }>(
    '/api/records/correct',
    body,
  )
}

export function routeStatus() {
  return getJson<{ items: RouteState[] }>('/api/route-status')
}

export function takeover(接班人: string, 路线: string[]) {
  return postJson<{ ok: boolean; 办理结果: Record<string, unknown>[] }>('/api/route-takeover', {
    接班人,
    路线,
  })
}

export function fieldSign(body: { 签收人: string; 路线: string; 签收编号?: string }) {
  return postJson<FieldReceipt>('/api/field-receipts', body)
}

export function listReceipts() {
  return getJson<{ items: FieldReceipt[] }>('/api/field-receipts')
}

export function backfillReceipt(签收编号: string, 补登人?: string) {
  return postJson<Record<string, unknown>>('/api/field-receipts/backfill', { 签收编号, 补登人 })
}

export function holdChecklist(模块: string, 原因?: string) {
  return postJson<Record<string, unknown>>('/api/checklist/hold', { 模块, 原因 })
}

export function releaseChecklist(模块: string) {
  return postJson<Record<string, unknown>>('/api/checklist/release', { 模块 })
}

export function checklistHolds() {
  return getJson<{ items: Record<string, unknown>[] }>('/api/checklist/holds')
}

export function reissueChecklist(module: 'vessel' | 'route', handoverNo: string) {
  const params = new URLSearchParams({ module, handover_no: handoverNo })
  return getJson<{ 模块: string; 交接编号: string; 列名: string[]; csv: string; 快照是否过期: boolean; 行数: number }>(
    `/api/checklist/reissue?${params.toString()}`,
  )
}
