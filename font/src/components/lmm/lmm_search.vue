<template>
  <div class="face-search-container">
    <el-radio-group v-model="mode" class="mode-switch">
      <el-radio-button label="search">数据检索</el-radio-button>
      <el-radio-button label="insert">上传数据</el-radio-button>
      <el-radio-button label="manage">数据管理</el-radio-button>
    </el-radio-group>

    <!-- 检索模式下的搜索类型选择 -->
    <div v-if="mode === 'search'" class="search-type-section">
      <el-divider>选择搜索类型</el-divider>
      <div class="search-buttons">
        <el-button 
          :type="searchType === 'name-search-image' ? 'primary' : 'default'"
          @click="setSearchType('name-search-image')"
          class="search-btn"
        >
          文搜图片
        </el-button>
        <el-button 
          :type="searchType === 'name-search-video' ? 'primary' : 'default'"
          @click="setSearchType('name-search-video')"
          class="search-btn"
        >
          文搜视频
        </el-button>
        <el-button 
          :type="searchType === 'image-search-image' ? 'primary' : 'default'"
          @click="setSearchType('image-search-image')"
          class="search-btn"
        >
          图搜图片
        </el-button>
        <el-button 
          :type="searchType === 'image-search-video' ? 'primary' : 'default'"
          @click="setSearchType('image-search-video')"
          class="search-btn"
        >
          图搜视频
        </el-button>
      </div>
    </div>

    <!-- 文本搜索区域 -->
    <div v-if="mode === 'search' && (searchType === 'name-search-image' || searchType === 'name-search-video')" class="text-search-area">
      <div class="search-input-container">
        <el-select
          v-model="searchText"
          filterable
          allow-create
          default-first-option
          placeholder="请选择或输入要搜索的姓名..."
          class="search-input"
          @focus="loadSearchableNames"
        >
          <el-option
            v-for="name in namesList"
            :key="name"
            :label="name"
            :value="name"
          />
        </el-select>
        <el-button
          type="text"
          @click="loadSearchableNames"
          :loading="isLoadingNames"
          class="refresh-btn"
          title="刷新人名列表"
        >
          🔄
        </el-button>
      </div>
      <el-button 
        type="primary" 
        @click="handleTextSearch"
        :disabled="!searchText.trim()"
        class="search-submit-btn"
      >
        {{ searchType === 'name-search-image' ? '搜索图片' : '搜索视频' }}
      </el-button>
    </div>

    <!-- 插入模式下的姓名输入 -->
    <div v-if="mode === 'insert'" class="name-input-area">
      <el-input
        v-model="insertName"
        placeholder="请输入人脸标签姓名（可选，默认为'刘德华'）"
        class="name-input"
      />
      <el-input
        v-model="archiveName"
        placeholder="请输入档案名（可选）"
        class="name-input"
        style="margin-top: 10px;"
      />
    </div>

    <!-- 数据管理区域 -->
    <div v-if="mode === 'manage'" class="manage-area">
      <el-divider>数据管理</el-divider>
      
      <!-- 按姓名删除 -->
      <div class="delete-by-name-section">
        <h4>按姓名删除人脸数据</h4>
        <div class="delete-input-container">
          <el-select
            v-model="deleteTargetName"
            filterable
            allow-create
            default-first-option
            placeholder="请选择或输入要删除的姓名..."
            class="delete-name-input"
            @focus="loadSearchableNames"
          >
            <el-option
              v-for="name in namesList"
              :key="name"
              :label="name"
              :value="name"
            />
          </el-select>
          <el-button
            type="danger"
            @click="handleDeleteByName"
            :disabled="!deleteTargetName.trim()"
            :loading="isDeleting"
            class="delete-btn"
          >
            删除该姓名的所有数据
          </el-button>
        </div>
      </div>

      <!-- 清空所有数据 -->
      <div class="clear-all-section">
        <h4>清空所有数据</h4>
        <el-alert
          title="危险操作"
          type="warning"
          description="此操作将删除数据库中的所有人脸数据，且不可恢复！"
          show-icon
          :closable="false"
        />
        <el-button
          type="danger"
          @click="handleClearAll"
          :loading="isClearing"
          class="clear-all-btn"
          plain
        >
          清空所有数据
        </el-button>
      </div>
    </div>

    <!-- 图片上传区域 -->
    <div v-if="mode === 'insert' || (mode === 'search' && (searchType === 'image-search-image' || searchType === 'image-search-video'))" class="upload-container">
      <!-- 图搜图模式下的左右布局 -->
      <div v-if="mode === 'search' && (searchType === 'image-search-image' || searchType === 'image-search-video')" class="image-search-layout">
        <!-- 左侧上传区域 -->
        <div class="upload-left">
          <el-upload
            class="upload-area-left"
            drag
            action=""
            :http-request="handleUpload"
            :show-file-list="false"
            :on-change="handleFileChange"
            style="height: 100%; display: flex; flex-direction: column;"
          >
            <el-icon><Upload /></el-icon>
            <div class="el-upload__text">
              {{ getUploadText() }}
            </div>
          </el-upload>
        </div>
        
        <!-- 右侧图片预览区域 -->
        <div class="upload-right">
          <div v-if="uploadedImageUrl" class="image-preview">
            <el-image
              :src="uploadedImageUrl"
              fit="contain"
              style="width: 100%; height: 100%;"
              :preview-src-list="[uploadedImageUrl]"
            />
            <div class="image-info">
              <p>已上传图片</p>
              <el-button size="small" type="danger" @click="clearUploadedImage">清除</el-button>
            </div>
          </div>
          <div v-else class="image-placeholder">
            <el-icon class="placeholder-icon"><Picture /></el-icon>
            <p>上传的图片将在此处显示</p>
          </div>
        </div>
      </div>
      
      <!-- 插入模式下的原始上传区域 -->
      <el-upload
        v-else
        class="upload-area"
        drag
        action=""
        :http-request="handleUpload"
        :show-file-list="false"
      >
        <el-icon><Upload /></el-icon>
        <div class="el-upload__text">
          {{ getUploadText() }}
        </div>
      </el-upload>
    </div>

    <!-- 检索模式下展示表格 -->
    <div v-if="parsedResult && mode === 'search'" class="result-area">
      <el-divider>识别结果</el-divider>
      <el-table
        v-if="parsedResult?.data?.matches?.length"
        :data="parsedResult.data.matches"
        border
        stripe
        size="small"
      >
        <el-table-column prop="id" label="人脸 ID" min-width="220" />

        <el-table-column label="相似度" width="100">
          <template #default="{ row }">
            {{ formatSimilarity(row.similarity || row.score) }}
          </template>
        </el-table-column>

        <el-table-column label="来源" width="80">
          <template #default="{ row }">
            {{ parseSourceInfo(row.file_path, row.source_id, row.frame_id).source }}
          </template>
        </el-table-column>



        <el-table-column label="档案名" width="120">
          <template #default="{ row }">
            {{ row.archive_name || '无' }}
          </template>
        </el-table-column>

        <el-table-column v-if="isVideoSearch" label="帧 ID" width="100">
          <template #default="{ row }">
            {{ parseSourceInfo(row.file_path, row.source_id, row.frame_id).frameId }}
          </template>
        </el-table-column>

        <el-table-column label="文件路径" min-width="250">
          <template #default="{ row }">
            <el-tooltip class="item" effect="dark" :content="row.file_path" placement="top">
              <span class="long-path">{{ row.file_path }}</span>
            </el-tooltip>
          </template>
        </el-table-column>



        <el-table-column label="图片预览" width="120">
          <template #default="{ row }">
            <div v-if="imageValidMap[row.file_path] === true">
              <el-image
                :src="row.file_path"
                :preview-src-list="isVideoSearch ? [] : [row.file_path]"
                fit="cover"
                lazy
                style="width: 80px; height: 80px; object-fit: cover; border-radius: 4px; cursor: pointer;"
                @click="isVideoSearch ? handleVideoPreview(row) : null"
              />
              <div v-if="isVideoSearch" style="position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); color: white; font-size: 20px; pointer-events: none;">▶</div>
            </div>
            <div v-else-if="imageValidMap[row.file_path] === false">
              <span style="color: red">加载失败</span>
            </div>
            <div v-else>
              loading...
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-alert v-else title="未找到匹配结果" type="warning" center />
    </div>

    <!-- 插入模式下展示返回 JSON -->
    <div v-else-if="parsedResult && mode === 'insert'" class="upload-info">
      <el-alert
        title="上传成功"
        type="success"
        :closable="false"
        show-icon
        :description="formattedJson"
      />
    </div>

    <!-- 视频播放对话框 -->
    <el-dialog
      v-model="showVideoDialog"
      title="视频播放"
      width="80%"
      :before-close="handleCloseVideo"
      center
    >
      <div v-if="currentVideoUrl" class="video-container">
        <video
          ref="videoPlayer"
          :src="currentVideoUrl"
          controls
          autoplay
          style="width: 100%; max-height: 70vh;"
          @error="handleVideoError"
          @loadstart="() => console.log('视频开始加载')"
          @loadeddata="() => console.log('视频数据加载完成')"
          @canplay="() => console.log('视频可以播放')"
        >
          您的浏览器不支持视频播放。
        </video>
        <div style="margin-top: 10px; color: #666; font-size: 12px;">
          视频路径: {{ currentVideoUrl }}
        </div>
      </div>
      <div v-else class="loading-container">
        <el-icon class="is-loading"><Loading /></el-icon>
        <span>正在加载视频...</span>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import axios from 'axios'
import { Upload, Loading, Picture } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const mode = ref('search')
const searchType = ref('name-search-image') // 默认选择文搜图片
const searchText = ref('')
const insertName = ref('') // 插入模式下的姓名
const archiveName = ref('') // 插入模式下的档案名
const parsedResult = ref(null)
const imageValidMap = ref({})
const namesList = ref([]) // 存储可搜索的人名列表
const isLoadingNames = ref(false) // 加载状态

// 数据管理相关变量
const deleteTargetName = ref('') // 要删除的姓名
const isDeleting = ref(false) // 删除状态
const isClearing = ref(false) // 清空状态

// 视频播放相关变量
const showVideoDialog = ref(false) // 控制视频对话框显示
const currentVideoUrl = ref('') // 当前播放的视频URL
const videoPlayer = ref(null) // 视频播放器引用

// 图片上传预览相关变量
const uploadedImageUrl = ref('') // 上传的图片URL

// ▸ 后端地址替换为你自己的接口地址
const API_BASE = 'http://192.168.0.87:10324'
const IMAGE_BASE = API_BASE

// 相似度格式化
function formatSimilarity(score) {
  if (typeof score !== 'number' || isNaN(score)) {
    return '0.00%'
  }
  return (score * 100).toFixed(2) + '%'
}

// 时间格式化
function formatDate(ts) {
  if (!ts) return ''
  if (typeof ts === 'string' && /^\d+$/.test(ts)) ts = parseInt(ts)
  if (typeof ts === 'number' && ts < 1e12) ts *= 1000
  const date = new Date(ts)
  return isNaN(date.getTime())
    ? '无效时间'
    : `${date.getFullYear()}年${(date.getMonth() + 1)
        .toString()
        .padStart(2, '0')}月${date.getDate().toString().padStart(2, '0')}日`
}

// ✅ 核心函数，统一判断来源类型和帧 ID
function parseSourceInfo(filePath, sourceId, frameId) {
  if (!filePath) return { source: '图像', frameId: '无' }

  // 优先使用后端返回的frame_id字段
  if (frameId !== undefined && frameId !== null) {
    // 处理frame_id可能是数组的情况
    if (Array.isArray(frameId)) {
      const frameIdStr = frameId.length > 0 ? frameId.join(', ') : '无'
      return { source: '视频', frameId: frameIdStr }
    } else {
      // frame_id是单个值
      return { source: '视频', frameId: String(frameId) }
    }
  }

  // 如果没有frame_id字段，则从文件路径中解析
  const match = filePath.match(/frame_(\d+)_?/)
  if (match && match[1]) {
    return { source: '视频', frameId: match[1] }
  }
  return { source: '图像', frameId: '无' }
}

// 拼接完整图片链接
function toFullImageUrl(path) {
  if (!path) return ''
  // 如果已经是完整的URL，直接返回
  if (/^https?:\/\//.test(path)) return path
  // 如果是相对路径，拼接BASE URL
  const normalizedPath = path.startsWith('/') ? path : '/' + path
  return IMAGE_BASE + normalizedPath
}

// 检查图片是否可加载
async function checkImageUrlValid(url) {
  try {
    const res = await fetch(url, { method: 'HEAD' })
    return res.ok
  } catch {
    return false
  }
}

// 获取上传区域提示文本
function getUploadText() {
  if (mode.value === 'insert') {
    return '拖拽或点击上传照片或视频'
  }
  if (searchType.value === 'image-search-image') {
    return '拖拽或点击上传要搜索的图片（图搜图片）'
  }
  if (searchType.value === 'image-search-video') {
    return '拖拽或点击上传要搜索的图片（图搜视频）'
  }
  return '拖拽或点击上传要搜索的图片'
}

// 设置搜索类型
function setSearchType(type) {
  searchType.value = type
  // 切换搜索类型时清空之前的结果
  parsedResult.value = null
  searchText.value = ''
  insertName.value = ''
  archiveName.value = ''
  // 清空上传的图片预览
  uploadedImageUrl.value = ''
}

// 处理文件变化（用于图片预览）
function handleFileChange(file) {
  if (file && file.raw) {
    // 创建图片预览URL
    uploadedImageUrl.value = URL.createObjectURL(file.raw)
  }
}

// 清除上传的图片
function clearUploadedImage() {
  uploadedImageUrl.value = ''
  parsedResult.value = null
}

// 处理文本搜索（按姓名查询）
async function handleTextSearch() {
  if (!searchText.value.trim()) {
    ElMessage.warning('请输入搜索文本')
    return
  }

  parsedResult.value = null
  imageValidMap.value = {}

  try {
    // 根据搜索类型选择不同的API接口
    let endpoint = ''
    if (searchType.value === 'name-search-image') {
      endpoint = '/api/v1/faces/search/name/image'
    } else if (searchType.value === 'name-search-video') {
      endpoint = '/api/v1/faces/search/name/video'
    } else {
      endpoint = '/api/v1/faces/search/name'
    }

    const res = await axios.get(`${API_BASE}${endpoint}`, {
      params: {
        name: searchText.value.trim()
      }
    })

    const results = res.data?.data?.matches || []

    if (results.length) {
      await Promise.all(
        results.map(async (item) => {
          const fullPath = toFullImageUrl(item.file_path)
          const valid = await checkImageUrlValid(fullPath)
          imageValidMap.value[fullPath] = valid
          item.file_path = fullPath
          // 转换数据格式以适配现有表格显示
          item.similarity = 1.0 // 精确匹配设为1.0
          item.score = 1.0 // 保持兼容性
          // 保留video_path字段用于视频播放
          if (item.video_path) {
            item.video_path = item.video_path
          }
        })
      )
    }

    parsedResult.value = { 
      ...res.data,
      data: {
        ...res.data.data,
        matches: results
      },
      query_face_detected: true,
      similar_faces_found: results.length
    }

    const validCount = results.filter(r => imageValidMap.value[r.file_path]).length
    const displayMediaType = searchType.value === 'name-search-image' ? '图片' : '视频'
    validCount
      ? ElMessage.success(`找到 ${validCount} 个匹配的${displayMediaType}结果`)
      : ElMessage.info(`未找到匹配的${displayMediaType}结果`)
  } catch (err) {
    console.error(err)
    ElMessage.error('搜索失败，请检查网络连接')
  }
}


// 处理上传逻辑
async function handleUpload({ file }) {
  parsedResult.value = null
  imageValidMap.value = {}

  const formData = new FormData()
  formData.append('file', file)

  try {
    let endpoint
    if (mode.value === 'insert') {
      // 插入模式：添加name参数和archive_name参数
      endpoint = '/api/v1/faces/insert'
      if (insertName.value.trim()) {
        formData.append('name', insertName.value.trim())
      }
      if (archiveName.value.trim()) {
        formData.append('archive_name', archiveName.value.trim())
      }
    } else {
      // 搜索模式：根据搜索类型选择不同的接口
      if (searchType.value === 'image-search-image') {
        endpoint = '/api/v1/faces/search/image'
      } else if (searchType.value === 'image-search-video') {
        endpoint = '/api/v1/faces/search/video'
      }
    }
    
    const res = await axios.post(`${API_BASE}${endpoint}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })

    const results = res.data?.data?.matches || []

    if (mode.value === 'search' && results.length) {
      await Promise.all(
        results.map(async (item) => {
          const fullPath = toFullImageUrl(item.file_path)
          const valid = await checkImageUrlValid(fullPath)
          imageValidMap.value[fullPath] = valid
          item.file_path = fullPath
          // 保留video_path字段用于视频播放
          if (item.video_path) {
            item.video_path = item.video_path
          }
        })
      )
    }

    parsedResult.value = { 
      ...res.data,
      data: {
        ...res.data.data,
        matches: results
      }
    }

    if (mode.value === 'search') {
      const validCount = results.filter(r => imageValidMap.value[r.file_path]).length
      const mediaType = searchType.value.includes('image') ? '图片' : '视频'
      validCount
        ? ElMessage.success(`找到 ${validCount} 个匹配的${mediaType}`)
        : ElMessage.warning(`未匹配到有效的${mediaType}`)
    } else {
      ElMessage.success('数据上传成功')
    }
  } catch (err) {
    console.error(err)
    ElMessage.error('服务器处理失败')
  }
}

// 判断是否为视频搜索
const isVideoSearch = computed(() => {
  return searchType.value === 'name-search-video' || searchType.value === 'image-search-video'
})

// 获取可搜索的人名列表
async function loadSearchableNames() {
  if (isLoadingNames.value) return
  
  try {
    isLoadingNames.value = true
    const response = await axios.get(`${API_BASE}/api/v1/faces/names`)
    
    if (response.data && response.data.data && response.data.data.names) {
      namesList.value = response.data.data.names.map(item => item.name)
      console.log(`已加载 ${response.data.data.total_names} 个人名`)
    } else {
      namesList.value = []
    }
  } catch (error) {
    console.error('获取人名列表失败:', error)
    ElMessage.error('获取人名列表失败，请稍后重试')
    namesList.value = []
  } finally {
    isLoadingNames.value = false
  }
}

// 展示 JSON 上传结果
const formattedJson = computed(() => {
  return JSON.stringify(parsedResult.value, null, 2)
})

// 按姓名删除人脸数据
async function handleDeleteByName() {
  if (!deleteTargetName.value.trim()) {
    ElMessage.warning('请输入要删除的姓名')
    return
  }

  try {
    await ElMessageBox.confirm(
      `确定要删除姓名为 "${deleteTargetName.value.trim()}" 的所有人脸数据吗？此操作不可恢复！`,
      '确认删除',
      {
        confirmButtonText: '确定删除',
        cancelButtonText: '取消',
        type: 'warning',
        confirmButtonClass: 'el-button--danger'
      }
    )

    isDeleting.value = true
    
    const response = await axios.delete(`${API_BASE}/api/v1/faces/name/${encodeURIComponent(deleteTargetName.value.trim())}`)
    
    if (response.data.success) {
      const deletedCount = response.data.data.deleted_count
      ElMessage.success(`成功删除 ${deletedCount} 条人脸数据`)
      deleteTargetName.value = ''
      // 重新加载人名列表
      await loadSearchableNames()
    } else {
      ElMessage.error(response.data.error || '删除失败')
    }
  } catch (error) {
    if (error !== 'cancel') {
      console.error('删除失败:', error)
      ElMessage.error('删除失败，请检查网络连接')
    }
  } finally {
    isDeleting.value = false
  }
}

// 清空所有数据
async function handleClearAll() {
  try {
    await ElMessageBox.confirm(
      '确定要清空数据库中的所有人脸数据吗？此操作将删除所有数据且不可恢复！',
      '危险操作确认',
      {
        confirmButtonText: '确定清空',
        cancelButtonText: '取消',
        type: 'error',
        confirmButtonClass: 'el-button--danger'
      }
    )

    // 二次确认
    await ElMessageBox.confirm(
      '这是最后一次确认！清空后所有人脸数据将永久丢失，您确定要继续吗？',
      '最终确认',
      {
        confirmButtonText: '我确定要清空',
        cancelButtonText: '取消',
        type: 'error',
        confirmButtonClass: 'el-button--danger'
      }
    )

    isClearing.value = true
    
    const response = await axios.delete(`${API_BASE}/api/v1/faces/clear`)
    
    if (response.data.success) {
      const deletedCount = response.data.data.deleted_count
      ElMessage.success(`成功清空数据库，删除了 ${deletedCount} 条记录`)
      deleteTargetName.value = ''
      namesList.value = []
      parsedResult.value = null
    } else {
      ElMessage.error(response.data.error || '清空失败')
    }
  } catch (error) {
    if (error !== 'cancel') {
      console.error('清空失败:', error)
      ElMessage.error('清空失败，请检查网络连接')
    }
  } finally {
    isClearing.value = false
  }
}

// 处理视频预览点击
async function handleVideoPreview(row) {
  try {
    console.log('点击视频预览，行数据:', row)
    
    // 显示对话框
    showVideoDialog.value = true
    currentVideoUrl.value = ''
    
    // 直接使用行数据中的video_path
    if (row.video_path) {
      console.log('使用行数据中的video_path:', row.video_path)
      currentVideoUrl.value = row.video_path
      return
    }
    
    // 如果行数据中没有video_path，则根据搜索类型调用API获取
    let endpoint = ''
    let params = {}
    
    if (searchType.value === 'name-search-video') {
      // 文搜视频：使用姓名查询
      endpoint = '/api/v1/faces/search/name/video'
      params.name = searchText.value.trim()
    } else if (searchType.value === 'image-search-video') {
      // 图搜视频：这种情况下应该已经有video_path了
      ElMessage.warning('未找到对应的视频文件路径')
      showVideoDialog.value = false
      return
    }
    
    if (endpoint) {
      console.log('调用API获取视频路径:', endpoint, params)
      const response = await axios.get(`${API_BASE}${endpoint}`, { params })
      const matches = response.data?.data?.matches || []
      
      // 找到与当前行匹配的结果
      const matchedItem = matches.find(item => item.id === row.id || item.file_path === row.file_path)
      
      if (matchedItem && matchedItem.video_path) {
        console.log('找到匹配的视频路径:', matchedItem.video_path)
        currentVideoUrl.value = matchedItem.video_path
      } else {
        console.log('未找到匹配的视频文件')
        ElMessage.warning('未找到对应的视频文件')
        showVideoDialog.value = false
      }
    }
  } catch (error) {
    console.error('获取视频路径失败:', error)
    ElMessage.error('获取视频失败，请稍后重试')
    showVideoDialog.value = false
  }
}

// 关闭视频对话框
function handleCloseVideo() {
  showVideoDialog.value = false
  currentVideoUrl.value = ''
  if (videoPlayer.value) {
    videoPlayer.value.pause()
  }
}

// 处理视频加载错误
function handleVideoError(event) {
  console.error('视频加载错误:', event)
  console.error('当前视频URL:', currentVideoUrl.value)
  
  // 检查是否已经尝试过H.264版本
  if (currentVideoUrl.value && !currentVideoUrl.value.includes('_h264')) {
    // 尝试加载H.264版本
    const h264Url = currentVideoUrl.value.replace(/(\.mp4)$/i, '_h264$1')
    console.log('尝试加载H.264版本:', h264Url)
    
    // 检查H.264版本是否存在
    fetch(h264Url, { method: 'HEAD' })
      .then(response => {
        if (response.ok) {
          console.log('找到H.264版本，切换播放')
          currentVideoUrl.value = h264Url
          ElMessage.success('已切换到兼容版本视频')
        } else {
          // H.264版本不存在，显示原始错误信息
          showOriginalVideoError()
        }
      })
      .catch(error => {
        console.error('检查H.264版本失败:', error)
        showOriginalVideoError()
      })
  } else {
    // 已经是H.264版本或URL为空，显示错误信息
    showOriginalVideoError()
  }
}

// 显示原始视频错误信息
function showOriginalVideoError() {
  if (currentVideoUrl.value) {
    fetch(currentVideoUrl.value, { method: 'HEAD' })
      .then(response => {
        if (response.ok) {
          ElMessage.error('视频文件存在但无法播放，可能是格式不支持或编码问题')
        } else {
          ElMessage.error(`视频文件不存在或无法访问 (HTTP ${response.status})`)
        }
      })
      .catch(error => {
        console.error('检查视频文件失败:', error)
        ElMessage.error('视频加载失败，请检查网络连接和视频文件是否存在')
      })
  } else {
    ElMessage.error('视频URL为空')
  }
}

// 组件挂载时加载人名列表
onMounted(() => {
  loadSearchableNames()
})
</script>

<style scoped>
.face-search-container {
  padding: 32px;
  max-width: 1200px;
  margin: 20px auto;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  border-radius: 20px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.1);
  position: relative;
  overflow: hidden;
}

.face-search-container::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(255, 255, 255, 0.1);
  backdrop-filter: blur(10px);
  border-radius: 20px;
  z-index: 0;
}

.face-search-container > * {
  position: relative;
  z-index: 1;
}

.mode-switch {
  margin-bottom: 30px;
  display: flex;
  justify-content: center;
}

.mode-switch .el-radio-button__inner {
  background: rgba(255, 255, 255, 0.9);
  border: 2px solid rgba(255, 255, 255, 0.3);
  color: #333;
  font-weight: 600;
  padding: 12px 24px;
  border-radius: 25px;
  transition: all 0.3s ease;
}

.mode-switch .el-radio-button__original-radio:checked + .el-radio-button__inner {
  background: linear-gradient(45deg, #ff6b6b, #ee5a24);
  border-color: #ff6b6b;
  color: white;
  box-shadow: 0 8px 20px rgba(255, 107, 107, 0.3);
  transform: translateY(-2px);
}

.upload-area {
  border: 3px dashed rgba(64, 158, 255, 0.6);
  padding: 50px;
  text-align: center;
  background: rgba(255, 255, 255, 0.95);
  margin-bottom: 30px;
  border-radius: 20px;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  overflow: hidden;
}

.upload-area::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: linear-gradient(45deg, rgba(64, 158, 255, 0.05), rgba(54, 207, 201, 0.05));
  opacity: 0;
  transition: opacity 0.3s ease;
}

.upload-area:hover::before {
  opacity: 1;
}

.upload-area:hover {
  border-color: #409eff;
  transform: translateY(-5px);
  box-shadow: 0 15px 35px rgba(64, 158, 255, 0.2);
}

.upload-area .el-icon {
  font-size: 48px;
  margin-bottom: 15px;
  color: #409eff;
  transition: all 0.3s ease;
}

.upload-area:hover .el-icon {
  transform: scale(1.1);
  color: #337ecc;
}

.upload-area .el-upload__text {
  font-size: 16px;
  color: #666;
  font-weight: 500;
  position: relative;
  z-index: 1;
}

.result-area {
  padding: 25px;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 15px;
  overflow-x: auto;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
  backdrop-filter: blur(10px);
}

.result-area .el-table {
  border-radius: 10px;
  overflow: hidden;
}

.result-area .el-table th {
  background: linear-gradient(45deg, #f8f9fa, #e9ecef);
  color: #333;
  font-weight: 600;
  border: none;
}

.result-area .el-table td {
  border-color: #f1f3f4;
}

.result-area .el-table tr:hover {
  background: rgba(64, 158, 255, 0.05);
}

.upload-info {
  margin-top: 20px;
  white-space: pre-wrap;
  background: #fff;
  padding: 10px;
  border-radius: 5px;
}

.long-path {
  display: inline-block;
  max-width: 230px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.search-type-section {
  margin-bottom: 30px;
  background: rgba(255, 255, 255, 0.95);
  padding: 25px;
  border-radius: 15px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
}

.search-type-section .el-divider {
  margin: 0 0 20px 0;
}

.search-type-section .el-divider__text {
  background: transparent;
  color: #333;
  font-weight: 600;
  font-size: 16px;
}

.search-buttons {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 15px;
  margin-top: 20px;
}

.search-btn {
  min-width: 140px;
  height: 45px;
  font-size: 14px;
  font-weight: 600;
  border-radius: 22px;
  border: 2px solid #e1e8ed;
  background: white;
  color: #333;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  overflow: hidden;
}

.search-btn::before {
  content: '';
  position: absolute;
  top: 0;
  left: -100%;
  width: 100%;
  height: 100%;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.4), transparent);
  transition: left 0.5s;
}

.search-btn:hover::before {
  left: 100%;
}

.search-btn:hover {
  transform: translateY(-3px);
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15);
  border-color: #409eff;
}

.search-btn.el-button--primary {
  background: linear-gradient(45deg, #409eff, #36cfc9);
  border-color: #409eff;
  color: white;
  box-shadow: 0 8px 20px rgba(64, 158, 255, 0.3);
}

.search-btn.el-button--primary:hover {
  background: linear-gradient(45deg, #337ecc, #2db7b1);
  transform: translateY(-3px) scale(1.02);
  box-shadow: 0 12px 30px rgba(64, 158, 255, 0.4);
}

.text-search-area {
  background: rgba(255, 255, 255, 0.95);
  padding: 25px;
  border-radius: 15px;
  margin-bottom: 25px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
  backdrop-filter: blur(10px);
}

.search-input-container {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 20px;
}

.search-input {
  flex: 1;
}

.search-input .el-select {
  width: 100%;
}

.search-input .el-input__wrapper {
  border-radius: 25px;
  padding: 12px 20px;
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1);
  border: 2px solid #e1e8ed;
  transition: all 0.3s ease;
}

.search-input .el-input__wrapper:hover {
  border-color: #409eff;
  box-shadow: 0 6px 20px rgba(64, 158, 255, 0.2);
}

.search-input .el-input__wrapper.is-focus {
  border-color: #409eff;
  box-shadow: 0 6px 20px rgba(64, 158, 255, 0.3);
}

.refresh-btn {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.9);
  border: 2px solid #e1e8ed;
  color: #409eff;
  font-size: 16px;
  transition: all 0.3s ease;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.refresh-btn:hover {
  background: #409eff;
  color: white;
  border-color: #409eff;
  transform: rotate(180deg);
  box-shadow: 0 4px 12px rgba(64, 158, 255, 0.3);
}

.refresh-btn:active {
  transform: rotate(180deg) scale(0.95);
}

.search-submit-btn {
  width: 100%;
  height: 50px;
  font-size: 16px;
  font-weight: 600;
  border-radius: 25px;
  background: linear-gradient(45deg, #ff6b6b, #ee5a24);
  border: none;
  color: white;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  overflow: hidden;
}

.search-submit-btn::before {
  content: '';
  position: absolute;
  top: 0;
  left: -100%;
  width: 100%;
  height: 100%;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.3), transparent);
  transition: left 0.5s;
}

.search-submit-btn:hover::before {
  left: 100%;
}

.search-submit-btn:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 25px rgba(255, 107, 107, 0.4);
  background: linear-gradient(45deg, #ff5252, #d84315);
}

.search-submit-btn:active {
  transform: translateY(0);
}

.name-input-area {
  background: rgba(255, 255, 255, 0.95);
  padding: 25px;
  border-radius: 15px;
  margin-bottom: 25px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
  backdrop-filter: blur(10px);
}

.name-input-area .el-input__wrapper {
  border-radius: 25px;
  padding: 12px 20px;
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1);
  border: 2px solid #e1e8ed;
  transition: all 0.3s ease;
}

.name-input-area .el-input__wrapper:hover {
  border-color: #409eff;
  box-shadow: 0 6px 20px rgba(64, 158, 255, 0.2);
}

.name-input-area .el-input__wrapper.is-focus {
  border-color: #409eff;
  box-shadow: 0 6px 20px rgba(64, 158, 255, 0.3);
}

.name-input {
  font-size: 14px;
}

/* 数据管理区域样式 */
.manage-area {
  background: rgba(255, 255, 255, 0.95);
  padding: 25px;
  border-radius: 15px;
  margin-bottom: 25px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
  backdrop-filter: blur(10px);
}

.delete-by-name-section,
.clear-all-section {
  margin-bottom: 30px;
  padding: 20px;
  border-radius: 12px;
  border: 2px solid #f0f0f0;
  background: rgba(255, 255, 255, 0.8);
}

.delete-by-name-section h4,
.clear-all-section h4 {
  margin: 0 0 15px 0;
  color: #333;
  font-size: 16px;
  font-weight: 600;
}

.delete-input-container {
  display: flex;
  align-items: center;
  gap: 15px;
  margin-top: 15px;
}

.delete-name-input {
  flex: 1;
}

.delete-name-input .el-select {
  width: 100%;
}

.delete-name-input .el-input__wrapper {
  border-radius: 25px;
  padding: 12px 20px;
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1);
  border: 2px solid #e1e8ed;
  transition: all 0.3s ease;
}

.delete-name-input .el-input__wrapper:hover {
  border-color: #f56c6c;
  box-shadow: 0 6px 20px rgba(245, 108, 108, 0.2);
}

.delete-name-input .el-input__wrapper.is-focus {
  border-color: #f56c6c;
  box-shadow: 0 6px 20px rgba(245, 108, 108, 0.3);
}

.delete-btn {
  min-width: 180px;
  height: 45px;
  font-size: 14px;
  font-weight: 600;
  border-radius: 22px;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.delete-btn:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 20px rgba(245, 108, 108, 0.4);
}

.clear-all-section {
  border-color: #f56c6c;
  background: rgba(255, 245, 245, 0.8);
}

.clear-all-btn {
  width: 100%;
  height: 50px;
  font-size: 16px;
  font-weight: 600;
  border-radius: 25px;
  margin-top: 15px;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.clear-all-btn:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 25px rgba(245, 108, 108, 0.4);
}

/* 视频播放相关样式 */
.video-container {
  text-align: center;
  background: #000;
  border-radius: 8px;
  overflow: hidden;
}

.loading-container {
  text-align: center;
  padding: 40px;
  color: #666;
}

.loading-container .el-icon {
  font-size: 24px;
  margin-right: 8px;
}

/* 视频搜索时的播放按钮样式 */
.result-area .el-table-cell {
  position: relative;
}

.result-area .el-table-cell .el-image {
  position: relative;
}

.result-area .el-table-cell .el-image:hover {
  opacity: 0.8;
  transition: opacity 0.3s ease;
}

/* 图搜图左右布局样式 */
.upload-container {
  margin-bottom: 30px;
}

.image-search-layout {
  display: flex;
  gap: 20px;
  background: rgba(255, 255, 255, 0.95);
  padding: 25px;
  border-radius: 20px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
  backdrop-filter: blur(10px);
  align-items: stretch;
}

.upload-left {
  flex: 1;
  min-height: 300px;
  display: flex;
  flex-direction: column;
}

.upload-right {
  flex: 1;
  min-height: 300px;
  border: 2px dashed #e1e8ed;
  border-radius: 15px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(248, 249, 250, 0.8);
  transition: all 0.3s ease;
  box-sizing: border-box;
}

.upload-area-left {
  border: 3px dashed rgba(64, 158, 255, 0.6);
  padding: 40px 20px;
  text-align: center;
  background: rgba(255, 255, 255, 0.95);
  border-radius: 15px;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  overflow: hidden;
  height: 100%;
  min-height: 300px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
}

.upload-area-left::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: linear-gradient(45deg, rgba(64, 158, 255, 0.05), rgba(54, 207, 201, 0.05));
  opacity: 0;
  transition: opacity 0.3s ease;
}

.upload-area-left:hover::before {
  opacity: 1;
}

.upload-area-left:hover {
  border-color: #409eff;
  transform: translateY(-3px);
  box-shadow: 0 10px 25px rgba(64, 158, 255, 0.2);
}

.upload-area-left .el-icon {
  font-size: 48px;
  margin-bottom: 15px;
  color: #409eff;
  transition: all 0.3s ease;
}

.upload-area-left:hover .el-icon {
  transform: scale(1.1);
  color: #337ecc;
}

.upload-area-left .el-upload__text {
  font-size: 16px;
  color: #666;
  font-weight: 500;
  position: relative;
  z-index: 1;
}

.image-preview {
  width: 100%;
  height: 100%;
  position: relative;
  display: flex;
  flex-direction: column;
}

.image-preview .el-image {
  flex: 1;
  border-radius: 10px;
  overflow: hidden;
  margin-bottom: 10px;
}

.image-info {
  text-align: center;
  padding: 10px;
  background: rgba(255, 255, 255, 0.9);
  border-radius: 8px;
  margin-top: auto;
}

.image-info p {
  margin: 0 0 8px 0;
  color: #333;
  font-size: 14px;
  font-weight: 500;
}

.image-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #999;
  height: 100%;
}

.placeholder-icon {
  font-size: 48px;
  margin-bottom: 15px;
  color: #d1d5db;
}

.image-placeholder p {
  margin: 0;
  font-size: 14px;
  color: #999;
}

.upload-right:hover {
  border-color: #409eff;
  background: rgba(64, 158, 255, 0.05);
}

/* Element Plus 上传组件样式修复 */
.upload-left .el-upload {
  height: 100%;
  width: 100%;
}

.upload-left .el-upload .el-upload-dragger {
  height: 100%;
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border: none;
  background: transparent;
  padding: 0;
}

/* 响应式设计 */
@media (max-width: 768px) {
  .image-search-layout {
    flex-direction: column;
    gap: 15px;
  }
  
  .upload-left,
  .upload-right {
    min-height: 200px;
  }
  
  .upload-area-left {
    padding: 30px 20px;
  }
}
</style>
