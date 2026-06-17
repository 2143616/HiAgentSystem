<template>
  <div
    class="wrap"
    v-loading="loading"
    element-loading-text="缺陷推荐生成中..."
    element-loading-background="rgba(255,255,255,0.6)"
  >
    <el-card shadow="never">
      <el-form :inline="true" @submit.prevent="run">
        <el-form-item label="文件路径">
          <el-input
            v-model="filePath"
            placeholder="请输入要解析的文件路径"
            clearable
            style="width: min(560px, 90vw)"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" :disabled="!filePath.trim()" @click="run">
            缺陷推荐
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <div v-for="(block, i) in blocks" :key="i" class="block">
      <h3 class="sub">{{ block.query_text }}</h3>
      <el-table v-if="block.results?.length" :data="block.results" border stripe style="width: 100%">
        <el-table-column
          v-for="col in columnsFor(block.results)"
          :key="col"
          :prop="col"
          :label="col"
          :width="
            col === 'rank' ? 60 : col === 'score' ? 70 : col === 'collection_name' ? 140 : undefined
          "
          :min-width="col === 'rank' || col === 'score' || col === 'collection_name' ? undefined : 96"
          :align="col === 'rank' || col === 'score' ? 'center' : undefined"
          header-align="center"
          show-overflow-tooltip
        >
          <template #default="{ row }">
            {{ col === 'score' ? scoreDecimal3(row[col]) : cellText(row[col]) }}
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-else description="无推荐结果" />
    </div>
  </div>
</template>

<script lang="ts" setup>
import { ref } from 'vue'
import { ElMessage } from 'element-plus'

type ResultRow = Record<string, unknown>

const API = 'http://38.62.87.88:8000/api/agent/defect_recommendation'
const PREFERRED = ['rank', 'text', 'score', 'collection_name']

const filePath = ref('/root/TestAgent/HiAgentSystem/files/xlsx/defect_recommendation/ZY-001_项目-测试点部分导出.xlsx')
const loading = ref(false)
const blocks = ref<{ query_text: string; results: ResultRow[] }[]>([])

function columnsFor(rows: ResultRow[]): string[] {
  const s = new Set<string>()
  for (const r of rows) Object.keys(r).forEach((k) => s.add(k))
  const all = [...s]
  const head = PREFERRED.filter((c) => s.has(c))
  const tail = all.filter((c) => !PREFERRED.includes(c)).sort()
  return [...head, ...tail]
}

function cellText(v: unknown): string {
  if (v === null || v === undefined) return ''
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function scoreDecimal3(v: unknown): string {
  const n = typeof v === 'number' ? v : Number(v)
  if (!Number.isFinite(n)) return cellText(v)
  return n.toFixed(3)
}

async function run() {
  const p = filePath.value.trim()
  if (!p || loading.value) return
  loading.value = true
  blocks.value = []
  try {
    const res = await fetch(API, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ file_path: p }),
    })
    if (!res.ok) {
      const t = await res.text()
      throw new Error(t || `HTTP ${res.status}`)
    }
    const data = (await res.json()) as { query_text: string; results: ResultRow[] }[]
    blocks.value = Array.isArray(data) ? data : []
    ElMessage.success('完成')
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '请求失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.wrap {
  padding: 16px;
  box-sizing: border-box;
}
.block {
  margin-top: 20px;
}
.sub {
  margin: 0 0 10px;
  font-size: 15px;
  font-weight: 600;
  color: #303133;
  line-height: 1.4;
  word-break: break-all;
}
</style>
