<template>
  <section class="page issuance-page" data-testid="issuance-page">
    <header class="page-head">
      <div>
        <h2>签发证据</h2>
        <p class="page-desc">
          审核报告的离线签发凭证：每条风险判断携带原文位置、评估版本与确认意见；
          凭结果标识回到风险评估版本链，可核对每个判断为何被本轮签发引用。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="issuance-create" type="button" :disabled="busy === 'create'" @click="createAndSeal">
          {{ busy === 'create' ? '打包签发中…' : '生成并签发证据' }}
        </button>
        <button class="btn" data-testid="issuance-download" type="button" :disabled="!current || current.status !== 'sealed' || busy === 'download'" @click="download">
          {{ busy === 'download' ? '下载中…' : '下载证据文件' }}
        </button>
        <button class="btn" data-testid="issuance-verify" type="button" :disabled="!current || current.status !== 'sealed' || busy === 'verify'" @click="runVerify">
          逐条核对依据
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="issuance-error">{{ errorMessage }}</p>
    <p v-else-if="infoMessage" class="info-text" data-testid="issuance-info">{{ infoMessage }}</p>

    <!-- 场景合同与三类风险 -->
    <article class="panel" v-if="scenario">
      <div class="panel-head">
        <h3>核验场景合同</h3>
        <span class="muted">{{ scenario.场景 }}</span>
      </div>
      <dl class="contract-grid">
        <template v-for="(value, key) in scenario.合同" :key="key">
          <dt>{{ key }}</dt>
          <dd>{{ value }}</dd>
        </template>
      </dl>
      <div class="eval-chips">
        <button
          v-for="item in scenario.评估图谱"
          :key="item.评估编号"
          type="button"
          class="eval-chip"
          :class="`grade-${gradeClass(item.当前等级)}`"
          :data-testid="`eval-chip-${item.评估编号}`"
          @click="loadTrace(item.评估编号)"
        >
          <strong>{{ item.评估编号 }}</strong>
          <span>{{ item.条款 }}</span>
          <em>{{ item.当前等级 }}<template v-if="item.当前置信 !== null"> · 置信 {{ item.当前置信 }}</template></em>
        </button>
      </div>
      <p class="muted small">点击评估卡片可在下方查看版本链与重跑谱系。</p>
    </article>

    <!-- 当前签发单 -->
    <article class="panel" v-if="current" data-testid="issuance-current">
      <div class="panel-head">
        <h3>本次签发范围</h3>
        <span class="status-badge" :class="`status-${current.status}`" data-testid="issuance-status">{{ statusText(current.status) }}</span>
      </div>
      <div class="id-row">
        <div class="id-block">
          <span class="id-label">结果标识（证据文件上的领取凭证）</span>
          <code data-testid="result-id">{{ current.result_id }}</code>
          <button class="link small" type="button" @click="copyText(current.result_id)">复制</button>
        </div>
        <div class="id-block">
          <span class="id-label">签发标识 / 轮次</span>
          <code>{{ current.issuance_id }} · 第 {{ current.seq }} 轮</code>
          <button class="link small" type="button" @click="copyText(current.issuance_id)">复制</button>
        </div>
        <div class="id-block grow">
          <span class="id-label">证据文件 SHA-256</span>
          <code class="hash" :title="current.artifact_sha256 ?? ''">{{ current.artifact_sha256 ?? '—' }}</code>
        </div>
      </div>
      <div class="progress-line">
        <span>打包检查点：{{ current.packed_entry_count }} 条证据 / {{ current.pending_count }} 条重算待决 · 步骤 {{ current.packed_steps.length }}/{{ current.total_steps }}</span>
        <span class="muted">引用评估编号：{{ current.referenced_eval_nos.join('、') }}</span>
      </div>
      <div v-if="current.evidence_document" class="scope-cats">
        <span v-for="(count, cat) in current.evidence_document.签发范围.分类计数" :key="cat" class="cat-tag" :class="`grade-${gradeClass(String(cat))}`">
          {{ cat }} × {{ count }}
        </span>
      </div>

      <!-- 证据条目表 -->
      <div class="table-scroll" v-if="entries.length">
        <table class="data-table evidence-table">
          <thead>
            <tr>
              <th>采用标识</th>
              <th>类别</th>
              <th>评估编号 / 版本</th>
              <th>等级</th>
              <th>置信程度</th>
              <th>确认意见</th>
              <th>原文位置</th>
              <th>依据标识 / 采用原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="entry in entries" :key="entry.采用标识" :data-testid="`evidence-row-${entry.采用标识}`">
              <td><code>{{ entry.采用标识 }}</code></td>
              <td><span class="cat-tag" :class="`grade-${gradeClass(entry.记录类别)}`">{{ entry.记录类别 }}</span></td>
              <td>
                <div>{{ entry.评估编号 }}</div>
                <div class="muted small">{{ entry.评估版本 }} · {{ entry.评估版本标识 }}</div>
              </td>
              <td><strong :class="`grade-text-${gradeClass(entry.风险等级)}`">{{ entry.风险等级 }}</strong></td>
              <td>{{ entry.置信程度 ?? '—' }}</td>
              <td class="opinion-cell" :title="entry.确认意见 ?? ''">{{ entry.确认意见 || '—（无复核意见，采用模型依据）' }}</td>
              <td class="loc-cell">
                <div>{{ entry.原文位置.文档编号 }} {{ entry.原文位置.条款编号 }} {{ entry.原文位置.页码 }}</div>
                <div class="muted small">第 {{ entry.原文位置.段落序号 }} 段<template v-if="entry.原文位置.字符区间"> · 字符 {{ entry.原文位置.字符区间[0] }}–{{ entry.原文位置.字符区间[1] }}</template></div>
                <div v-if="!entry.原文位置.原文可核对" class="error-text small">{{ entry.原文位置.缺失说明 }}</div>
                <div v-else class="quote" :title="entry.原文位置.原文摘录 ?? ''">“{{ entry.原文位置.原文摘录 }}”</div>
              </td>
              <td class="reason-cell">
                <div><code>{{ entry.依据标识 }}</code><span v-if="entry.复核编号" class="muted small"> · {{ entry.复核编号 }}</span></div>
                <div class="muted small">{{ entry.采用原因 }}</div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 重算待决 -->
      <div v-if="pendingRecords.length" class="pending-box" data-testid="pending-recompute">
        <h4>未纳入本轮签发（迟到补件重算中）</h4>
        <div v-for="p in pendingRecords" :key="p.处置标识" class="pending-item">
          <code>{{ p.评估编号 }}</code>
          <span class="cat-tag grade-unknown">{{ p.记录类别 }}</span>
          <span>{{ p.原因 }}</span>
          <span class="muted small">补件来源：{{ p.迟到补件来源 }}（{{ p.补件文档编号 }}）</span>
        </div>
      </div>
    </article>

    <!-- 核对结果 -->
    <article class="panel" v-if="verifyReport" data-testid="verify-report">
      <div class="panel-head">
        <h3>依据核对结果</h3>
        <span class="status-badge" :class="verifyReport.ok ? 'status-sealed' : 'status-interrupted'">
          {{ verifyReport.ok ? '全部一致' : '存在问题' }}
        </span>
      </div>
      <p :class="verifyReport.ok ? 'ok-text' : 'error-text'">{{ verifyReport.核对结论 }}</p>
      <p class="muted small">
        结果标识 {{ verifyReport.result_id }} · 全文 SHA-256 {{ verifyReport.content_sha256?.slice(0, 24) }}…
        · 哈希校验 {{ verifyReport.hash_checks['下载件全文哈希一致'] && verifyReport.hash_checks['正文哈希一致'] ? '通过' : '失败' }}
      </p>
      <div class="verify-items">
        <div v-for="item in verifyReport.条目核对" :key="item.采用标识" class="verify-item" :data-testid="`verify-item-${item.采用标识}`">
          <div class="verify-title">
            <span :class="item.consistent ? 'ok-text' : 'error-text'">{{ item.consistent ? '✅' : '❌' }}</span>
            <code>{{ item.采用标识 }}</code>
            <span class="muted small">{{ item.评估编号 }} · {{ item.依据标识 }}</span>
            <span class="basis-unity" :class="item['同一份有效依据'] ? 'ok-text' : 'error-text'">
              等级/置信/意见同源：{{ item['同一份有效依据'] ? '是' : '否' }}
            </span>
          </div>
          <ul class="check-list">
            <li v-for="(passed, name) in item.核对项" :key="name" :class="passed ? 'ok-text' : 'error-text'">
              {{ passed ? '✓' : '✗' }} {{ name }}
            </li>
          </ul>
          <p v-if="item.问题.length" class="error-text small">问题：{{ item.问题.join('；') }}</p>
        </div>
      </div>
      <div class="review-unity" v-if="verifyReport.复核依据同一性['等级/置信/意见同源']">
        复核同一性确认：<code>{{ verifyReport.复核依据同一性.采用标识 }}</code> 文件所列等级、置信程度与确认意见
        同属依据 <code>{{ verifyReport.复核依据同一性.依据标识 }}</code>。
      </div>
    </article>

    <!-- 风险版本追溯 -->
    <article class="panel" data-testid="risk-trace-panel">
      <div class="panel-head">
        <h3>回到风险评估：版本链与重跑谱系</h3>
        <div class="trace-actions">
          <select v-model="traceEval" data-testid="trace-eval-select">
            <option v-for="item in scenario?.评估图谱 ?? []" :key="item.评估编号" :value="item.评估编号">
              {{ item.评估编号 }}（{{ item.当前等级 }}）
            </option>
          </select>
          <button class="btn" type="button" :disabled="busy === 'trace'" @click="loadTrace(traceEval)">查询版本</button>
          <button class="btn primary" data-testid="rerun-classification" type="button" :disabled="busy === 'rerun'" @click="rerun">
            {{ busy === 'rerun' ? '重跑中…' : '重跑分类（追加新版本）' }}
          </button>
          <button class="btn" data-testid="add-late-judgment" type="button" :disabled="busy === 'late'" @click="addLate">
            登记迟到补件判断
          </button>
        </div>
      </div>
      <div v-if="trace" class="trace-body" data-testid="trace--body">
        <p class="muted small">
          当前结论：<strong :class="`grade-text-${gradeClass(trace.当前结论.等级)}`">{{ trace.当前结论.等级 }}</strong>
          （置信 {{ trace.当前结论.置信程度 ?? '—' }}）· 版本 {{ trace.当前结论.版本标识 }} · 依据 {{ trace.当前结论.依据标识 }}
        </p>
        <p class="muted small" v-if="trace.被签发引用.length">被签发引用：{{ trace.被签发引用.join('、') }}</p>
        <div class="version-cards">
          <div
            v-for="v in trace.版本链"
            :key="v.version_id"
            class="version-card"
            :class="{ current: v['是否当前版本'] }"
            :data-testid="`version-${v.version_id}`"
          >
            <div class="version-head">
              <code>{{ v.version_id }}</code>
              <span class="cat-tag" :class="`grade-${gradeClass(v.grade)}`">{{ v.grade }}</span>
              <span v-if="v['是否当前版本']" class="current-flag">当前</span>
            </div>
            <dl class="version-meta">
              <dt>版本</dt><dd>{{ v.version }}（seq {{ v.seq }}）</dd>
              <dt>置信程度</dt><dd>{{ v.confidence ?? '—' }}</dd>
              <dt>模型版本</dt><dd>{{ v.model_version ?? '—' }}</dd>
              <dt>依据标识</dt><dd><code>{{ v.basis_id }}</code></dd>
              <dt>来源</dt><dd>{{ v.source_id ?? '—' }}<span v-if="v.review_no"> · 复核 {{ v.review_no }}</span></dd>
              <dt>谱系</dt>
              <dd>
                上一版：<code>{{ v['上一版本标识'] ?? '无（首版）' }}</code><br />
                下一版：<code>{{ v['下一版本标识'] ?? '无（当前最新）' }}</code>
              </dd>
              <dt>说明</dt><dd>{{ v.change_note ?? v.reason ?? '—' }}</dd>
              <dt>时间</dt><dd>{{ v.created_at }}</dd>
            </dl>
            <blockquote v-if="v.opinion" class="version-opinion">确认意见：{{ v.opinion }}</blockquote>
          </div>
        </div>
      </div>
      <p v-else class="muted">选择评估编号后查询其追加式版本链；旧签发证据冻结的历史版本可在此原样定位。</p>
    </article>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  addLateJudgment,
  createIssuance,
  downloadEvidenceFile,
  getRiskTrace,
  getScenario,
  packIssuance,
  rerunRiskClassification,
  verifyIssuance,
  type EvidenceEntry,
  type IssuanceView,
  type PendingRecord,
  type RiskTrace,
  type ScenarioOverview,
  type VerifyReport,
} from '@/api/issuance'

const CONTRACT_NO = 'HT-2026-S11-001'

const scenario = ref<ScenarioOverview | null>(null)
const current = ref<IssuanceView | null>(null)
const verifyReport = ref<VerifyReport | null>(null)
const trace = ref<RiskTrace | null>(null)
const traceEval = ref('RISK-S11-HIGH')
const busy = ref('')
const errorMessage = ref('')
const infoMessage = ref('')

const entries = ref<EvidenceEntry[]>([])
const pendingRecords = ref<PendingRecord[]>([])

function errorOf(error: unknown): string {
  return error instanceof Error ? error.message : '操作失败'
}

function gradeClass(grade: string): string {
  if (grade.includes('高')) return 'high'
  if (grade.includes('中')) return 'medium'
  if (grade.includes('低')) return 'low'
  if (grade.includes('未知')) return 'unknown'
  if (grade.includes('缺')) return 'missing'
  if (grade.includes('复核降级')) return 'downgrade'
  if (grade.includes('重算')) return 'recompute'
  return 'other'
}

function statusText(status: string): string {
  return { sealed: '已封存签发', interrupted: '打包中断（可续包）', packing: '打包中' }[status] ?? status
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    infoMessage.value = `已复制：${text}`
  } catch {
    infoMessage.value = `请手工复制：${text}`
  }
}

async function loadScenario() {
  try {
    scenario.value = await getScenario()
    // 默认展示高风险评估的版本链，与端到端核对脚本的重跑演示一致。
    await loadTrace('RISK-S11-HIGH')
  } catch (error) {
    errorMessage.value = errorOf(error)
  }
}

function syncEntries(view: IssuanceView) {
  entries.value = view.evidence_document?.证据条目 ?? []
  pendingRecords.value = view.evidence_document?.重算中记录 ?? []
}

async function createAndSeal() {
  busy.value = 'create'
  errorMessage.value = ''
  infoMessage.value = ''
  verifyReport.value = null
  try {
    let view = await createIssuance({ contract_no: CONTRACT_NO })
    if (view.status !== 'sealed') {
      infoMessage.value = `打包在检查点处中断（${view.packed_entry_count} 条已落盘），正在续包…`
      view = await packIssuance(view.issuance_id)
    }
    current.value = view
    syncEntries(view)
    infoMessage.value = `签发完成：结果标识 ${view.result_id}，证据文件已封存并可重复领取。`
  } catch (error) {
    errorMessage.value = errorOf(error)
  } finally {
    busy.value = ''
  }
}

async function download() {
  if (!current.value) return
  busy.value = 'download'
  errorMessage.value = ''
  try {
    await downloadEvidenceFile(current.value)
    infoMessage.value = `已下载签发证据文件：签发证据-${current.value.result_id}.json`
  } catch (error) {
    errorMessage.value = errorOf(error)
  } finally {
    busy.value = ''
  }
}

async function runVerify() {
  if (!current.value) return
  busy.value = 'verify'
  errorMessage.value = ''
  try {
    verifyReport.value = await verifyIssuance(current.value.issuance_id)
  } catch (error) {
    errorMessage.value = errorOf(error)
  } finally {
    busy.value = ''
  }
}

async function loadTrace(evalNo: string) {
  traceEval.value = evalNo
  busy.value = 'trace'
  errorMessage.value = ''
  try {
    trace.value = await getRiskTrace(evalNo)
  } catch (error) {
    errorMessage.value = errorOf(error)
  } finally {
    busy.value = ''
  }
}

async function rerun() {
  busy.value = 'rerun'
  errorMessage.value = ''
  try {
    trace.value = await rerunRiskClassification(traceEval.value)
    infoMessage.value = `已追加新版本，旧版本结论与旧签发证据保持不变。`
  } catch (error) {
    errorMessage.value = errorOf(error)
  } finally {
    busy.value = ''
  }
}

async function addLate() {
  busy.value = 'late'
  errorMessage.value = ''
  try {
    const result = await addLateJudgment(CONTRACT_NO, { eval_no: 'RISK-S11-RECOMP' })
    trace.value = result.trace
    traceEval.value = 'RISK-S11-RECOMP'
    infoMessage.value = result.created
      ? `迟到补件判断已登记为独立来源版本 ${result.judgment.version_id}（来源 ${result.judgment.source_id}）。`
      : result.message ?? '该判断已存在。'
  } catch (error) {
    errorMessage.value = errorOf(error)
  } finally {
    busy.value = ''
  }
}

onMounted(loadScenario)
</script>

<style scoped>
.issuance-page { display: flex; flex-direction: column; gap: 16px; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 18px; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
.panel-head h3 { margin: 0; font-size: 17px; }
.muted { color: var(--muted); }
.small { font-size: 12px; }
.info-text { color: #175849; background: #e6f2ec; border: 1px solid #b9d8c8; border-radius: 8px; padding: 8px 12px; font-size: 13px; }
.ok-text { color: #157f4b; }
.contract-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 6px 18px; margin: 0 0 12px; }
.contract-grid dt { font-size: 12px; color: var(--muted); }
.contract-grid dd { margin: 0 0 6px; font-size: 13px; }
.eval-chips { display: flex; flex-wrap: wrap; gap: 10px; margin: 10px 0; }
.eval-chip { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; border: 1px solid var(--border); background: #fafdfb; border-radius: 10px; padding: 10px 12px; cursor: pointer; min-width: 170px; text-align: left; }
.eval-chip:hover { border-color: var(--brand); }
.eval-chip strong { font-size: 13px; }
.eval-chip span { font-size: 12px; color: var(--muted); }
.eval-chip em { font-style: normal; font-size: 12px; font-weight: 700; }
.id-row { display: flex; gap: 18px; flex-wrap: wrap; align-items: flex-start; }
.id-block { display: flex; flex-direction: column; gap: 4px; min-width: 220px; }
.id-block.grow { flex: 1; min-width: 260px; }
.id-label { font-size: 12px; color: var(--muted); }
.id-block code { font-size: 13px; word-break: break-all; background: #f1f5f2; padding: 4px 8px; border-radius: 6px; }
.id-block code.hash { font-size: 11px; }
.progress-line { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; font-size: 12px; margin: 12px 0 8px; color: #344e40; }
.scope-cats { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.cat-tag { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; border: 1px solid transparent; white-space: nowrap; }
.grade-high { background: #fdecea; color: #b42318; border-color: #f3b4ad; }
.grade-medium, .grade-downgrade { background: #fff4e5; color: #b54708; border-color: #f5d0a9; }
.grade-low { background: #e8f5ec; color: #157f4b; border-color: #b9d8c8; }
.grade-unknown, .grade-recompute { background: #eef2ff; color: #3538cd; border-color: #c7d2fe; }
.grade-missing { background: #f1f3f5; color: #475467; border-color: #d0d5dd; }
.grade-other { background: #f1f5f2; color: #344e40; }
.grade-text-high { color: #b42318; }
.grade-text-medium, .grade-text-downgrade { color: #b54708; }
.grade-text-low { color: #157f4b; }
.grade-text-unknown, .grade-text-recompute { color: #3538cd; }
.grade-text-missing { color: #475467; }
.status-badge { padding: 3px 12px; border-radius: 999px; font-size: 12px; font-weight: 700; }
.status-sealed { background: #e8f5ec; color: #157f4b; }
.status-interrupted { background: #fff4e5; color: #b54708; }
.status-packing { background: #eef2ff; color: #3538cd; }
.evidence-table { font-size: 12px; }
.evidence-table td { vertical-align: top; }
.opinion-cell { max-width: 260px; color: #344054; line-height: 1.5; }
.loc-cell { max-width: 240px; }
.quote { margin-top: 4px; font-size: 11px; color: #50665e; line-height: 1.5; border-left: 3px solid #cfdbd5; padding-left: 8px; max-height: 72px; overflow: auto; }
.reason-cell { max-width: 320px; line-height: 1.5; }
.pending-box { margin-top: 14px; border: 1px dashed #c7d2fe; background: #f8faff; border-radius: 10px; padding: 12px; }
.pending-box h4 { margin: 0 0 8px; font-size: 14px; color: #3538cd; }
.pending-item { display: flex; flex-wrap: wrap; gap: 8px; align-items: baseline; font-size: 13px; padding: 6px 0; border-bottom: 1px solid #e6eaf6; }
.pending-item:last-child { border-bottom: none; }
.verify-items { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
.verify-item { border: 1px solid var(--border); border-radius: 10px; padding: 12px; background: #fafdfb; }
.verify-title { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 13px; margin-bottom: 8px; }
.basis-unity { margin-left: auto; font-size: 12px; font-weight: 700; }
.check-list { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 4px 12px; font-size: 12px; }
.review-unity { margin-top: 12px; padding: 10px 12px; background: #e6f2ec; border-radius: 8px; font-size: 13px; color: #175849; }
.trace-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.trace-actions select { min-height: 40px; border: 1px solid #9eafa4; border-radius: 6px; padding: 6px 10px; font: inherit; }
.version-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; margin-top: 12px; }
.version-card { border: 1px solid var(--border); border-radius: 10px; padding: 12px; background: #fafdfb; }
.version-card.current { border-color: var(--brand); box-shadow: 0 0 0 2px rgb(23 88 73 / 12%); }
.version-head { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; }
.current-flag { margin-left: auto; font-size: 11px; font-weight: 700; color: #fff; background: var(--brand); border-radius: 999px; padding: 2px 8px; }
.version-meta { display: grid; grid-template-columns: 72px 1fr; gap: 4px 8px; margin: 0; font-size: 12px; }
.version-meta dt { color: var(--muted); }
.version-meta dd { margin: 0; word-break: break-word; }
.version-opinion { margin: 8px 0 0; padding: 8px 10px; background: #fff4e5; border-left: 3px solid #f5d0a9; border-radius: 4px; font-size: 12px; line-height: 1.6; }
</style>
