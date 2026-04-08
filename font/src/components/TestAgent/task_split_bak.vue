<template>
  <el-card class="box-card">
    <template #header>
      <span>Task Split 调试页</span>
    </template>

    <el-form :model="form" label-width="120px">
      <!-- 模式 -->
      <el-form-item label="模式" label-for="mode-group">
        <el-radio-group id="mode-group" v-model="form.mode">
          <el-radio :label="0">初始生成</el-radio>
          <el-radio :label="1">重新生成一条</el-radio>
          <el-radio :label="2">重新生成全部</el-radio>
        </el-radio-group>
      </el-form-item>

      <!-- 任务描述 -->
      <el-form-item label="任务描述" required label-for="task-step">
        <el-input
          id="task-step"
          v-model="form.step"
          type="textarea"
          :rows="3"
          placeholder="请输入任务描述（step）"
        />
      </el-form-item>

      <!-- 上传图像（非必填） -->
      <el-form-item label="上传图像">
        <el-upload
          accept="image/*"
          :limit="1"
          :file-list="fileList"
          :before-upload="handleBeforeUpload"
          :on-remove="handleRemove"
        >
          <el-button type="primary">点击上传</el-button>
          <template #tip>
            <div class="el-upload__tip">jpg/png，不超过4MB</div>
          </template>
        </el-upload>
        <!-- 缩略图 -->
        <div v-if="thumbUrl" class="thumb-box">
          <img :src="thumbUrl" alt="thumb" />
        </div>
      </el-form-item>

      <!-- 模式 1/2 额外字段 -->
      <template v-if="form.mode !== 0">
        <el-form-item label="上次生成结果" required label-for="last-result">
          <el-input
            id="last-result"
            v-model="form.last_instruction_list"
            type="textarea"
            :rows="4"
            placeholder='JSON 字符串，如 ["点击登录","输入用户名"]'
          />
        </el-form-item>
      </template>
      <el-form-item v-if="form.mode === 1" label="重新生成编号" required label-for="regeneration-index">
        <el-input-number
          id="regeneration-index"
          v-model="regenerationIndex"
          :min="0"
          :step="1"
          step-strictly
        />
      </el-form-item>

      <el-form-item>
        <el-button type="success" :loading="loading" @click="onSubmit">
          提交
        </el-button>
      </el-form-item>
    </el-form>

    <!-- 调用结果显示 -->
    <el-divider />
    <pre v-show="result !== null">{{ JSON.stringify(result, null, 2) }}</pre>
  </el-card>
</template>

<script lang="ts" setup>
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import axios from 'axios'
import { API_CONFIG } from '../../api/config'

/* ---------------- 表单数据 ---------------- */
const form = reactive({
  mode: 0,
  step: '',
  image: null as string | null, // base64 不含头
  last_instruction_list: '',
  regeneration_instruction_num: '' as string | number,
})
const fileList = ref<any[]>([])
const loading = ref(false)
const result = ref<any>(null)
const thumbUrl = ref<string>('') // 缩略图本地 URL

/* 模式切换清理 */
watch(
  () => form.mode,
  () => {
    form.last_instruction_list = ''
    form.regeneration_instruction_num = ''
    regenerationIndex.value = 0
  }
)

/* 单条重写编号 */
const regenerationIndex = ref(0)
watch(regenerationIndex, (v) => (form.regeneration_instruction_num = String(v)))

/* ---------------- 上传处理 ---------------- */
function handleBeforeUpload(rawFile: File) {
  const isLt4M = rawFile.size / 1024 / 1024 < 4
  if (!isLt4M) {
    ElMessage.error('图像大小不能超过 4MB')
    return false
  }
  const reader = new FileReader()
  reader.onload = (e) => {
    const dataUrl = e.target!.result as string
    thumbUrl.value = dataUrl // 本地预览
    form.image = dataUrl.split(',')[1] // 去头
  }
  reader.readAsDataURL(rawFile)
  return false // 手动提交
}
function handleRemove() {
  form.image = null
  thumbUrl.value = ''
}

/* ---------------- 提交 ---------------- */
async function onSubmit() {
  if (!form.step) return ElMessage.warning('请填写任务描述')
  if (form.mode !== 0 && !form.last_instruction_list)
    return ElMessage.warning('请填写上次生成结果')

  loading.value = true
  try {
    const payload = {
      mode: form.mode,
      step: form.step,
      image: form.image,
      device: 'web',
      last_instruction_list: form.last_instruction_list || null,
      regeneration_instruction_num: form.regeneration_instruction_num || null,
    }
    const { data: res } = await axios.post(
      API_CONFIG.TASK_SPLIT,
      payload
    )
    if (res.success) {
      result.value = res.data
      console.log('【task_split 返回值】', res.data)   // ← 新增打印
      ElMessage.success('调用成功')
    } else {
      ElMessage.error(res.message || '接口返回失败')
    }
  } catch (e: any) {
    ElMessage.error('请求异常：' + e.message)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.box-card {
  width: 800px;
  margin: 40px auto;
}
pre {
  background: #f5f7fa;
  padding: 12px;
  overflow: auto;
}
/* 缩略图小框 */
.thumb-box {
  margin-top: 8px;
  width: 120px;
  height: 120px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}
.thumb-box img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
</style>






