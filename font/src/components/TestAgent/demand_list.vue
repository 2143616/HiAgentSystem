<template>
  <div class="path-page" v-loading="loading" :element-loading-text="loadingText" element-loading-background="rgba(255,255,255,0.6)">
    <div class="title">输入需求文档路径</div>

    <div class="path-form">
      <el-form label-width="0">
        <el-form-item>
          <el-input class="path-input" v-model="filePath" placeholder="请输入文档路径" clearable />
        </el-form-item>
        <div class="actions-item">
          <el-button type="primary" :loading="loading" :disabled="!filePath" @click="handleParseByPath">开始解析</el-button>
          <el-button :disabled="loading" @click="clearResult">清空</el-button>
        </div>
      </el-form>
    </div>

    <div v-if="treeData && treeData.length" class="result">
      <el-card class="catalog-card" shadow="never">
        <div class="catalog-header">
          <span class="catalog-title">目录<span v-if="fileNameDisplay">：{{ fileNameDisplay }}</span></span>
          <el-input v-model="filterText" placeholder="搜索目录..." clearable class="catalog-search" :prefix-icon="Search" />
        </div>
        <div class="catalog-legend">
          <span class="legend-item">
            <el-icon class="legend-icon"><Folder /></el-icon>
            功能模块
          </span>
          <span class="legend-item">
            <el-icon class="legend-icon"><Document /></el-icon>
            功能点
          </span>
        </div>
        <el-divider class="catalog-divider" />
        <el-tree
          ref="treeRef"
          :data="treeData"
          :props="treeProps"
          highlight-current
          node-key="id_path"
          :filter-node-method="filterNode"
        >
          <template #default="{ data }">
            <span class="node-label" :class="{ 'is-leaf': data.is_leaf }">
              <el-icon class="node-icon">
                <Document v-if="data.is_leaf" />
                <Folder v-else />
              </el-icon>
              <el-tooltip v-if="data.is_leaf && (data.description || data.name)" :content="data.description || data.name" placement="right" effect="light" :show-after="200" :enterable="false">
                <span>{{ data.name }}</span>
              </el-tooltip>
              <span v-else>{{ data.name }}</span>
            </span>
          </template>
        </el-tree>
      </el-card>
    </div>
  </div>
  
</template>

<script lang="ts" setup>
import { ref, watch, nextTick } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { Search, Folder, Document } from '@element-plus/icons-vue'
import { API_CONFIG } from '../../api/config'

const filePath = ref<string>('/data1/public/test_agent_file/dev/generate_service_data/raw/documents/tmp_download/数据管理平台需求规格说明书V0.20250717.docx')
const result = ref<any>(null)
const loading = ref(false)
const treeData = ref<any[]>([])
const treeProps = { label: 'name', children: 'children' }
const filterText = ref('')
const treeRef = ref()
const uploadRef = ref()
const fileList = ref([])
const selectedFile = ref<File | null>(null)
const fileNameDisplay = ref('')
const loadingText = ref('解析文件中...')

function sanitizeDescription(input: any): string {
  if (!input) return ''
  let text = String(input).trim()
  // 去掉前面的序号标题: 例如 "1、" "2." "3)" "4．"
  text = text.replace(/^\s*\d+\s*[、\.\)\．]\s*/, '')
  // 去掉结尾多余标点: 中文/英文句号、分号、逗号、顿号、感叹号
  text = text.replace(/[。\.；;，,、！!\s]+$/u, '')
  // 若结尾为 “无” 或 “无。” 等，则连同其前连续标点一起去掉
  text = text.replace(/[。\.；;，,、！!\s]*无[。\.；;，,、！!\s]*$/u, '')
  // 再次清理尾部标点
  text = text.replace(/[。\.；;，,、！!\s]+$/u, '')
  return text
}

function clearResult() {
  result.value = null
  filePath.value = ''
  treeData.value = []
  selectedFile.value = null
  fileList.value = []
  fileNameDisplay.value = ''
}

async function handleParseByPath() {
  if (!filePath.value) {
    ElMessage.warning('请输入文件绝对路径')
    return
  }
  try {
    loading.value = true
    loadingText.value = '文件加载中...'
    const { data } = await axios.post(
      API_CONFIG.DEMAND_LIST,
      { file_path: filePath.value },
      { headers: { 'Content-Type': 'application/json' } }
    )
    result.value = data
    buildDirectoryTreeFromResponse(data)
    fileNameDisplay.value = (filePath.value.split('/')?.pop()) || ''
    ElMessage.success('解析成功')
  } catch (e: any) {
    result.value = null
    treeData.value = []
    ElMessage.error(`请求失败：${e?.message || '未知错误'}`)
    // eslint-disable-next-line no-console
    console.error('解析失败', e)
  } finally {
    loading.value = false
    loadingText.value = '解析文件中...'
  }
}

function pretty(v: any) {
  try { return JSON.stringify(v, null, 2) } catch { return String(v) }
}

function buildDirectoryTreeFromResponse(resp: any) {
  // 尽量兼容不同结构
  const raw =
    Array.isArray(resp?.data) ? resp.data
  : Array.isArray(resp?.data?.list) ? resp.data.list
  : Array.isArray(resp?.data?.data) ? resp.data.data
  : Array.isArray(resp?.result) ? resp.result
  : Array.isArray(resp?.list) ? resp.list
  : Array.isArray(resp) ? resp
  : []

  if (!raw.length) {
    try { console.warn('未解析到目录数组，响应示例：', resp) } catch (e) {}
  }

  const mapItem = (it: any) => ({
    level: Number(it?.level ?? it?.lvl ?? 1) || 1,
    name: String(it?.demand_name ?? it?.name ?? it?.title ?? ''),
    description: sanitizeDescription(it?.demand_description ?? it?.description ?? ''),
    is_leaf: Boolean(it?.is_leaf ?? it?.leaf ?? false),
    id_path: String(it?.id_path ?? it?.path ?? it?.name ?? ''),
    children: Array.isArray(it?.children) ? it.children.map(mapItem) : [],
  })

  const items = (raw || []).map(mapItem).filter((it: any) => it.name)

  if (items.length === 0) {
    treeData.value = []
    return
  }

  // 如果接口已经返回 children 树结构，直接使用；否则按 level 构建
  const hasTree = items.some((it: any) => Array.isArray(it.children) && it.children.length)
  if (hasTree) {
    treeData.value = items
    return
  }

  const stack: any[] = []
  const roots: any[] = []
  items.forEach((item: any) => {
    const node = { name: item.name, description: item.description, level: item.level, is_leaf: item.is_leaf, id_path: item.id_path, children: [] as any[] }
    const lvl = item.level < 1 ? 1 : item.level
    while (stack.length >= lvl) stack.pop()
    if (stack.length === 0) {
      roots.push(node)
    } else {
      stack[stack.length - 1].children.push(node)
    }
    stack.push(node)
  })

  treeData.value = roots
}

watch(filterText, (val) => {
  nextTick(() => {
    treeRef.value?.filter(val)
  })
})

function filterNode(value: string, data: any) {
  if (!value) return true
  return data.name?.toLowerCase().includes(value.toLowerCase())
}

function onExceed() {
  ElMessage.warning('最多只能上传 1 个文件')
}

function onFileChange(file) {
  selectedFile.value = file?.raw || null
  if (file && file.name) {
    fileNameDisplay.value = file.name
    ElMessage.success('上传成功')
  }
}

function beforeUpload(file: File) {
  const name = (file.name || '').toLowerCase()
  const ok = name.endsWith('.doc') || name.endsWith('.docx')
  if (!ok) ElMessage.error('仅支持 .doc/.docx 文件')
  return ok
}
</script>

<style scoped>
.path-page {
  padding: 20px;
}
.title {
  text-align: center;
  font-size: 28px;
  margin: 12px 0 16px;
}
.path-form {
  max-width: 2000px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  align-items: center;
}
/* 让输入框更长，与下方结果宽度保持一致 */
.path-input {
  width: 960px;
}
.tip {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
}
.result {
  margin: 24px auto 0;
  max-width: 960px;
}
.catalog-card { border: none; box-sizing: border-box; }
.catalog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.catalog-title {
  font-weight: 600;
  font-size: 18px;
}
.catalog-search { width: 260px; }
.catalog-legend { margin-top: 8px; display: flex; gap: 18px; color: var(--el-text-color-secondary); }
.legend-item { display: inline-flex; align-items: center; gap: 6px; }
.legend-icon { color: var(--el-text-color-secondary); }
.catalog-divider { margin: 10px 0 14px; }
.node-label { display: inline-flex; align-items: center; gap: 6px; }
.node-label.is-root { font-weight: 600; }
.node-icon { color: var(--el-text-color-secondary); }
pre {
  white-space: pre-wrap;
  word-break: break-word;
}

/* 上传区域放大并居中 */
.upload-item,
.upload-item .el-form-item__content {
  display: flex;
  justify-content: center;
}
.upload-area {
  width: 1600px;
  display: flex;
  justify-content: center;
}
.upload-area .el-upload-dragger {
  width: 1600px;
  height: 260px;
}
.upload-area .el-upload-dragger .el-icon {
  font-size: 64px;
}
.upload-area .el-upload-dragger .el-upload__text {
  font-size: 18px;
  margin-top: 12px;
}
/* 按钮居中 */
.actions-item {
  display: flex !important;
  justify-content: center !important;
  align-items: center !important;
  margin-top: 16px;
  width: 100% !important;
  gap: 16px;
}
.doc-tip {
  text-align: center;
  margin-top: 12px;
  font-size: 18px;
  color: var(--el-color-primary);
  font-weight: 600;
}
</style>
