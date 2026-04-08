<template>
  <div
    class="app-container"
    v-loading="loading"
    element-loading-text="正在判定..."
    element-loading-background="rgba(255,255,255,0.6)"
  >
    <div class="page-header">
      <el-page-header :icon="null">
        <template #title>
          <span>执行结果判定</span>
        </template>
        <template #content>
          <span class="subtitle">上传三张图像 + 任务与预期</span>
        </template>
      </el-page-header>
    </div>

    <!-- 上传图像 -->
    <el-card class="block-card" shadow="hover">
      <template #header>
        <div class="card-header">上传图像</div>
      </template>
      <div class="upload-grid">
        <div class="upload-block">
          <div class="upload-title">步骤前（before）</div>
          <el-upload
            class="upload-card"
            :auto-upload="true"
            :limit="1"
            :http-request="(options)=>handleUpload(options,'image_before_path')"
            :file-list="[]"
            :on-remove="()=>handleRemove('image_before_path')"
            drag
            accept="image/*"
            :show-file-list="false"
          >
            <div class="drag-box" v-if="!previewUrls.before">
              <div class="drag-tip">
                <el-icon><Plus /></el-icon>
                <div class="desc">点击或拖拽上传</div>
              </div>
            </div>
            <div v-else class="preview-container">
              <img :src="previewUrls.before" alt="预览" class="preview-img" />
            </div>
          </el-upload>
        </div>

        <div class="upload-block">
          <div class="upload-title">步骤中（during）</div>
          <el-upload
            class="upload-card"
            :auto-upload="true"
            :limit="1"
            :http-request="(options)=>handleUpload(options,'image_during_path')"
            :file-list="[]"
            :on-remove="()=>handleRemove('image_during_path')"
            drag
            accept="image/*"
            :show-file-list="false"
          >
            <div class="drag-box" v-if="!previewUrls.during">
              <div class="drag-tip">
                <el-icon><Plus /></el-icon>
                <div class="desc">点击或拖拽上传</div>
              </div>
            </div>
            <div v-else class="preview-container">
              <img :src="previewUrls.during" alt="预览" class="preview-img" />
            </div>
          </el-upload>
        </div>

        <div class="upload-block">
          <div class="upload-title">步骤后（after）</div>
          <el-upload
            class="upload-card"
            :auto-upload="true"
            :limit="1"
            :http-request="(options)=>handleUpload(options,'image_after_path')"
            :file-list="[]"
            :on-remove="()=>handleRemove('image_after_path')"
            drag
            accept="image/*"
            :show-file-list="false"
          >
            <div class="drag-box" v-if="!previewUrls.after">
              <div class="drag-tip">
                <el-icon><Plus /></el-icon>
                <div class="desc">点击或拖拽上传</div>
              </div>
            </div>
            <div v-else class="preview-container">
              <img :src="previewUrls.after" alt="预览" class="preview-img" />
            </div>
          </el-upload>
        </div>
      </div>
    </el-card>

    <el-card class="block-card" shadow="hover">
      <template #header>
        <div class="card-header">任务与预期</div>
      </template>
      <el-form :model="form" label-width="140px" class="form-container">
        <el-form-item label="任务描述">
          <el-input v-model="form.task" type="textarea" :rows="3" placeholder="请输入任务描述" />
        </el-form-item>

        <el-form-item label="预期描述">
          <el-input v-model="form.expected_res" type="textarea" :rows="3" placeholder="请输入预期结果描述（可选）" />
        </el-form-item>

        <el-form-item>
          <el-space>
            <el-button type="primary" @click="submit" :disabled="loading">提交判定</el-button>
            <el-button @click="reset" :disabled="loading">重置</el-button>
          </el-space>
        </el-form-item>
      </el-form>
    </el-card>

    

    <el-card class="block-card result-card" shadow="hover">
      <template #header>
        <div class="card-header">判定结果</div>
      </template>
      <div>
        <div v-if="response" class="result-body">
          <p>
            正确性：
            <el-tag :type="response.is_correct ? 'success' : 'danger'">
              {{ response.is_correct ? '正确' : '错误' }}
            </el-tag>
          </p>
          <p class="reason">原因：{{ response.reason || '无' }}</p>
        </div>
        <div v-else class="muted">尚未提交或无结果。</div>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { API_CONFIG } from '../../api/config'

// 后端接口：来源于 execute_service.py，端口 60200
const endpoint = ref(API_CONFIG.EXECUTE_JUDGE)

const form = ref({
  task: '',
  expected_res: '',
  image_before_path: '',
  image_during_path: '',
  image_after_path: ''
})

const loading = ref(false)
const response = ref(null)

const fileList = ref({
  before: [],
  during: [],
  after: []
})

// 预览图像URL存储
const previewUrls = ref({
  before: '',
  during: '',
  after: ''
})

async function handleUpload(options, field) {
  const { file } = options
  const previewKey = field.replace('image_', '').replace('_path', '')
  
  // 先显示本地预览（使用FileReader读取本地文件）
  const reader = new FileReader()
  reader.onload = (e) => {
    previewUrls.value[previewKey] = e.target.result
  }
  reader.readAsDataURL(file)
  
  const formData = new FormData()
  formData.append('file', file)
  formData.append('path', 'execute_judge')

  try {
    const { data: res } = await axios.post(API_CONFIG.FILE_UPLOAD, formData)
    if (res.success && res.full_path) {
      form.value[field] = res.full_path
      ElMessage.success('上传成功')
    } else {
      ElMessage.error(res.error || '上传失败')
    }
  } catch (e) {
    ElMessage.error('上传异常：' + (e.message || e))
  }
}

function handleRemove(field) {
  form.value[field] = ''
  const previewKey = field.replace('image_', '').replace('_path', '')
  previewUrls.value[previewKey] = ''
}

function validate() {
  if (!form.value.task.trim()) {
    ElMessage.warning('请输入任务描述')
    return false
  }
  if (!form.value.image_before_path || !form.value.image_after_path) {
    ElMessage.warning('请填写 before 和 after 图像路径')
    return false
  }
  return true
}

async function submit() {
  if (!validate()) return
  loading.value = true
  response.value = null
  try {
    const payload = {
      image_before_path: form.value.image_before_path,
      image_during_path: form.value.image_during_path || '',
      image_after_path: form.value.image_after_path,
      task: form.value.task,
      expected_res: form.value.expected_res || ''
    }

    const { data } = await axios.post(endpoint.value, payload, {
      headers: { 'Content-Type': 'application/json' },
      timeout: 30000
    })

    // 兼容多种响应格式：
    // 1) 包装格式 { code:'000000', success:true, data:{ is_correct, reason } }
    // 2) 直接返回 { is_correct, reason }
    // 3) 嵌套在 data 中 { data: { is_correct, reason } }
    let result = null
    if (data && data.code === '000000' && (data.success === true || data.success === 'true')) {
      result = data.data || null
    } else if (data && typeof data === 'object') {
      if (data.data && typeof data.data === 'object' && ('is_correct' in data.data || 'reason' in data.data)) {
        result = data.data
      } else if ('is_correct' in data || 'reason' in data) {
        result = { is_correct: !!data.is_correct, reason: data.reason || '' }
      }
    }

    if (result) {
      response.value = result
      ElMessage.success('判定成功')
    } else {
      response.value = null
      ElMessage.error(`判定失败：${data?.message || data?.msg || '未知错误'}`)
    }
  } catch (e) {
    response.value = null
    ElMessage.error(`请求失败：${e?.message || e}`)
  } finally {
    loading.value = false
  }
}

function reset() {
  form.value = {
    task: '',
    expected_res: '',
    image_before_path: '',
    image_during_path: '',
    image_after_path: ''
  }
  fileList.value = {
    before: [],
    during: [],
    after: []
  }
  previewUrls.value = {
    before: '',
    during: '',
    after: ''
  }
  response.value = null
}
</script>

<style scoped>
.app-container {
  padding: 20px;
  max-width: 1200px;
  margin: 0 auto;
}
.page-header {
  margin-bottom: 12px;
}
.subtitle {
  color: #606266;
}
.block-card {
  margin-bottom: 16px;
}
.card-header {
  font-weight: 600;
}
.form-container {
  max-width: 900px;
  margin: 0 auto;
}
.upload-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  grid-gap: 16px;
  margin: 12px 0 8px;
}
@media (max-width: 1024px) {
  .upload-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}
@media (max-width: 640px) {
  .upload-grid {
    grid-template-columns: 1fr;
  }
}
.upload-block {
  background: var(--el-color-primary-light-9);
  padding: 12px;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-light);
}
.upload-card {
  width: 100%;
}
/* 拖拽预览区域样式 */
:deep(.el-upload) { width: 100%; }
.drag-box {
  width: 100%;
  height: 220px;
  border: 1px dashed var(--el-border-color);
  border-radius: 8px;
  background: #f7f9fc;
  display: flex;
  align-items: center;
  justify-content: center;
}
.drag-tip { text-align: center; color: #909399; }
.drag-tip .el-icon { font-size: 28px; }
.drag-tip .desc { margin-top: 6px; }
.preview-container {
  width: 100%;
  height: 220px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
}
.preview-img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: 8px;
}
.upload-title {
  font-size: 14px;
  margin-bottom: 8px;
  color: var(--el-text-color-primary);
}
.tip-alert {
  margin: 8px 0 4px;
}
.result-card {
  background: var(--el-color-primary-light-9);
}
.result-body p {
  margin: 6px 0;
}
.reason {
  white-space: pre-wrap;
}
.muted { color: #909399; }
</style>