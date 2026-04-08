<template>
  <div class="requirement-page">
    <div class="main-container">
      <!-- Left Panel -->
      <div class="panel-card">
        <div class="panel-header">
          <div class="title-row">
            <el-icon class="panel-icon"><Edit /></el-icon>
            <span class="panel-title">需求输入</span>
          </div>
          <span class="char-count">{{ requirement.length }} 字符</span>
        </div>
        <div class="panel-body">
          <textarea
            v-model="requirement"
            :disabled="isStreaming"
            class="requirement-input"
            placeholder="请输入测试需求，例如：

【电商后台管理系统测试大纲】

📋 模块需求：
1. 用户管理（登录、注册、权限控制）
2. 商品管理（上架、下架、库存管理）
3. 订单管理（查询、发货、退款）

🎯 测试类型：
- 功能测试
- 性能测试
- 安全测试

请根据以上需求生成 XMind 测试大纲。"
            spellcheck="false"
          />
        </div>
        <div class="panel-footer">
          <el-button
            type="primary"
            :loading="isStreaming"
            :disabled="!requirement.trim()"
            @click="handleExecute"
            class="generate-btn"
          >
            <el-icon v-if="!isStreaming"><Lightning /></el-icon>
            <span>{{ isStreaming ? '生成中...' : '开始生成' }}</span>
          </el-button>
          <el-button
            v-if="hasXmind"
            type="success"
            @click="handleDownload"
            :loading="downloading"
          >
            <el-icon><Download /></el-icon>
            <span>下载 XMind</span>
          </el-button>
        </div>
      </div>

      <!-- Right Panel -->
      <div class="panel-card">
        <div class="panel-header">
          <div class="title-row">
            <el-icon class="panel-icon success"><Monitor /></el-icon>
            <span class="panel-title">Agent 输出</span>
          </div>
          <div v-if="isStreaming" class="streaming-indicator">
            <span class="pulse-dot"></span>
            <span class="streaming-label">流式输出中</span>
          </div>
        </div>
        <div class="panel-body output-body">
          <div ref="outputRef" class="output-content">
            <!-- Tool Calls -->
            <div v-if="toolCalls.length > 0" class="tool-calls-section">
              <div class="tool-calls-header">
                <el-icon class="tool-icon"><Loading /></el-icon>
                <span>工具调用中</span>
              </div>
              <div v-for="(tool, index) in toolCalls" :key="index" class="tool-item">
                <span class="tool-dot"></span>
                <span class="tool-name">{{ tool }}</span>
              </div>
            </div>

            <!-- Messages: markdown rendered -->
            <div class="messages-section">
              <div
                v-for="(msg, index) in messages"
                :key="index"
                class="message-item markdown-body"
                v-html="renderMarkdown(msg)"
              />
              <!-- 流式输出中的文字 -->
              <div
                v-if="streamingText || isStreaming"
                class="message-item markdown-body"
                v-html="renderMarkdown(streamingText) + (isStreaming ? '<span class=\'cursor-inline\'>▊</span>' : '')"
              />
            </div>

            <!-- Empty State -->
            <div v-if="!messages.length && !toolCalls.length && !isStreaming && !streamingText" class="empty-state">
              <el-icon class="empty-icon"><ChatDotRound /></el-icon>
              <p class="empty-text">Agent 输出将显示在这里</p>
              <p class="empty-hint">请在左侧输入需求并点击「开始生成」</p>
            </div>

            <!-- Done State -->
            <div v-if="!isStreaming && (messages.length > 0 || streamingText)" class="done-state">
              <el-icon class="done-icon"><CircleCheckFilled /></el-icon>
              <span class="done-text">生成完成！请点击「下载 XMind」按钮保存文件。</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script lang="ts" setup>
import { ref, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import { marked } from 'marked'
import {
  Edit,
  Lightning,
  Download,
  Monitor,
  Loading,
  ChatDotRound,
  CircleCheckFilled
} from '@element-plus/icons-vue'

marked.setOptions({ breaks: true })

const requirement = ref('')
const messages = ref<string[]>([])
const streamingText = ref('')
const toolCalls = ref<string[]>([])
const isStreaming = ref(false)
const hasXmind = ref(false)
const downloading = ref(false)
const outputRef = ref<HTMLElement | null>(null)

const renderMarkdown = (text: string): string => {
  if (!text) return ''
  return marked.parse(text) as string
}

const handleExecute = async () => {
  if (!requirement.value.trim() || isStreaming.value) return

  messages.value = []
  streamingText.value = ''
  toolCalls.value = []
  isStreaming.value = true
  hasXmind.value = false

  try {
    const response = await fetch('http://localhost:8000/api/agent/execute', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ requirement: requirement.value }),
    })

    if (!response.ok) throw new Error(`HTTP error! status: ${response.status}`)

    const reader = response.body?.getReader()
    const decoder = new TextDecoder()
    if (!reader) throw new Error('No reader available')

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      const chunk = decoder.decode(value)
      const lines = chunk.split('\n\n').filter(Boolean)

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const jsonData = JSON.parse(line.slice(6))

            if (jsonData.type === 'token' || jsonData.type === 'content') {
              streamingText.value += jsonData.data
              scrollToBottom()
            } else if (jsonData.type === 'tool_call') {
              if (streamingText.value) {
                messages.value.push(streamingText.value)
                streamingText.value = ''
              }
              toolCalls.value.push(jsonData.data)
            } else if (jsonData.type === 'done') {
              if (streamingText.value) {
                messages.value.push(streamingText.value)
                streamingText.value = ''
              }
              isStreaming.value = false
              hasXmind.value = true
              ElMessage.success('生成完成！')
            } else if (jsonData.type === 'error') {
              messages.value.push(`\n⚠️ ${jsonData.data}`)
              isStreaming.value = false
            }
          } catch (e) {
            console.error('Parse error:', e)
          }
        }
      }
    }
  } catch (error) {
    console.error('Stream error:', error)
    messages.value.push('\n⚠️ 连接失败，请重试')
    isStreaming.value = false
    ElMessage.error('生成失败，请重试')
  }
}

const handleDownload = async () => {
  downloading.value = true
  try {
    const response = await fetch('http://localhost:8000/api/agent/download/latest')
    if (!response.ok) throw new Error('Download failed')

    const blob = await response.blob()
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'test_outline.xmind'
    document.body.appendChild(link)
    link.click()
    window.URL.revokeObjectURL(url)
    document.body.removeChild(link)
    ElMessage.success('下载成功')
  } catch (error) {
    console.error('Download error:', error)
    ElMessage.error('下载失败，请重试')
  } finally {
    downloading.value = false
  }
}

const scrollToBottom = () => {
  nextTick(() => {
    if (outputRef.value) {
      outputRef.value.scrollTop = outputRef.value.scrollHeight
    }
  })
}
</script>

<style scoped>
.requirement-page {
  padding: 20px;
  background: #f5f7fa;
  height: calc(100vh - 160px);
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
}

.main-container {
  flex: 1;
  display: flex;
  gap: 20px;
  align-items: stretch;
  min-height: 0;
}

/* 左右面板等宽等高 */
.panel-card {
  flex: 1;
  min-width: 0;
  background: #fff;
  border-radius: 12px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.panel-header {
  padding: 14px 20px;
  border-bottom: 1px solid #e4e7eb;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.panel-icon {
  font-size: 17px;
  color: #409eff;
}

.panel-icon.success {
  color: #67c23a;
}

.panel-title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}

.char-count {
  font-size: 12px;
  color: #909399;
}

.streaming-indicator {
  display: flex;
  align-items: center;
  gap: 6px;
}

.pulse-dot {
  width: 7px;
  height: 7px;
  background: #409eff;
  border-radius: 50%;
  animation: pulse 1.5s ease-in-out infinite;
}

.streaming-label {
  font-size: 12px;
  color: #409eff;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.35; }
}

/* Panel body 填满剩余高度 */
.panel-body {
  flex: 1;
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.requirement-input {
  flex: 1;
  width: 100%;
  padding: 12px;
  border: 1px solid #dcdfe6;
  border-radius: 6px;
  resize: none;
  font-family: monospace;
  font-size: 14px;
  line-height: 1.65;
  outline: none;
  transition: border-color 0.2s;
  overflow-y: auto;
  box-sizing: border-box;
  min-height: 0;
}

.requirement-input:focus {
  border-color: #409eff;
}

.requirement-input:disabled {
  background: #f5f7fa;
  color: #909399;
}

.output-body {
  padding: 0;
  min-height: 0;
}

.output-content {
  flex: 1;
  padding: 16px 20px;
  overflow-y: auto;
  font-size: 14px;
  line-height: 1.7;
  color: #303133;
  min-height: 0;
}

/* Tool calls */
.tool-calls-section {
  margin-bottom: 14px;
  padding: 10px 14px;
  background: #ecf5ff;
  border-radius: 6px;
  border: 1px solid #d9ecff;
}

.tool-calls-header {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
  color: #409eff;
}

.tool-icon {
  animation: rotate 1.5s linear infinite;
}

@keyframes rotate {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.tool-item {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #409eff;
  padding: 3px 0;
}

.tool-dot {
  width: 5px;
  height: 5px;
  background: #409eff;
  border-radius: 50%;
}

/* Messages */
.messages-section {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.message-item {
  word-break: break-word;
}

/* Markdown styles */
.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4) {
  margin: 10px 0 6px;
  font-weight: 600;
  color: #1a1a1a;
}

.markdown-body :deep(h3) { font-size: 15px; }
.markdown-body :deep(h4) { font-size: 14px; }

.markdown-body :deep(p) {
  margin: 4px 0;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  padding-left: 20px;
  margin: 4px 0;
}

.markdown-body :deep(li) {
  margin: 2px 0;
}

.markdown-body :deep(strong) {
  font-weight: 600;
  color: #1a1a1a;
}

.markdown-body :deep(code) {
  background: #f0f2f5;
  padding: 1px 5px;
  border-radius: 3px;
  font-family: monospace;
  font-size: 13px;
}

.markdown-body :deep(pre) {
  background: #f6f8fa;
  padding: 10px 14px;
  border-radius: 6px;
  overflow-x: auto;
  font-size: 13px;
}

.cursor-inline {
  display: inline;
  animation: blink 1s step-end infinite;
  color: #409eff;
  font-size: 15px;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

/* Empty state */
.empty-state {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #909399;
  padding: 40px 0;
}

.empty-icon {
  font-size: 56px;
  margin-bottom: 14px;
  opacity: 0.25;
}

.empty-text {
  font-size: 14px;
  margin: 6px 0;
}

.empty-hint {
  font-size: 12px;
  color: #c0c4cc;
}

/* Done state */
.done-state {
  margin-top: 14px;
  padding: 10px 14px;
  background: #f0f9eb;
  border-radius: 6px;
  border: 1px solid #b3e19d;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #67c23a;
}

.done-icon { font-size: 17px; }
.done-text { font-weight: 500; }

/* Footer */
.panel-footer {
  padding: 14px 20px;
  border-top: 1px solid #e4e7eb;
  display: flex;
  gap: 12px;
  flex-shrink: 0;
}

.generate-btn {
  min-width: 120px;
  height: 38px;
  font-size: 14px;
  font-weight: 500;
}
</style>
