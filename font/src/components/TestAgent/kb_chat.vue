<template>
  <div class="chat-page" v-loading="loading" :element-loading-text="loadingText" element-loading-background="rgba(255,255,255,0.6)">
    <div class="title">功能引导搜索</div>
    
    <!-- 顶部控制区：深度思考 + 模式切换 -->
    <div class="controls">
      <el-tooltip :content="thinkingTooltip" placement="top" effect="dark" :show-after="150">
        <el-button
          class="toggle-btn"
          :class="formData.enable_thinking ? 'active' : 'inactive'"
          @click="toggleThinking"
        >
          <el-icon style="margin-right: 6px;"><MagicStick /></el-icon>
          深度思考
        </el-button>
      </el-tooltip>

      <div class="mode-group">
        <el-button
          class="mode-btn"
          :class="!formData.use_rag ? 'active' : 'inactive'"
          @click="setMode(false)"
        >普通对话</el-button>
        <el-button
          class="mode-btn"
          :class="formData.use_rag ? 'active' : 'inactive'"
          @click="setMode(true)"
        >知识问答</el-button>
      </div>
    </div>
    
    <div class="chat-form">
      <el-form label-width="120px" class="form-container">
        <el-form-item label="对话ID" required>
          <el-input
            v-model="formData.dialog_id"
            placeholder="请输入对话ID"
            clearable
          />
        </el-form-item>
        
        <el-form-item label="用户问题" required>
          <el-input
            v-model="formData.query"
            type="textarea"
            :rows="3"
            placeholder="请输入您的问题，例如：AI 生成测试点"
            clearable
          />
        </el-form-item>
        
        <el-form-item v-if="formData.use_rag" label="知识库名称" required>
          <el-input
            v-model="formData.kb_name"
            placeholder="固定值：yc_guidebook"
          />
        </el-form-item>
        
        <el-form-item v-if="formData.use_rag" label="返回条数" required>
          <el-input-number
            v-model="formData.top_k"
            :min="1"
            :max="10"
            placeholder="返回的数据条数"
          />
        </el-form-item>
        
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="handleSearch">开始搜索</el-button>
          <el-button @click="clearResult">清空结果</el-button>
        </el-form-item>
      </el-form>
    </div>

    <!-- 结构化结果展示 -->
    <div v-if="hasResult" class="result-section">
      <el-card class="result-card" shadow="never">
        <div class="result-header">
          <span class="result-title">搜索结果</span>
        </div>
        <div class="kv-row">
          <span class="kv-label">问题总结</span>
          <div class="kv-value">
            <span class="chip-outline pre-wrap">{{ summaryText }}</span>
          </div>
        </div>
        <div class="kv-row">
          <span class="kv-label">模块</span>
          <div class="kv-value">
            <span class="chip-outline">{{ moduleText }}</span>
          </div>
        </div>
        <div class="kv-row">
          <span class="kv-label">路由</span>
          <div class="kv-value">
            <span class="chip-outline">{{ routeText }}</span>
          </div>
        </div>
        <div class="kv-row">
          <span class="kv-label">模型回答</span>
          <div class="kv-value">
            <div class="answer-box pre-wrap">
              <template v-for="(seg, idx) in contentSegments" :key="idx">
                <span v-if="seg.type === 'text'">{{ seg.text }}</span>
                <el-tag v-else size="small" effect="plain" type="primary" class="think-chip">深度思考</el-tag>
              </template>
            </div>
          </div>
        </div>

        <div class="kv-row" v-if="docsRows.length">
          <span class="kv-label">检索文档</span>
          <div class="kv-value" style="width:100%;">
            <el-table :data="docsRows" stripe class="doc-table">
              <el-table-column prop="index" label="序号" width="70" align="center" />
              <el-table-column prop="collection" label="集合" width="180" />
              <el-table-column prop="similarity" label="相似度" width="120" />
              <el-table-column prop="text" label="文本" min-width="400">
                <template #default="{ row }">
                  <div class="content-cell">{{ row.text }}</div>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script lang="ts" setup>
import { ref, computed } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { MagicStick } from '@element-plus/icons-vue'
import { API_CONFIG } from '../../api/config'

const loading = ref(false)
const loadingText = ref('搜索中...')
const resultData = ref<any[]>([])
const summaryText = ref<string>('')
const moduleText = ref<string>('')
const routeText = ref<string>('')
const contentText = ref<string>('')
const docsRows = ref<Array<{index: number, collection: string, similarity: string, text: string}>>([])
const contentSegments = ref<Array<{ type: 'text' | 'think' , text?: string }>>([])

const formData = ref({
  query: 'AI生成测试点',
  dialog_id: 'd0',
  use_rag: true,
  enable_thinking: true,
  kb_name: 'yc_guidebook',
  top_k: 3
})

function toggleThinking() {
  formData.value.enable_thinking = !formData.value.enable_thinking
}

function setMode(useRag: boolean) {
  formData.value.use_rag = useRag
}

function mapDocs(list: any[]): Array<{index: number, collection: string, similarity: string, text: string}> {
  if (!Array.isArray(list)) return []
  return list.map((item: any, idx: number) => {
    if (typeof item === 'string') {
      const collectionMatch = item.match(/集合[:：]\s*([^\s|｜\]]+)/)
      const similarityMatch = item.match(/相似度[:：]\s*([0-9.]+)/)
      let text = item
      const lastNewline = item.lastIndexOf('\n')
      if (lastNewline !== -1) {
        text = item.slice(lastNewline + 1).trim()
      }
      return {
        index: idx + 1,
        collection: collectionMatch?.[1] || '',
        similarity: similarityMatch?.[1] || '',
        text
      }
    }
    if (typeof item === 'object' && item) {
      return {
        index: idx + 1,
        collection: item.collection || item.kb_name || '',
        similarity: (item.similarity ?? '').toString(),
        text: item.text || item.content || JSON.stringify(item)
      }
    }
    return { index: idx + 1, collection: '', similarity: '', text: String(item) }
  })
}

const hasResult = computed(() => {
  return !!summaryText.value || !!moduleText.value || !!routeText.value || !!contentText.value || docsRows.value.length > 0
})

const thinkingTooltip = computed(() => formData.value.enable_thinking ? '当前模型：deepseek' : '当前模型：qwen')

function buildContentSegments(input: string) {
  const segments: Array<{ type: 'text' | 'think', text?: string }> = []
  if (!input) return segments
  const regex = /<think>[\s\S]*?<\/think>/gi
  let lastIndex = 0
  let match
  while ((match = regex.exec(input)) !== null) {
    if (match.index > lastIndex) {
      segments.push({ type: 'text', text: input.slice(lastIndex, match.index) })
    }
    segments.push({ type: 'think' })
    lastIndex = regex.lastIndex
  }
  if (lastIndex < input.length) {
    segments.push({ type: 'text', text: input.slice(lastIndex) })
  }
  return segments
}

async function handleSearch() {
  if (!formData.value.query.trim()) {
    ElMessage.warning('请输入用户问题')
    return
  }
  if (formData.value.use_rag) {
    if (!formData.value.kb_name?.trim()) {
      ElMessage.warning('请输入知识库名称')
      return
    }
    if (!formData.value.top_k || formData.value.top_k <= 0) {
      ElMessage.warning('返回条数需大于 0')
      return
    }
  }
  
  try {
    loading.value = true
    loadingText.value = formData.value.enable_thinking ? 'deepseek深度思考模式' : '普通模式'
    
    const payload = formData.value.use_rag
      ? {
          query: formData.value.query,
          dialog_id: formData.value.dialog_id,
          kb_name: formData.value.kb_name,
          top_k: formData.value.top_k,
          use_rag: true,
          enable_thinking: formData.value.enable_thinking
        }
      : {
          query: formData.value.query,
          dialog_id: formData.value.dialog_id,
          use_rag: false,
          enable_thinking: formData.value.enable_thinking
        }
    
    const response = await axios.post(
      API_CONFIG.KB_CHAT,
      payload,
      { 
        headers: { 'Content-Type': 'application/json' }
      }
    )
    
    const data = response.data
    
    // 调试：打印响应数据
    console.log('完整response对象:', response)
    console.log('response.data类型:', typeof response.data)
    console.log('response.data是否为字符串:', typeof response.data === 'string')
    console.log('API响应数据:', data)
    console.log('响应code:', data.code)
    console.log('响应message:', data.message)
    
    // 如果data是字符串，尝试解析为JSON
    let parsedData = data
    if (typeof data === 'string') {
      try {
        parsedData = JSON.parse(data)
        console.log('解析后的数据:', parsedData)
        console.log('解析后的code:', parsedData.code)
      } catch (e) {
        console.error('JSON解析失败:', e)
      }
    }
    
    // 结构化提取：问题总结、模块、路由、回答、检索文档
    const firstChoice = (parsedData?.choices || [])[0] || {}
    const msg = firstChoice.message || {}
    summaryText.value = msg.summary || ''
    moduleText.value = msg.module || ''
    routeText.value = msg.route || ''
    contentText.value = msg.content || ''
    contentSegments.value = buildContentSegments(contentText.value)
    docsRows.value = mapDocs(parsedData?.docs || [])
    ElMessage.success('请求完成')
  } catch (e: any) {
    resultData.value = []
    summaryText.value = ''
    moduleText.value = ''
    routeText.value = ''
    contentText.value = ''
    contentSegments.value = []
    docsRows.value = []
    ElMessage.error(`请求失败：${e?.message || '未知错误'}`)
    console.error('搜索失败', e)
  } finally {
    loading.value = false
    loadingText.value = '搜索中...'
  }
}

function clearResult() {
  resultData.value = []
  summaryText.value = ''
  moduleText.value = ''
  routeText.value = ''
  contentText.value = ''
  contentSegments.value = []
  docsRows.value = []
  formData.value.query = ''
  formData.value.top_k = 3
}
</script>

<style scoped>
.chat-page {
  padding: 20px;
}

.title {
  text-align: center;
  font-size: 28px;
  margin: 12px 0 16px;
  color: var(--el-text-color-primary);
}

.controls {
  max-width: 800px;
  margin: 0 auto 12px;
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: space-between;
}

.mode-group {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

.toggle-btn,
.mode-btn {
  border: none;
  padding: 8px 14px;
  border-radius: 10px;
  cursor: pointer;
  transition: background-color .15s ease, color .15s ease, opacity .15s ease;
}

.active {
  background-color: var(--el-color-primary);
  color: #fff;
}

.inactive {
  background-color: var(--el-fill-color);
  color: var(--el-text-color-regular);
}

/* 悬停时颜色变淡效果，和 ElementPlus 按钮交互一致 */
.active:hover {
  background-color: var(--el-color-primary-light-3);
}
.inactive:hover {
  background-color: var(--el-fill-color-light);
}

.chat-form {
  max-width: 800px;
  margin: 0 auto 24px;
}

.form-container {
  background: white;
  padding: 24px;
  border-radius: 8px;
  box-shadow: 0 2px 12px 0 rgba(0, 0, 0, 0.1);
}

.result-section {
  max-width: 1200px;
  margin: 0 auto;
}

.result-card {
  border: none;
  box-sizing: border-box;
}

.result-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.result-title {
  font-weight: 600;
  font-size: 18px;
  color: var(--el-text-color-primary);
}

.result-count {
  color: var(--el-text-color-secondary);
  font-size: 14px;
}

.result-table {
  margin-top: 16px;
}

.content-cell {
  line-height: 1.6;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

.kv-row {
  display: flex;
  gap: 12px;
  margin: 8px 0;
}
.kv-label {
  width: 90px;
  color: var(--el-text-color-secondary);
  font-size: 16px;
}
.kv-value {
  flex: 1;
}
.pre-wrap {
  white-space: pre-wrap;
  word-break: break-word;
}

.answer-box {
  padding: 14px 16px;
  background: #0b1020;
  color: #e6e6e6;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 8px;
  font-size: 16px;
  line-height: 1.8;
}

.think-chip { margin: 0 2px; }

.chip-outline {
  display: inline-block;
  max-width: 100%;
  padding: 6px 10px;
  border: 1px solid var(--el-color-primary);
  border-radius: 6px;
  background: transparent;
  vertical-align: top;
  margin: 2px 0;
}

/* 响应式设计 */
@media (max-width: 768px) {
  .chat-form {
    max-width: 95%;
  }
  
  .result-section {
    max-width: 95%;
  }
  
  .form-container {
    padding: 16px;
  }
}
</style>


