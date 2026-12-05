/** 签发证据（离线核验）相关接口封装。 */
import { request } from './client'

export interface EvidenceLocation {
  来源标识?: string
  文档编号?: string
  文档名称?: string
  存档位置?: string | null
  条款ID?: string
  条款编号?: string
  条款标题?: string
  页码?: string
  段落序号?: number
  原文可核对?: boolean
  字符区间?: [number, number] | null
  原文摘录?: string | null
  缺失说明?: string
  [key: string]: unknown
}

export interface EvidenceEntry {
  采用标识: string
  条目序号?: number
  处置类型: string
  记录类别: string
  评估编号: string
  评估版本: string
  评估版本标识: string
  评估版本状态: string
  依据状态说明?: string
  模型版本?: string
  原文位置: EvidenceLocation
  风险等级: string
  置信程度: number | null
  确认意见: string | null
  复核编号?: string | null
  依据标识: string
  来源标识?: string
  来源名称?: string | null
  判定依据说明?: string
  采用原因: string
  追溯入口: string
}

export interface PendingRecord {
  处置标识: string
  记录类别: string
  评估编号: string
  已有版本?: string
  重算目标版本?: string
  迟到补件来源?: string
  补件文档编号?: string
  补件文档名称?: string
  处置: string
  原因: string
}

export interface EvidenceDocument {
  文件类型: string
  规范版本: string
  结果标识: string
  签发标识: string
  签发轮次: number
  签发时间: string
  签发主体: string
  用途声明: string
  合同: Record<string, string>
  签发范围: {
    范围标识: string
    依据截止时间: string
    证据条目数: number
    采用标识清单: string[]
    分类计数: Record<string, number>
    未知风险记录标识: string[]
    缺原文记录标识: string[]
    未纳入本轮签发: PendingRecord[]
  }
  证据条目: EvidenceEntry[]
  未知风险记录: EvidenceEntry[]
  缺失原文记录: EvidenceEntry[]
  重算中记录: PendingRecord[]
  来源清单: Array<{ 来源标识: string; 来源类型: string; 文档编号?: string; 文档名称?: string }>
  完整性?: { 哈希算法: string; 哈希范围: string; 正文哈希: string }
}

export interface IssuanceEvent {
  id?: number
  issuance_id?: string
  event: string
  detail_json?: string
  detail?: Record<string, unknown>
  created_at: string
}

export interface IssuanceView {
  issuance_id: string
  result_id: string
  contract_no: string
  seq: number
  status: 'packing' | 'interrupted' | 'sealed' | string
  packed_steps: string[]
  packed_entry_count: number
  pending_count: number
  total_steps: number
  adoption_ids: Array<string | null>
  referenced_eval_nos: string[]
  artifact_sha256: string | null
  body_sha256: string | null
  idempotency_key?: string | null
  created_at?: string
  updated_at?: string
  sealed_at?: string
  evidence_url: string
  result_url: string
  verify_url: string
  events: IssuanceEvent[]
  evidence_document: EvidenceDocument | null
}

export interface ItemCheck {
  采用标识: string
  记录类别: string
  评估编号: string
  评估版本标识: string
  依据标识: string
  等级: string
  置信程度: number | null
  确认意见: string | null
  同一份有效依据: boolean
  核对项: Record<string, boolean>
  consistent: boolean
  问题: string[]
}

export interface VerifyReport {
  ok: boolean
  核对结论: string
  issuance_id: string
  result_id: string
  content_sha256: string
  hash_checks: Record<string, boolean>
  分类覆盖: Record<string, number>
  覆盖检查: Record<string, boolean>
  条目核对: ItemCheck[]
  复核依据同一性: {
    采用标识: string
    依据标识: string
    '等级/置信/意见同源': boolean
  }
}

export interface VersionRecord {
  version_id: string
  eval_no: string
  version: string
  seq: number
  model_version?: string
  grade: string
  confidence: number | null
  basis_id: string
  source_id?: string
  review_no?: string | null
  opinion?: string
  status: string
  parent_version_id?: string | null
  change_note?: string
  reason?: string
  created_at: string
  上一版本标识?: string | null
  下一版本标识?: string | null
  是否当前版本?: boolean
}

export interface RiskTrace {
  评估编号: string
  当前结论: {
    版本标识: string
    版本: string
    等级: string
    置信程度: number | null
    依据标识: string
    模型版本?: string
    状态: string
  }
  版本链: VersionRecord[]
  被签发引用: string[]
  通用评估接口: string
}

export interface ScenarioOverview {
  场景: string
  合同: Record<string, string>
  来源文档: Array<Record<string, string>>
  打包顺序: Array<{ 步骤: string; 类型: string; 采用标识?: string; 评估编号?: string; 记录类别?: string }>
  评估图谱: Array<{
    评估编号: string
    条款编号: string
    条款: string
    原文可核对: boolean
    当前版本: string
    当前等级: string
    当前置信: number | null
    版本状态: string
    版本数: number
  }>
  已有签发: IssuanceView[]
}

async function parseJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      detail = body.detail || body.message || detail
    } catch {
      /* 忽略非 JSON 错误体 */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export function getScenario(): Promise<ScenarioOverview> {
  return request('/api/issuance/scenario').then(parseJson<ScenarioOverview>)
}

export function createIssuance(payload: {
  contract_no?: string
  simulate_interrupt_after?: number
  idempotency_key?: string
} = {}): Promise<IssuanceView> {
  return request('/api/issuance', { method: 'POST', body: JSON.stringify(payload) }).then(
    parseJson<IssuanceView>,
  )
}

export function packIssuance(issuanceId: string): Promise<IssuanceView> {
  return request(`/api/issuance/${issuanceId}/pack`, {
    method: 'POST',
    body: JSON.stringify({}),
  }).then(parseJson<IssuanceView>)
}

export function verifyIssuance(issuanceId: string): Promise<VerifyReport> {
  return request(`/api/issuance/${issuanceId}/verify`, {
    method: 'POST',
    body: JSON.stringify({}),
  }).then(parseJson<VerifyReport>)
}

export function getRiskTrace(evalNo: string): Promise<RiskTrace> {
  return request(`/api/issuance/risk-evaluations/${encodeURIComponent(evalNo)}`).then(
    parseJson<RiskTrace>,
  )
}

export function rerunRiskClassification(
  evalNo: string,
  payload: Record<string, unknown> = {},
): Promise<RiskTrace> {
  return request(`/api/issuance/risk-evaluations/${encodeURIComponent(evalNo)}/rerun`, {
    method: 'POST',
    body: JSON.stringify(payload),
  }).then(parseJson<RiskTrace>)
}

export interface LateJudgmentResult {
  created: boolean
  message?: string
  judgment: VersionRecord
  source?: Record<string, unknown>
  trace: RiskTrace
}

export function addLateJudgment(
  contractNo: string,
  payload: { eval_no?: string } = {},
): Promise<LateJudgmentResult> {
  return request(
    `/api/issuance/contracts/${encodeURIComponent(contractNo)}/late-judgments`,
    { method: 'POST', body: JSON.stringify(payload) },
  ).then((response) => parseJson<LateJudgmentResult>(response))
}

export async function downloadEvidenceFile(view: IssuanceView): Promise<void> {
  const response = await request(view.evidence_url)
  if (!response.ok) throw new Error(`证据文件下载失败（HTTP ${response.status}）`)
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `签发证据-${view.result_id}.json`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}
