<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button v-if="meta.key !== 'routing'" class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form v-if="meta.key !== 'routing'" class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <form v-if="meta.key === 'routing' && credentialInputVisible" class="filter-bar" @submit.prevent="lookupById">
      <label class="filter-item">
        <span>按凭据编号回查</span>
        <input v-model="credentialQuery" data-testid="credential-query" placeholder="例如 ROUT-0001" />
      </label>
      <button class="btn primary" data-testid="credential-lookup" type="submit">重新查询凭据</button>
      <button class="btn ghost" data-testid="credential-clear" type="button" @click="clearCredential">返回全部凭据</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ cellText(row[column]) }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in availableActions(row)"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="supportsDetail"
              class="link"
              type="button"
              :data-testid="`detail-${row.id}`"
              @click="openDetail(row)"
            >
              查看详情
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="meta.key === 'routing'" class="credential-actions">
      <button class="link" type="button" data-testid="open-credential-lookup" @click="credentialInputVisible = !credentialInputVisible">
        {{ credentialInputVisible ? '收起凭据回查' : '按凭据编号回查' }}
      </button>
    </div>

    <section v-if="detail" class="detail-panel" :data-testid="detailTestId">
      <header class="detail-head">
        <h3>{{ detailTitle }}</h3>
        <button class="btn ghost" type="button" data-testid="detail-close" @click="detail = null">关闭详情</button>
      </header>

      <div v-if="detail.分流判定" class="decision-block" data-testid="routing-decision">
        <div class="decision-values">
          <span>来件渠道：<strong>{{ detail.分流判定.来件渠道 }}</strong></span>
          <span>原始分：<strong>{{ showNumber(detail.分流判定.原始分) }}</strong></span>
          <span>校准分：<strong data-testid="detail-calibrated">{{ showNumber(detail.分流判定.校准分) }}</strong></span>
          <span>送入门槛：<strong data-testid="detail-threshold">{{ showNumber(detail.分流判定.送入门槛) }}</strong></span>
        </div>
        <p class="decision-result" :class="detail.分流判定.是否低于门槛 ? 'to-manual' : 'to-direct'" data-testid="detail-destination">
          校准分{{ detail.分流判定.是否低于门槛 === null ? '待判定' : detail.分流判定.是否低于门槛 ? '低于门槛，进入' : '不低于门槛，' }}{{ detail.分流判定.分流去向 }}
        </p>
        <dl class="decision-meta">
          <dt>校准规则</dt><dd>{{ detail.分流判定.校准规则 }}</dd>
          <dt>校准配置</dt><dd>{{ detail.分流判定.校准配置名称 }}（编号 {{ detail.分流判定.校准配置编号 }}）</dd>
          <dt>门槛配置</dt><dd>{{ detail.分流判定.阈值配置名称 }}（编号 {{ detail.分流判定.阈值配置编号 }}）</dd>
          <dt>配套状态</dt><dd data-testid="detail-pairing">{{ detail.分流判定.配套状态 }}</dd>
          <dt>判定说明</dt><dd>{{ detail.分流判定.判定说明 }}</dd>
        </dl>
        <p v-if="detail.分流凭据" class="decision-credential">
          本条预测的首次分流凭据：
          <button class="link" type="button" :data-testid="`open-credential-${credentialId(detail.分流凭据)}`" @click="openCredential(credentialId(detail.分流凭据))">
            {{ credentialId(detail.分流凭据) }}
          </button>
        </p>
      </div>

      <div v-if="detail.当前判定" class="decision-block" data-testid="credential-recheck">
        <h4>凭据重新核算</h4>
        <div class="decision-values">
          <span>来件渠道：<strong>{{ detail.来件渠道 }}</strong></span>
          <span>原始分：<strong>{{ showNumber(detail.原始分) }}</strong></span>
          <span>校准分：<strong>{{ showNumber(detail.校准分) }}</strong></span>
          <span>送入门槛：<strong>{{ showNumber(detail.送入门槛) }}</strong></span>
        </div>
        <p class="decision-result" data-testid="credential-verification">{{ detail.凭据核对 }}</p>
        <dl class="decision-meta">
          <dt>凭据时点去向</dt><dd>{{ detail.分流去向 }}（{{ detail.配套状态 }}）</dd>
          <dt>当前配置下</dt><dd>
            {{ detail.当前判定.分流去向 }}（{{ detail.当前判定.配套状态 }}）
            <template v-if="detail.重新核算">，校准分 {{ showNumber(detail.重新核算.校准分) }} / 门槛 {{ showNumber(detail.重新核算.送入门槛) }}</template>
          </dd>
          <dt>关联预测</dt><dd>{{ detail.预测记录 ? `${detail.预测记录.案例编号}（记录 ${detail.预测记录.id}）` : '已归档' }}</dd>
        </dl>
      </div>

      <div v-if="detail.配置类型判定" class="decision-block" data-testid="threshold-status">
        <dl class="decision-meta">
          <dt>配置类型</dt><dd>{{ detail.配置类型判定 }}</dd>
          <dt>生效校准曲线</dt><dd>{{ detail.生效校准曲线 }}</dd>
          <dt>生效门槛</dt><dd>{{ detail.生效门槛 }}（{{ showNumber(detail.门槛数值) }}）</dd>
          <dt>配套状态</dt><dd data-testid="threshold-pairing">{{ detail.配套状态 }}</dd>
        </dl>
      </div>

      <table v-if="detailFields.length" class="data-table detail-table">
        <tbody>
          <tr v-for="field in detailFields" :key="field">
            <th>{{ field }}</th>
            <td>{{ cellText(detail[field]) }}</td>
          </tr>
        </tbody>
      </table>

      <div v-if="detail.分流凭据" class="decision-block" data-testid="linked-credential">
        <h4>关联分流凭据</h4>
        <div class="decision-values">
          <span>凭据编号：<button class="link" type="button" :data-testid="`jump-credential-${credentialId(detail.分流凭据)}`" @click="openCredential(credentialId(detail.分流凭据))">{{ credentialId(detail.分流凭据) }}</button></span>
          <span>来件渠道：<strong>{{ detail.分流凭据.来件渠道 }}</strong></span>
          <span>原始分：<strong>{{ showNumber(detail.分流凭据.原始分) }}</strong></span>
          <span>校准分：<strong>{{ showNumber(detail.分流凭据.校准分) }}</strong></span>
          <span>送入门槛：<strong>{{ showNumber(detail.分流凭据.送入门槛) }}</strong></span>
          <span>去向：<strong>{{ detail.分流凭据.分流去向 }}</strong></span>
        </div>
      </div>

      <form v-if="meta.key === 'case'" class="detail-correct" data-testid="case-correct" @submit.prevent="submitCorrection">
        <label class="create-field">
          <span>更正收集渠道</span>
          <input v-model="correctionChannel" data-testid="correct-channel" placeholder="邮件 / 门户" />
        </label>
        <button class="btn primary" type="submit" data-testid="submit-correction">保存更正</button>
        <p class="hint">更正只改案例字段；已签发的分流凭据仍按首次办理渠道与数值保留。</p>
      </form>
    </section>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
      <span v-if="noticeMessage" class="notice-text" data-testid="notice">{{ noticeMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  getEntryDetail,
  listEntries,
  lookupCredential,
  moduleMeta,
  runAction as applyAction,
  updateEntry,
  type EntryDetail,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const noticeMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const detail = ref<EntryDetail | null>(null)
const correctionChannel = ref('')
const credentialQuery = ref('')
const credentialInputVisible = ref(false)
const supportsDetail = computed(() =>
  props.moduleKey === 'prediction' || props.moduleKey === 'routing' || props.moduleKey === 'threshold' || props.moduleKey === 'review' || props.moduleKey === 'case',
)
const detailTestId = computed(() => `detail-panel-${props.moduleKey}`)
const detailTitle = computed(() => {
  if (!detail.value) return ''
  if (detail.value.凭据编号) return `分流凭据 ${detail.value.凭据编号}`
  return `${meta.entity} ${detail.value.id} 详情`
})
const detailFields = computed(() => {
  if (!detail.value) return []
  return meta.fields.filter((field) => !field.startsWith('分流') && !field.startsWith('当前') && !field.startsWith('重新'))
})
const createFields = meta.fields
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function cellText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function showNumber(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  return String(value)
}

function credentialId(credential: EntryRow): string {
  return String(credential.凭据编号 ?? credential.id ?? '')
}

function availableActions(row: EntryRow): string[] {
  return meta.actions.filter((action) => String(row.status) !== '已撤回' || action === '撤回记录')
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    noticeMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    await reload()
    if (detail.value) await openDetail(row)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function openDetail(row: EntryRow) {
  errorMessage.value = ''
  try {
    detail.value = await getEntryDetail(meta.key, Number(row.id))
    if (meta.key === 'case') correctionChannel.value = String(detail.value.收集渠道 ?? '')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '详情读取失败'
  }
}

async function openCredential(credentialId: string) {
  errorMessage.value = ''
  try {
    detail.value = await lookupCredential(credentialId)
    noticeMessage.value = `已按凭据 ${credentialId} 重新查询`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '凭据读取失败'
  }
}

async function lookupById() {
  if (!credentialQuery.value.trim()) return
  await openCredential(credentialQuery.value.trim())
}

function clearCredential() {
  credentialQuery.value = ''
  noticeMessage.value = ''
  void reload()
}

async function submitCorrection() {
  if (!detail.value) return
  errorMessage.value = ''
  try {
    const result = await updateEntry('case', Number(detail.value.id), { 收集渠道: correctionChannel.value })
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    detail.value = await getEntryDetail('case', Number(detail.value.id))
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
