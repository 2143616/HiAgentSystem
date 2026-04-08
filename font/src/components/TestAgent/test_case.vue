<template>
  <div class="app-container" v-loading="loading" element-loading-text="生成测试用例中..." element-loading-background="rgba(255,255,255,0.6)">
    <el-form ref="formRef" :model="formData" label-width="150px" class="form-container">
      <el-form-item label="功能点ID" prop="demand_list_id">
        <el-input v-model="formData.demand_list_id" placeholder="请输入功能点ID" />
      </el-form-item>
      <el-form-item label="功能点描述" prop="demand_list_description">
        <el-input
          v-model="formData.demand_list_description"
          type="textarea"
          :rows="3"
          placeholder="请输入功能点描述"
        />
      </el-form-item>
      <el-form-item label="系统名称" prop="sys_name">
        <el-input v-model="formData.sys_name" placeholder="请输入系统名称" />
      </el-form-item>
      <el-form-item label="功能模块" prop="func_module">
        <el-input v-model="formData.func_module" placeholder="请输入功能模块" />
      </el-form-item>
      <el-form-item label="提示词" prop="prompt">
        <el-input
          v-model="formData.prompt"
          type="textarea"
          :rows="3"
          placeholder="请输入提示词"
        />
      </el-form-item>
      <el-form-item label="测试用例数量" prop="testcase_max_number">
        <el-input-number
          v-model="formData.testcase_max_number"
          :min="1"
          :max="10"
          label="测试用例数量"
        />
      </el-form-item>
      <el-form-item label="是否使用 RAG" prop="use_rag">
        <el-switch v-model="formData.use_rag" />
      </el-form-item>
      <el-form-item label="生成模式" prop="mode">
        <el-select v-model="formData.mode" placeholder="初次生成" @change="handleModeChange">
          <el-option :value="0" label="初次生成" />
          <el-option :value="1" label="单条重生成" />
          <el-option :value="2" label="全部重生成" />
        </el-select>
      </el-form-item>
      <el-form-item v-if="formData.mode !== 0" label="上次测试用例结果" prop="last_test_case_name">
        <el-input
          v-model="formData.last_test_case_name"
          type="textarea"
          :rows="4"
          placeholder='["测试用例3：登录"] 或 ["测试用例1：登录","测试用例2：登出"]'
        />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="loading" @click="submitForm">生成测试用例</el-button>
      </el-form-item>
    </el-form>

    <div v-if="cases && cases.length" class="result-container">
      <h3>生成的测试用例：</h3>
      <div v-for="(tc, idx) in cases" :key="idx" class="case-block">
        <div class="case-header">{{ idx + 1 }}. {{ tc.name }}（{{ tc.type }}）</div>
        <div v-if="tc.precondition" class="precondition">
          <div class="precondition-label">生成测试用例的前置条件</div>
          <el-input
            v-model="tc.precondition"
            type="textarea"
            :rows="3"
            readonly
          />
        </div>
        <el-table :data="tc.steps" style="width: 100%">
          <el-table-column prop="idx" label="#" width="60" />
          <el-table-column prop="step_name" label="步骤名称" width="260" />
          <el-table-column prop="step_description" label="步骤描述" />
          <el-table-column prop="step_result" label="预期结果" />
        </el-table>

        <div v-if="formData.use_rag && tc.retrievedDocs && tc.retrievedDocs.length" class="retrieval-container">
          <h4>检索结果：</h4>
          <el-table :data="tc.retrievedDocs" style="width: 100%">
            <el-table-column prop="testPointName" label="测试点名称" />
            <el-table-column prop="case_name" label="测试用例名称" />
            <el-table-column prop="metadata.source" label="来源" />
            <el-table-column prop="metadata.row_id" label="行号" width="90" />
            <el-table-column prop="similarity_score" label="相似度分数" width="140" />
          </el-table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { API_CONFIG } from '../../api/config'

export default {
  name: 'testcaseGenerator',
  data() {
    return {
      formData: {
        demand_list_id: 'UUID111',
        sys_name: '测试用例生成',
        func_module: '',
        func_module_desc: '',
        demand_list_description: '功能点描述111',
        prompt: '请为验证登录成功生成测试用例',
        testcase_max_number: 3,
        use_rag: true,
        rag_fallback: true,
        // 新增参数
        mode: 0,
        last_test_case_name: '',
        use_memory: false,
      },
      cases: null,
      loading: false,
    }
  },
  methods: {
    handleModeChange(val) {
      if (val === 0) {
        this.formData.last_test_case_name = ''
      } else if (val === 1) {
        this.formData.last_test_case_name = '["测试用例3：登录"]'
      } else if (val === 2) {
        this.formData.last_test_case_name = '["测试用例1：登录","测试用例2：登出"]'
      }
    },
    async submitForm() {
      try {
        this.loading = true
        const { mode, ...item } = this.formData
        const payload = {
          mode,
          items: [item],
        }
        const response = await axios.post(
          API_CONFIG.TEST_CASE,
          payload,
          { headers: { 'Content-Type': 'application/json' } }
        )

        const res = response.data
        if (res.code === '000000') {
          const payload = Array.isArray(res.data) ? res.data : []

          this.cases = payload.map(item => {
            const steps = Array.isArray(item.test_case_steps)
              ? item.test_case_steps.map((s, i) => {
                  const description = s.step_description ?? s.step_discription ?? ''
                  let stepName = s.step_name || s.step || ''
                  if (!stepName) {
                    // 从描述里取第一句/第一行作为名称兜底
                    const firstLine = String(description).split(/\r?\n/)[0]
                    stepName = firstLine.split(/[。.!?？]/)[0] || firstLine || ''
                  }
                  return {
                    idx: s.idx ?? i + 1,
                    step_name: stepName,
                    step_description: description,
                    step_result: s.step_result ?? s.expected_result ?? '',
                  }
                })
              : []

            let retrievedDocs = []
            if (this.formData.use_rag && Array.isArray(item.retrieved_docs)) {
              retrievedDocs = item.retrieved_docs.map(doc => {
                const content = doc.content || ''
                const getField = (label) => {
                  const re = new RegExp(label + "\\s*[：:]\\s*([\\s\\S]*?)(?:\\||$)")
                  const m = content.match(re)
                  return m ? m[1].trim() : ''
                }
                // 1) 优先：从“测试点名称/用例名称”中文标签解析
                let testPointName = getField('测试点名称')
                let case_name = getField('用例名称')
                // 2) 其次：尝试按 JSON 解析常见字段
                if (!testPointName || !case_name) {
                  try {
                    const parsed = JSON.parse(content)
                    testPointName = testPointName || parsed.test_point_name || parsed.testPointName || parsed.point_name || ''
                    case_name = case_name || parsed.case_name || parsed.test_case_name || parsed.caseName || parsed.title || ''
                  } catch {}
                }
                // 3) 再次：若包含“|”分隔，约定为 “测试点名称 | 测试用例名称”
                if ((!testPointName || !case_name) && content.includes('|')) {
                  const parts = content.split('|').map(s => s.trim())
                  const cleanPrefix = (s) => {
                    if (typeof s !== 'string') return s
                    return s.replace(/^\s*(功能点目录|测试点名称|用例名称|文本内容)\s*[：:]\s*/, '')
                  }
                  if (!testPointName) testPointName = cleanPrefix(parts[0] || '')
                  if (!case_name) case_name = cleanPrefix(parts[1] || '')
                }
                // 4) 兜底：从 metadata 中取常见命名
                const md = doc.metadata || {}
                if (!testPointName) {
                  testPointName = md.test_point_name || md.testPointName || md.point_name || ''
                }
                if (!case_name) {
                  case_name = md.case_name || md.test_case_name || md.title || ''
                }
                // 5) 行号兜底：若无 row_id，用 data_id 或 id 代替
                const normalizedMetadata = {
                  ...md,
                  row_id: md.row_id || md.data_id || md.id || ''
                }
                return {
                  testPointName,
                  case_name,
                  metadata: normalizedMetadata,
                  similarity_score: doc.similarity_score || 0,
                }
              })
            }

            return {
              name: item.test_case_name || '',
              type: item.test_case_type || '',
              precondition: item.precondition || '',
              steps,
              retrievedDocs,
            }
          })

          ElMessage.success('生成成功！')
        } else {
          ElMessage.error(`生成失败：${res.message}`)
        }
      } catch (error) {
        this.cases = null
        ElMessage.error(`生成失败：${error.message}`)
        console.error('API 请求失败:', error)
      } finally {
        this.loading = false
      }
    },
  },
}
</script>

<style scoped>
.app-container {
  padding: 20px;
}
.form-container {
  max-width: 600px;
  margin: 0 auto 16px;
}
.result-container {
  margin-top: 20px;
}
.case-block {
  margin-bottom: 24px;
  background: var(--el-color-primary-light-9);
  padding: 12px;
  border-radius: 4px;
}
.case-header {
  font-weight: 600;
  margin-bottom: 8px;
}
.precondition {
  margin-bottom: 8px;
}
.precondition-label {
  display: inline-block;
  background: var(--el-color-primary);
  color: #fff;
  padding: 2px 6px;
  border-radius: 4px;
  margin-bottom: 4px;
  font-size: 12px;
}
.retrieval-container {
  margin-top: 12px;
}
</style>
