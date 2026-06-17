<template>
  <el-container class="container">
    <!-- 内容区域 -->
    <div class="middle-section">
      <!-- 二级 Tab -->
      <el-tabs
        v-model="selectedType"
        type="border-card"
        class="tab-selector"
        @tab-click="onTypeChange"
      >
        <el-tab-pane label="运维视频异常识别" name="abnormal" />
        <el-tab-pane label="行为识别" name="action" v-if="false" />
        <el-tab-pane label="异常识别" name="behavior1" v-if="false" />
        <el-tab-pane label="火焰识别" name="behavior2" v-if="false" />
        <el-tab-pane label="人脸识别" name="behavior3" v-if="false" />

              
        <!-- 可以继续扩展更多项 -->
      </el-tabs>

      <!-- 主体内容区域（上传 + 结果） -->
      <div class="main-content">
        <!-- 上传区域 -->
        <div class="upload-section">
          <p class="section-title">上传视频</p>
          <el-upload
            class="upload-demo"
            drag
            :http-request="uploadRequest"
            multiple
            :show-file-list="false"
          >
            <el-icon class="el-icon--upload" style="font-size: 60px;">
              <UploadFilled />
            </el-icon>
            <div class="el-upload__text">
              拖拽文件到此处 或 <em>点击上传</em>
            </div>
            <template #tip>
              <div class="el-upload__tip">单个文件大小不要超过 100 MB</div>
            </template>
          </el-upload>
        </div>

        <!-- 预测结果 -->
        <div class="result-section">
          <p class="section-title">预测结果</p>
          <!-- 图像 -->
          <div v-if="predictedImage">
            <img :src="predictedImage" class="result-image" alt="识别结果图像" />
          </div>
          <!-- JSON -->
          <div v-if="predictionResult" class="result-json">
            <pre>{{ predictionResult }}</pre>
          </div>
          <!-- 无内容时 -->
          <el-empty
            v-if="!predictedImage && !predictionResult"
            description="请上传视频获取结果"
          />
        </div>
      </div>
    </div>
  </el-container>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'

// 当前选中的识别类型
const selectedType = ref('abnormal')

// 识别返回内容
const predictionResult = ref('')
const predictedImage = ref('')

// 类型切换
const onTypeChange = (tab: any) => {
  console.log('切换识别类型:', tab.name)
}

// 自定义上传函数
const uploadRequest = async (options: any) => {
  const formData = new FormData()
  formData.append('file', options.file)
  formData.append('type', selectedType.value)

  try {
    const response = await axios.post(
      'http://192.168.0.80:13004/cv/video_detect',
      formData,
      {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      }
    )
    ElMessage.success('上传成功！识别处理中...')
    const res = response.data

    predictedImage.value = res.image ?? ''
    const { image, ...rest } = res
    predictionResult.value = JSON.stringify(rest, null, 2)
  } catch (err) {
    ElMessage.error('上传失败，请检查接口和文件格式')
    predictedImage.value = ''
    predictionResult.value = ''
  }
}
</script>

<style scoped>
/* 页面容器 */
.container {
  width: 100vw;
  min-height: 100vh;
  margin: 0;
  padding: 0;
  background-color: #eaf2fd;
}

/* 中部布局区域 */
.middle-section {
  display: flex;
  flex-direction: column;
  width: 100%;
  box-sizing: border-box;
  padding: 0;
}

/* Tabs 区域，减少下方空白 */
.tab-selector {
  width: 100%;
  overflow-x: auto;
  white-space: nowrap;
  padding: 0;
  margin: 0;
  margin-bottom: 8px; /* ✅ 之前是默认间距，加一点点间距即可 */
}

/* Tabs 项基本样式 */
::v-deep(.el-tabs__item) {
  display: inline-block;
  min-width: 130px;
  max-width: 200px;
  text-align: center;
  white-space: normal;
  height: 48px;
  line-height: 48px; /* 让文字垂直居中 */
  padding: 0 12px;
  white-space: nowrap;
}

/* Tabs 样式清理冗余 */
::v-deep(.el-tabs--border-card) {
  border: none !important;
  background-color: transparent !important;
}

/* 当前激活 tab 样式优化 */
::v-deep(.el-tabs__item.is-active) {
  background-color: transparent !important;
  font-weight: bold;
  border-bottom: 2px solid #409EFF;
}

/* 主体内容区域优化：缩小横向间距 + 顶部内边距 */
.main-content {
  display: flex;
  justify-content: space-between;
  width: 100%;
  gap: 9px;            /* ✅ 缩小左右两栏间距 */
  padding: 5px 20px;   /* ✅ 减小顶部和两边内边距 */
  box-sizing: border-box;
}

/* 左右两栏宽度加大一点靠近中线 */
.upload-section,
.result-section {
  width: 49.5%;         /* ✅ 从 48% → 49.5%，靠近中线 */
  min-height: 450px;
  background: #fff;
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  text-align: center;
  box-shadow: var(--el-box-shadow-light);
  padding: 20px;
  overflow: hidden;
}

/* 上传图标样式 */
.upload-demo .el-icon--upload {
  font-size: 60px;
  color: #999;
}

/* 上传标题 / 结果标题 */
.section-title {
  font-size: 18px;
  font-weight: bold;
  margin-bottom: 15px;
  text-align: center;
}

/* 结果图像最大宽高限制，避免撑大布局 */
.result-image {
  max-width: 100%;
  max-height: 280px;
  border-radius: 8px;
  border: 1px solid #ccc;
  margin: 0 auto 20px auto;
  object-fit: contain;
}

/* JSON 展示样式 */
.result-json pre {
  text-align: left;
  font-size: 14px;
  background-color: #f6f8fa;
  padding: 10px;
  border-radius: 6px;
  overflow-x: auto;
  max-height: 220px;
}

/* Tabs 滚动条样式 */
.tab-selector::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background-color: #f0f6ff;
  border: none;
}

</style>
