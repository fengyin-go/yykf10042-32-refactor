<template>
  <section class="page" data-module="handover">
    <header class="page-head">
      <div>
        <h2>交接接班工作台</h2>
        <p class="page-desc">
          核对航次实际经过的路线航段，签认交接并留存当时航次；航次更正后重新核对覆盖，
          值班员按路线提交接班，码头现场签收独立留档并支持补登。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="refresh-all" @click="reloadAll">刷新全部</button>
      </div>
    </header>

    <!-- 1. 覆盖核对 -->
    <h3 class="section-title">一、航次覆盖核对</h3>
    <form class="filter-bar" @submit.prevent="loadCoverage">
      <label class="filter-item">
        <span>路线名称（多个用逗号分隔，留空查全部）</span>
        <input v-model="coverageForm.routes" data-testid="coverage-routes" placeholder="R4,R5" />
      </label>
      <label class="filter-item">
        <span>船舶轨迹筛选（字段=值，多个用逗号分隔）</span>
        <input v-model="coverageForm.filters" data-testid="coverage-filters" placeholder="负责人=赵六" />
      </label>
      <button class="btn primary" data-testid="coverage-query" type="submit">核对覆盖</button>
    </form>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>路线</th><th>包含航段</th><th>命中航次</th><th>已覆盖航段</th>
          <th>未覆盖航段</th><th>现在能否接班</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in coverage" :key="item.路线id" :data-testid="`coverage-${item.路线名称}`">
          <td>{{ item.路线名称 }}</td>
          <td>{{ item.包含航段.join('、') }}</td>
          <td>
            <span v-for="v in item.命中航次" :key="v.航次id" class="voyage-chip">
              {{ v.船舶名称 }}（{{ v.命中航段.join('、') }}）
            </span>
            <span v-if="!item.命中航次.length" class="empty-state">无符合筛选条件的航次</span>
          </td>
          <td>{{ item.已覆盖航段.join('、') || '—' }}</td>
          <td>{{ item.未覆盖航段.join('、') || '—' }}</td>
          <td>
            <strong :class="item.可接班 ? 'ok-text' : 'error-text'">
              {{ item.可接班 ? '可接班' : '需重新核对' }}
            </strong>
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 2. 交接签认与旧清单 -->
    <h3 class="section-title">二、交接签认（留存当时航次）</h3>
    <form class="filter-bar" @submit.prevent="submitHandover">
      <label class="filter-item"><span>交班人</span>
        <input v-model="handoverForm.交班人" data-testid="handover-from" required />
      </label>
      <label class="filter-item"><span>接班人</span>
        <input v-model="handoverForm.接班人" data-testid="handover-to" />
      </label>
      <label class="filter-item"><span>路线（逗号分隔）</span>
        <input v-model="handoverForm.routes" data-testid="handover-routes" placeholder="R4,R5" required />
      </label>
      <label class="filter-item"><span>航次筛选（字段=值）</span>
        <input v-model="handoverForm.filters" data-testid="handover-filters" placeholder="负责人=赵六" />
      </label>
      <button class="btn primary" data-testid="handover-submit" type="submit">签认交接</button>
    </form>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr><th>交接编号</th><th>交班人</th><th>接班人</th><th>签认时间</th><th>覆盖路线</th><th>快照状态</th><th>旧清单</th></tr>
      </thead>
      <tbody>
        <tr v-for="h in handovers" :key="h.交接编号" :data-testid="`handover-${h.交接编号}`">
          <td>{{ h.交接编号 }}</td>
          <td>{{ h.交班人 }}</td>
          <td>{{ h.接班人 || '—' }}</td>
          <td>{{ h.签认时间 }}</td>
          <td>{{ h.路线.map((r) => r.路线名称).join('、') }}</td>
          <td>
            <span :class="h.快照是否过期 ? 'error-text' : 'ok-text'">
              {{ h.快照是否过期 ? '已过期（范围已更正）' : '与当前范围一致' }}
            </span>
          </td>
          <td class="row-actions">
            <button class="link" type="button" @click="downloadReissue('vessel', h.交接编号)">重发航次清单</button>
            <button class="link" type="button" @click="downloadReissue('route', h.交接编号)">重发路线清单</button>
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 3. 航次/航段更正 -->
    <h3 class="section-title">三、航次 / 航段更正</h3>
    <form class="filter-bar" @submit.prevent="submitCorrection">
      <label class="filter-item"><span>模块</span>
        <select v-model="correctionForm.模块" data-testid="correct-module">
          <option value="vessel">船舶轨迹 vessel</option>
          <option value="route">巡检路线 route</option>
        </select>
      </label>
      <label class="filter-item"><span>记录 id</span>
        <input v-model="correctionForm.id" data-testid="correct-id" required />
      </label>
      <label class="filter-item"><span>更正内容（字段=值，多个逗号分隔）</span>
        <input v-model="correctionForm.changes" data-testid="correct-changes" placeholder="途经航段=S3" required />
      </label>
      <button class="btn primary" data-testid="correct-submit" type="submit">提交更正</button>
    </form>
    <p v-if="correctionResult" class="result-text" data-testid="correct-result">
      受影响路线 id：{{ correctionResult.受影响路线.join('、') || '无' }}；
      过期交接：{{ correctionResult.过期交接编号.join('、') || '无' }}
    </p>

    <!-- 4. 路线状态与接班 -->
    <h3 class="section-title">四、路线接班办理</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr><th>路线</th><th>待重新核对</th><th>有效办理人</th><th>办理依据</th><th>现场签收编号</th><th>当前命中航次</th><th>未覆盖航段</th><th>可接班</th></tr>
      </thead>
      <tbody>
        <tr v-for="s in routeStates" :key="s.路线id" :data-testid="`state-${s.路线名称}`">
          <td>{{ s.路线名称 }}</td>
          <td><span :class="s.待重新核对 ? 'error-text' : 'ok-text'">{{ s.待重新核对 ? '是' : '否' }}</span></td>
          <td>{{ s.办理人 || '—' }}</td>
          <td>{{ s.办理依据 || '—' }}</td>
          <td>{{ s.现场签收编号 || '—' }}</td>
          <td>{{ s.当前命中航次数 }}</td>
          <td>{{ s.未覆盖航段.join('、') || '—' }}</td>
          <td><span :class="s.可接班 ? 'ok-text' : 'error-text'">{{ s.可接班 ? '可接班' : '不可' }}</span></td>
        </tr>
      </tbody>
    </table></div>
    <form class="filter-bar" @submit.prevent="submitTakeover">
      <label class="filter-item"><span>接班人</span>
        <input v-model="takeoverForm.接班人" data-testid="takeover-who" required />
      </label>
      <label class="filter-item"><span>接班路线（逗号分隔）</span>
        <input v-model="takeoverForm.routes" data-testid="takeover-routes" placeholder="R5" required />
      </label>
      <button class="btn primary" data-testid="takeover-submit" type="submit">提交接班</button>
    </form>
    <ul v-if="takeoverResults.length" class="result-list" data-testid="takeover-results">
      <li v-for="(r, idx) in takeoverResults" :key="idx" :class="r.ok ? 'ok-text' : 'error-text'">
        {{ r.路线名称 || r.路线 }}：{{ r.message }}
      </li>
    </ul>

    <!-- 5. 码头现场签收与补登 -->
    <h3 class="section-title">五、码头现场签收（独立留档）</h3>
    <form class="filter-bar" @submit.prevent="submitFieldSign">
      <label class="filter-item"><span>签收人</span>
        <input v-model="receiptForm.签收人" data-testid="receipt-who" required />
      </label>
      <label class="filter-item"><span>路线</span>
        <input v-model="receiptForm.路线" data-testid="receipt-route" required />
      </label>
      <label class="filter-item"><span>签收编号（留空自动生成）</span>
        <input v-model="receiptForm.签收编号" data-testid="receipt-no" />
      </label>
      <button class="btn primary" data-testid="receipt-submit" type="submit">现场签收</button>
    </form>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr><th>签收编号</th><th>路线</th><th>签收人</th><th>签收时间</th><th>值守</th><th>签收时覆盖</th><th>补登</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in receipts" :key="r.签收编号" :data-testid="`receipt-${r.签收编号}`">
          <td>{{ r.签收编号 }}</td>
          <td>{{ r.路线名称 }}</td>
          <td>{{ r.签收人 }}</td>
          <td>{{ r.签收时间 }}</td>
          <td>{{ r.值守已开始 ? '已开始' : '—' }}</td>
          <td>{{ r.签收时覆盖.map((v) => v.船舶名称).join('、') || '—' }}</td>
          <td>
            <button class="link" type="button" @click="submitBackfill(r.签收编号)">按此签收补登</button>
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 6. 清单暂扣/放行 -->
    <h3 class="section-title">六、清单暂扣 / 放行</h3>
    <form class="filter-bar" @submit.prevent="submitHold">
      <label class="filter-item"><span>模块 key</span>
        <input v-model="holdForm.模块" data-testid="hold-module" placeholder="vessel" required />
      </label>
      <label class="filter-item"><span>暂扣原因</span>
        <input v-model="holdForm.原因" data-testid="hold-reason" />
      </label>
      <button class="btn primary" data-testid="hold-submit" type="submit">暂扣清单</button>
      <button class="btn" type="button" data-testid="release-submit" @click="submitRelease">放行清单</button>
    </form>
    <p class="result-text" data-testid="hold-list">
      当前暂扣：{{ holds.length ? holds.map((h) => h.模块).join('、') : '无' }}
    </p>

    <footer class="page-foot">
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
      <span v-else>交接记录、现场签收与暂扣状态均独立留档，重发旧清单只引用签认当时快照。</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  backfillReceipt,
  checklistHolds,
  correctRecord,
  createHandover,
  fieldSign,
  holdChecklist,
  listHandovers,
  listReceipts,
  reissueChecklist,
  releaseChecklist,
  routeCoverage,
  routeStatus,
  takeover,
} from '@/api/handover'
import type { CoverageItem, FieldReceipt, HandoverRecord, RouteState } from '@/api/handover'

const coverage = ref<CoverageItem[]>([])
const handovers = ref<HandoverRecord[]>([])
const routeStates = ref<RouteState[]>([])
const receipts = ref<FieldReceipt[]>([])
const holds = ref<Record<string, unknown>[]>([])
const errorMessage = ref('')

const coverageForm = ref({ routes: '', filters: '' })
const handoverForm = ref({ 交班人: '', 接班人: '', routes: '', filters: '' })
const correctionForm = ref({ 模块: 'vessel' as 'vessel' | 'route', id: '', changes: '' })
const correctionResult = ref<{ 受影响路线: number[]; 过期交接编号: string[] } | null>(null)
const takeoverForm = ref({ 接班人: '', routes: '' })
const takeoverResults = ref<Record<string, unknown>[]>([])
const receiptForm = ref({ 签收人: '', 路线: '', 签收编号: '' })
const holdForm = ref({ 模块: 'vessel', 原因: '' })

function splitList(text: string): string[] {
  return text.split(/[,，、]/).map((s) => s.trim()).filter(Boolean)
}

function parsePairs(text: string): Record<string, string> {
  const out: Record<string, string> = {}
  text.split(/[,，]/).map((s) => s.trim()).filter(Boolean).forEach((pair) => {
    const idx = pair.indexOf('=')
    if (idx > 0) out[pair.slice(0, idx).trim()] = pair.slice(idx + 1).trim()
  })
  return out
}

async function loadCoverage() {
  errorMessage.value = ''
  try {
    const result = await routeCoverage(splitList(coverageForm.value.routes), parsePairs(coverageForm.value.filters))
    coverage.value = result.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '覆盖核对失败'
  }
}

async function submitHandover() {
  errorMessage.value = ''
  try {
    await createHandover({
      交班人: handoverForm.value.交班人,
      接班人: handoverForm.value.接班人 || undefined,
      路线: splitList(handoverForm.value.routes),
      航次筛选: parsePairs(handoverForm.value.filters),
    })
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '交接签认失败'
  }
}

async function submitCorrection() {
  errorMessage.value = ''
  try {
    correctionResult.value = await correctRecord({
      模块: correctionForm.value.模块,
      id: Number(correctionForm.value.id),
      changes: parsePairs(correctionForm.value.changes),
    })
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正失败'
  }
}

async function submitTakeover() {
  errorMessage.value = ''
  try {
    const result = await takeover(takeoverForm.value.接班人, splitList(takeoverForm.value.routes))
    takeoverResults.value = result.办理结果
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '接班失败'
  }
}

async function submitFieldSign() {
  errorMessage.value = ''
  try {
    await fieldSign({
      签收人: receiptForm.value.签收人,
      路线: receiptForm.value.路线,
      签收编号: receiptForm.value.签收编号 || undefined,
    })
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '现场签收失败'
  }
}

async function submitBackfill(receiptNo: string) {
  errorMessage.value = ''
  try {
    await backfillReceipt(receiptNo)
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补登失败'
  }
}

async function submitHold() {
  errorMessage.value = ''
  try {
    await holdChecklist(holdForm.value.模块, holdForm.value.原因 || undefined)
    await reloadHolds()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '暂扣失败'
  }
}

async function submitRelease() {
  errorMessage.value = ''
  try {
    await releaseChecklist(holdForm.value.模块)
    await reloadHolds()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '放行失败'
  }
}

async function downloadReissue(module: 'vessel' | 'route', handoverNo: string) {
  errorMessage.value = ''
  try {
    const result = await reissueChecklist(module, handoverNo)
    const blob = new Blob([result.csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `${module}-${handoverNo}.csv`
    document.body.appendChild(anchor)
    anchor.click()
    document.body.removeChild(anchor)
    URL.revokeObjectURL(url)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '旧清单重发失败'
  }
}

async function reloadHolds() {
  holds.value = (await checklistHolds()).items
}

async function reloadAll() {
  errorMessage.value = ''
  const results = await Promise.allSettled([
    listHandovers(),
    routeStatus(),
    listReceipts(),
    checklistHolds(),
  ])
  handovers.value = results[0].status === 'fulfilled' ? results[0].value.items : []
  routeStates.value = results[1].status === 'fulfilled' ? results[1].value.items : []
  receipts.value = results[2].status === 'fulfilled' ? results[2].value.items : []
  holds.value = results[3].status === 'fulfilled' ? results[3].value.items : []
  const failed = results.find((r) => r.status === 'rejected')
  if (failed && failed.status === 'rejected') {
    errorMessage.value = failed.reason instanceof Error ? failed.reason.message : '部分数据读取失败'
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.section-title { margin: 20px 0 8px; font-size: 15px; }
.voyage-chip { display: inline-block; background: #eef2ff; border-radius: 4px; padding: 1px 6px; margin: 1px 4px 1px 0; font-size: 12px; }
.ok-text { color: #15803d; }
.error-text { color: #b42318; }
.result-text { font-size: 13px; background: #fff; border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; }
.result-list { font-size: 13px; padding-left: 18px; }
.table-scroll { overflow-x: auto; }
</style>
