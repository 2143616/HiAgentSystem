<template>
  <div class="app-container" v-loading="loading" element-loading-text="正在生成分析报告..." element-loading-background="rgba(255,255,255,0.6)">
    <div class="page-title">测试结果分析</div>
    <el-card class="block-card" shadow="never">
      <el-form :model="form" label-width="120px" class="form-container">
        <el-row :gutter="20">
          <el-col :span="8">
            <el-form-item label="模式 (mode)">
              <el-select v-model="form.mode" placeholder="请选择模式" @change="handleModeChange">
                <el-option :value="0" label="0 - 首次生成" />
                <el-option :value="1" label="1 - 重新生成" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="16">
            <el-form-item label="会话ID (可选)">
              <el-input v-model="form.session_id" placeholder="留空则自动生成" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="用户输入">
          <el-input v-model="form.user_input" type="textarea" :rows="3" placeholder="请输入测试场景或说明，如：登录用例执行结果" />
        </el-form-item>

        <el-form-item label="业务数据 JSON">
          <el-input v-model="form.business_data_text" type="textarea" :rows="8" :placeholder="businessPlaceholder" />
        </el-form-item>
        <el-form-item v-if="form.mode === 1" label="上次报告生成结果">
          <el-input v-model="form.last_query_result" type="textarea" :rows="10" placeholder="粘贴或编辑上次报告生成的内容（Markdown）" />
        </el-form-item>
        <el-form-item>
          <el-space style="margin-top: 10px;">
            <el-button @click="fillExample" :disabled="loading">填充示例</el-button>
            <el-button @click="clearForm" :disabled="loading">清空</el-button>
            <el-button type="primary" @click="submit" :disabled="loading">生成分析</el-button>
          </el-space>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card v-if="result" class="block-card result-card" shadow="never">
      <template #header>
        <div class="card-header">分析结果</div>
      </template>
      <div class="result-body">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="会话ID">{{ result.session_id }}</el-descriptions-item>
          <el-descriptions-item label="处理耗时">{{ formatTime(result.processing_time) }}</el-descriptions-item>
          <el-descriptions-item label="主题">{{ result.session_theme || '—' }}</el-descriptions-item>
        </el-descriptions>

        <div class="summary-section">
          <div class="summary-header">
            <span>摘要报告</span>
            <el-space>
              <el-button @click="copySummary">复制</el-button>
              <el-button @click="downloadSummary">下载</el-button>
            </el-space>
          </div>
          <!-- Markdown 渲染区域 -->
          <div class="markdown-body" v-html="summaryHtml"></div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script>
import axios from 'axios'
import { ElMessage } from 'element-plus'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import { API_CONFIG } from '../../api/config'

export default {
  name: 'TestResultReport',
  data() {
    return {
      loading: false,
      businessPlaceholder: '粘贴数组形式的JSON，如：\n[ {\n  "case_id": "TC001",\n  "status": "PASS",\n  "duration": 1.23,\n  "logs": ["step1 ok", "step2 ok"]\n} ]',
      form: {
        mode: 0,
        session_id: '1',
        user_input: '演示项目缺陷严重程度分布图分析',
        business_data_text: '',
        last_query_result: ''
      },
      result: null,
      md: null
    }
  },
  computed: {
    summaryHtml() {
      const text = this.result?.summary || ''
      if (!text) return ''
      const html = this.md ? this.md.render(text) : text
      return DOMPurify.sanitize(html)
    }
  },
  created() {
    this.md = new MarkdownIt({
      html: false, // 不允许原始HTML，进一步通过DOMPurify净化
      linkify: true,
      breaks: true
    })
    // 根据默认模式填充默认值
    this.handleModeChange(this.form.mode)
  },
  methods: {
    handleModeChange(val) {
      const mode = Number(val)
      this.form.mode = mode
      if (mode === 1) {
        // mode=1 默认：空输入、session_id=1、business_data=[]、last_query_result 为长 Markdown
        this.form.user_input = ''
        this.form.session_id = '1'
        this.form.business_data_text = JSON.stringify([], null, 2)
        this.form.last_query_result = `### 报告标题：[项目-用户登录功能]测试结果分析报告

---

#### 一、数据分析内容

本次测试共执行了2个用例，以下是详细的数据分析：

1. **用例执行情况**：
   - 总用例数：**2**
   - 通过用例数：**1**（TC001）
   - 失败用例数：**1**（TC002）

2. **状态分布**：
   - PASS：**1**（50%）
   - FAIL：**1**（50%）

3. **用例时长**：
   - TC001：**1.23秒**
   - TC002：**1.05秒**

4. **失败原因**：
   - TC002：**提示信息未出现**

5. **日志记录**：
   - TC001：打开登录页 -> 输入admin/password -> 点击登录 -> 进入首页
   - TC002：打开登录页 -> 输入admin/wrong -> 点击登录

---

#### 二、质量分析内容

1. **整体通过率**：
   - 本次测试的整体通过率为**50%**，表明当前版本的用户登录功能存在一定的稳定性问题。

2. **失败原因分析**：
   - TC002失败的原因是**提示信息未出现**，这可能意味着系统在处理错误凭证时未能正确显示提示信息，影响用户体验。

3. **风险评估**：
   - **致命缺陷**：无
   - **严重缺陷**：无
   - **一般缺陷**：1（提示信息未出现）
   - **建议/改进**：无

4. **趋势分析**：
   - 从本次测试的结果来看，虽然TC001通过了正确的凭证验证，但TC002的失败表明系统在处理错误凭证时存在问题。这可能会影响用户的正常使用体验，尤其是在用户输入错误凭证时无法获得明确的反馈。

---

#### 三、后续改进建议内容

1. **立即修复**：
   - 针对TC002中提示信息未出现的问题，开发团队应尽快修复此缺陷，确保系统在处理错误凭证时能够正确显示提示信息。

2. **加强测试覆盖**：
   - 增加更多测试用例以覆盖不同的登录场景，包括但不限于：
     - 不同类型的错误凭证（如空值、特殊字符等）
     - 边界条件（如超时、网络中断等）

3. **用户体验优化**：
   - 在用户输入错误凭证时，提供更清晰、友好的提示信息，帮助用户快速定位问题并采取相应措施。

4. **持续监控**：
   - 在修复完成后，进行回归测试以确保问题已彻底解决，并持续监控系统的稳定性和用户体验。

通过以上措施，可以有效提升用户登录功能的稳定性和用户体验，确保系统在实际应用中的可靠性。`
      } else {
        // mode=0 默认：给定 user_input、session_id=1、business_data 包含 json_str，last_query_result 为空
        this.form.user_input = '演示项目缺陷严重程度分布图分析'
        this.form.session_id = '1'
        const chartData = [
          { '严重': '10', '项目': '测管', '建议': '32', '致命': '19', '改进': '9' },
          { '严重': '10', '项目': '测管AI', '建议': '3', '致命': '1', '改进': '4' },
          { '严重': '3',  '项目': '测管性能', '建议': '21', '致命': '12', '改进': '3' }
        ]
        const wrapper = [{ json_str: JSON.stringify(chartData) }]
        this.form.business_data_text = JSON.stringify(wrapper, null, 2)
        this.form.last_query_result = ''
      }
    },
    formatTime(t) {
      if (t == null) return '—'
      const ms = Number(t) * 1000
      return `${Number(t).toFixed(3)} s (${Math.round(ms)} ms)`
    },
    fillExample() {
      const example = [
        {
          case_id: 'TC001',
          title: '用户登录功能-正确凭证',
          status: 'PASS',
          duration: 1.23,
          logs: ['打开登录页', '输入admin/password', '点击登录', '进入首页']
        },
        {
          case_id: 'TC002',
          title: '用户登录功能-错误凭证',
          status: 'FAIL',
          duration: 1.05,
          error: '提示信息未出现',
          logs: ['打开登录页', '输入admin/wrong', '点击登录']
        }
      ]
      this.form.business_data_text = JSON.stringify(example, null, 2)
      if (!this.form.user_input) {
        this.form.user_input = '请对以上测试执行结果进行归纳与质量分析，并生成报告摘要。'
      }
    },
    clearForm() {
      this.form = { mode: 0, session_id: '1', user_input: '', business_data_text: '', last_query_result: '' }
      this.handleModeChange(this.form.mode)
      this.result = null
    },
    parseBusinessData() {
      const text = (this.form.business_data_text || '').trim()
      if (!text) return []
      try {
        const parsed = JSON.parse(text)
        if (!Array.isArray(parsed)) {
          throw new Error('业务数据需为数组(JSON Array)')
        }
        return parsed
      } catch (e) {
        throw new Error(`业务数据解析失败: ${e.message}`)
      }
    },
    async submit() {
      // 基础校验
      let business_data = []
      try {
        business_data = this.parseBusinessData()
      } catch (e) {
        ElMessage.error(e.message)
        return
      }

      const payload = {
        mode: this.form.mode,
        user_input: this.form.user_input || '',
        session_id: this.form.session_id || '',
        business_data,
        last_query_result: this.form.last_query_result || ''
      }

      this.loading = true
      try {
        const { data } = await axios.post(
          API_CONFIG.TEST_RESULT_REPORT,
          payload,
          { headers: { 'Content-Type': 'application/json' } }
        )
        // 兼容后端把实际结果放在 data 内层
        this.result = (data && data.data) ? data.data : data
        ElMessage.success('分析生成成功！')
      } catch (error) {
        const message = error?.response?.data?.detail || error.message
        ElMessage.error(`生成失败：${message}`)
        console.error('API 请求失败:', error)
      } finally {
        this.loading = false
      }
    },
    copySummary() {
      if (!this.result?.summary) return
      navigator.clipboard.writeText(this.result.summary).then(
        () => ElMessage.success('摘要已复制'),
        () => ElMessage.error('复制失败')
      )
    },
    downloadSummary() {
      if (!this.result?.summary) return
      const blob = new Blob([this.result.summary], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      const ts = new Date().toISOString().replace(/[:.]/g, '-')
      a.download = `test-result-report-${ts}.txt`
      a.click()
      URL.revokeObjectURL(url)
    }
  }
}
</script>

<style scoped>
.app-container {
  padding: 24px 20px 32px;
  min-height: calc(100vh - 60px);
  background: linear-gradient(to bottom, #eef3fb 0 78%, #ffffff 78% 100%);
}
.page-title {
  text-align: center;
  font-size: 28px;
  margin: 12px 0 16px;
  color: var(--el-text-color-primary);
}
.block-card {
  max-width: 960px;
  margin: 0 auto 20px;
  border: none;
  border-radius: 10px;
  box-shadow: 0 2px 12px 0 rgba(0, 0, 0, 0.1);
}
.card-header {
  font-size: 20px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.form-container {
  max-width: 100%;
  margin: 0;
}
.result-card {
  max-width: 1200px;
  margin: 0 auto 20px;
}
.result-body {
  margin-top: 8px;
}
.summary-section {
  margin-top: 16px;
}
.summary-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.markdown-body {
  padding: 12px 14px;
  background: #fafafa;
  border: 1px solid #e5e5e5;
  border-radius: 6px;
}
.markdown-body h1,
.markdown-body h2,
.markdown-body h3 {
  margin: 12px 0 8px;
}
.markdown-body pre {
  background: #2d2d2d;
  color: #eee;
  padding: 10px;
  border-radius: 4px;
  overflow: auto;
}
.markdown-body code {
  background: #f0f0f0;
  padding: 2px 4px;
  border-radius: 3px;
}
.markdown-body ul,
.markdown-body ol {
  padding-left: 20px;
}

:deep(.el-card__header) {
  border-bottom: none;
  padding: 12px 24px 0;
}

:deep(.el-card__body) {
  padding: 16px 24px 24px;
}
</style>