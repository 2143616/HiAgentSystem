<template>
  <el-card class="box-card">
    <template #header>
      <span>用例拆解调试页</span>
    </template>

    <el-form :model="form" label-width="140px">
      <!-- 辅助工具：上传图像获取路径 -->
      <el-form-item label="上传图像助手">
        <el-upload
          accept="image/*"
          :auto-upload="true"
          :http-request="handleHelperUpload"
          :show-file-list="false"
        >
          <el-button type="info" plain>上传并获取服务器路径</el-button>
        </el-upload>
        <div v-if="helperPath" class="helper-path">
          已上传路径: <code>{{ helperPath }}</code>
          <el-button type="primary" link @click="copyPath">复制</el-button>
        </div>
      </el-form-item>

      <!-- 模式 -->
      <el-form-item label="模式">
        <el-radio-group v-model="form.mode">
          <el-radio :label="0">初始生成</el-radio>
          <el-radio :label="1">重新生成一条</el-radio>
          <el-radio :label="2">重新生成全部</el-radio>
        </el-radio-group>
      </el-form-item>

      <!-- 测试用例数据（JSON格式） -->
      <el-form-item label="测试用例数据" required>
        <el-input
          v-model="form.dataJson"
          type="textarea"
          :rows="8"
          placeholder="请输入 TestCase 列表的 JSON 数据"
        />
        <div class="input-tip">格式示例：[{&quot;script_id&quot;:&quot;123&quot;,&quot;test_case_name&quot;:&quot;登录&quot;,&quot;test_case_id&quot;:&quot;TC001&quot;,&quot;device&quot;:&quot;web&quot;,&quot;image_list&quot;:[],&quot;step_list&quot;:[{&quot;idx&quot;:1,&quot;step_name&quot;:&quot;打开登录页&quot;,&quot;step_description&quot;:&quot;浏览器打开登录页面&quot;,&quot;test_data&quot;:&quot;&quot;,&quot;step_result&quot;:&quot;页面加载成功&quot;}]}]</div>
      </el-form-item>

      <!-- 模式 1/2 额外字段 -->
      <template v-if="form.mode !== 0">
        <el-form-item label="上次生成结果" required>
          <el-input
            v-model="form.last_instruction_list"
            type="textarea"
            :rows="4"
            placeholder="上次 case_split 接口返回的结果"
          />
        </el-form-item>
      </template>

      <!-- 模式 1 特定字段 -->
      <el-form-item v-if="form.mode === 1" label="重新生成用例ID" required>
        <el-input
          v-model="form.regeneration_case_id"
          placeholder="请输入要重新生成的 test_case_id"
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

/* 表单数据 */
const form = reactive({
  mode: 0,
  dataJson: '', // JSON 字符串
  last_instruction_list: '',
  regeneration_case_id: '',
})

const loading = ref(false)
const result = ref<any>(null)
const helperPath = ref('')

async function handleHelperUpload(options: any) {
  const { file } = options
  const formData = new FormData()
  formData.append('file', file)
  formData.append('path', 'case_split')

  try {
    const { data: res } = await axios.post(API_CONFIG.FILE_UPLOAD, formData)
    if (res.success && res.full_path) {
      helperPath.value = res.full_path
      ElMessage.success('上传成功，请将路径粘贴到 JSON 中')
    } else {
      ElMessage.error(res.error || '上传失败')
    }
  } catch (e: any) {
    ElMessage.error('上传异常：' + e.message)
  }
}

function copyPath() {
  navigator.clipboard.writeText(helperPath.value)
  ElMessage.success('已复制到剪贴板')
}

/* 模式切换清理 */
watch(
  () => form.mode,
  () => {
    form.last_instruction_list = ''
    form.regeneration_case_id = ''
  }
)

/* 提交 */
async function onSubmit() {
  // 校验数据
  if (!form.dataJson.trim()) {
    return ElMessage.warning('请填写测试用例数据')
  }

  if (form.mode !== 0 && !form.last_instruction_list.trim()) {
    return ElMessage.warning('请填写上次生成结果')
  }

  if (form.mode === 1 && !form.regeneration_case_id.trim()) {
    return ElMessage.warning('请填写重新生成用例ID')
  }

  // 解析 JSON
  let data = []
  try {
    data = JSON.parse(form.dataJson)
    if (!Array.isArray(data)) {
      return ElMessage.error('数据必须是数组格式')
    }
  } catch (e: any) {
    return ElMessage.error('JSON 格式错误: ' + e.message)
  }

  loading.value = true
  try {
    const payload = {
      mode: form.mode,
      data: data,
      last_instruction_list: form.last_instruction_list || '',
      regeneration_case_id: form.regeneration_case_id || '',
    }

    const { data: res } = await axios.post(
      API_CONFIG.CASE_SPLIT,
      payload
    )

    if (res.success) {
      result.value = res.data
      console.log('【case_split 返回值】', res.data)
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
  width: 900px;
  margin: 40px auto;
}

pre {
  background: #f5f7fa;
  padding: 12px;
  overflow: auto;
}

.input-tip {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
  line-height: 1.4;
  word-break: break-all;
}

.helper-path {
  margin-top: 8px;
  padding: 8px;
  background: #f0f2f5;
  border-radius: 4px;
  font-size: 13px;
}

.helper-path code {
  color: #409eff;
  margin-right: 8px;
}
</style>
