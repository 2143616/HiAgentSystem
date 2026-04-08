<template>
  <el-container class="container">
    <el-container class="main-wrapper">
      <!-- 左侧面板：上传区域 -->
      <el-main class="left-panel">
        <div class="panel-content">
          <h2 class="panel-title">上传图像</h2>

          <!-- 主图像上传 -->
          <div class="upload-main-section">
            <el-upload
              class="upload-demo"
              drag
              :before-upload="handleImageUpload"
              :on-remove="handleRemove"
              :file-list="fileList"
              accept="image/*"
            >
              <el-icon class="upload-icon"><upload-filled /></el-icon>
              <div class="upload-text">拖拽或点击上传</div>
              <template #tip>
                <div class="upload-tip">jpg、png等格式，不超过4MB</div>
              </template>
            </el-upload>
          </div>

          <!-- 已上传图像预览 -->
          <div v-if="uploadedImage" class="image-preview">
            <el-image
              :src="uploadedImage"
              :preview-src-list="[uploadedImage]"
              fit="cover"
            />
          </div>

          <!-- 任务描述 -->
          <div class="input-group">
            <label class="input-label">任务 <span class="required">*</span></label>
            <el-input
              v-model="taskDescription"
              type="textarea"
              placeholder="描述任务"
              :rows="4"
              maxlength="250"
              show-word-limit
              clearable
            />
          </div>

          <!-- 参考图像 -->
          <div class="input-group">
            <label class="input-label">参考图(最多3)</label>
            <el-upload
              class="upload-extra"
              drag
              :before-upload="handleExtraImageUpload"
              :on-remove="handleExtraImageRemove"
              :file-list="extraFileList"
              multiple
              accept="image/*"
              :limit="3"
            >
              <el-icon class="upload-icon-small"><upload-filled /></el-icon>
              <div class="upload-text-small">拖拽上传</div>
              <template #tip>
                <div class="upload-tip">最多3个，单个4MB</div>
              </template>
            </el-upload>
            <!-- 已上传的参考图预览 -->
            <div v-if="extraFileList.length > 0" class="extra-preview">
              <div v-for="(file, idx) in extraFileList" :key="idx" class="extra-thumb">
                <img :src="file.url" :alt="`参考图${idx + 1}`" />
              </div>
            </div>
          </div>

          <!-- 补充说明 -->
          <div class="input-group">
            <label class="input-label">补充说明</label>
            <el-input
              v-model="extraText"
              type="textarea"
              placeholder="补充"
              :rows="4"
              maxlength="150"
              show-word-limit
              clearable
            />
          </div>

          <!-- 提交按钮 -->
          <div class="button-section">
            <el-button type="primary" @click="submit" class="submit-btn">分析</el-button>
          </div>
        </div>
      </el-main>

      <!-- 右侧面板：结果展示 -->
      <el-main class="right-panel">
        <div class="panel-content">
          <h2 class="panel-title">分析结果</h2>

          <!-- 结果内容 -->
          <div v-if="imageSrc" class="result-container">
            <!-- 处理过程 -->
            <div class="result-item">
              <h4 class="result-label">过程</h4>
              <el-image
                :src="imageSrc0"
                :preview-src-list="[imageSrc0]"
                fit="cover"
              />
            </div>

            <!-- 最终结果 -->
            <div class="result-item">
              <h4 class="result-label">结果</h4>
              <el-image
                :src="imageSrc"
                :preview-src-list="[imageSrc]"
                fit="cover"
              />
            </div>

            <!-- 操作按钮 -->
            <div class="result-actions">
              <el-button type="primary" @click="downloadProcessImage" size="small">下载过程</el-button>
              <el-button type="primary" @click="downloadResultImage" size="small">下载结果</el-button>
              <el-button @click="reset" size="small">重置</el-button>
            </div>
          </div>

          <!-- 空状态 -->
          <div v-else class="empty-state">
            <p>等待分析...</p>
          </div>
        </div>
      </el-main>
    </el-container>
  </el-container>
</template>

<script lang="ts" setup>
import { ref } from 'vue';
import axios from 'axios';
import { ElNotification } from 'element-plus';
import { UploadFilled } from '@element-plus/icons-vue';
import { API_CONFIG } from '../../api/config';

const fileList = ref([]);
const uploadedImage = ref<string | null>(null);
const isNewImageUploaded = ref(false);
const serverImagePath = ref('');
const imageSrc = ref<string | null>(null);
const imageSrc0 = ref<string | null>(null);
const boxDic = ref<any>(null);
const taskDescription = ref('');
const extraFileList = ref([]);
const extraImages = ref<string[]>([]);
const extraText = ref('');

const handleImageUpload = async (file: File) => {
  if (file.size > 4 * 1024 * 1024) {
    ElNotification.error({
      title: 'Error',
      message: '图像大小不能超过4MB',
    });
    return false;
  }

  // 先在本地预览
  const reader = new FileReader();
  reader.onload = (e) => {
    uploadedImage.value = e.target?.result as string;
    fileList.value = [{ name: file.name, url: e.target?.result as string }];
  };
  reader.readAsDataURL(file);

  // 然后上传获取路径
  const formData = new FormData();
  formData.append('file', file);
  formData.append('path', 'gui_agent');

  try {
    const { data: res } = await axios.post(API_CONFIG.FILE_UPLOAD, formData);
    if (res.success && res.full_path) {
      serverImagePath.value = res.full_path;
      isNewImageUploaded.value = true;
      ElNotification.success({ title: 'Success', message: '图像已上传到服务器' });
    } else {
      ElNotification.error({ title: 'Error', message: res.error || '上传失败' });
    }
  } catch (error: any) {
    ElNotification.error({ title: 'Error', message: `上传失败: ${error.message}` });
  }

  return false;
};

const handleRemove = () => {
  uploadedImage.value = null;
  fileList.value = [];
};

const handleExtraImageUpload = async (file: File) => {
  if (extraImages.value.length >= 3) {
    ElNotification.error({
      title: 'Error',
      message: '额外图像最多只能上传3个',
    });
    return false;
  }
  if (file.size > 4 * 1024 * 1024) {
    ElNotification.error({
      title: 'Error',
      message: '图像大小不能超过4MB',
    });
    return false;
  }

  // 本地预览
  const reader = new FileReader();
  reader.onload = (e) => {
    extraFileList.value.push({
      name: file.name,
      url: e.target?.result as string
    });
  };
  reader.readAsDataURL(file);

  // 上传
  const formData = new FormData();
  formData.append('file', file);
  formData.append('path', 'gui_agent');

  try {
    const { data: res } = await axios.post(API_CONFIG.FILE_UPLOAD, formData);
    if (res.success && res.full_path) {
      extraImages.value.push(res.full_path);
    }
  } catch (error: any) {
    ElNotification.error({ title: 'Error', message: `上传额外图失败: ${error.message}` });
  }

  return false;
};

const handleExtraImageRemove = (file: any) => {
  const index = extraFileList.value.indexOf(file);
  if (index > -1) {
    extraImages.value.splice(index, 1);
    extraFileList.value.splice(index, 1);
  }
};

const submit = async () => {
  if (!serverImagePath.value) {
    ElNotification.error({
      title: 'Error',
      message: '请先上传图像',
    });
    return;
  }

  if (!taskDescription.value.trim()) {
    ElNotification.error({
      title: 'Error',
      message: '请输入任务描述',
    });
    return;
  }

  try {
    const response = await axios.post(API_CONFIG.GUI_AGENT,{
      image: serverImagePath.value,
      task_description: taskDescription.value,
      extra_imgs: extraImages.value,
      extra_txt: extraText.value || null,
    });

    const result = response.data.data;
    console.log('接口返回数据:', result);
    // 将后端返回的URL转换为file_service可访问的格式
    // 后端返回: http://api.cv.dev.northking.net/test_agent_dev/v1/download/gui_agent/xxx.png
    // 需要转换为: http://192.168.0.87:50500/test_agent_dev/v1/download?path=gui_agent/xxx.png
    // 注意: file_service的BASE_DIR已经指向/data1/public/test_agent_file/dev，所以不需要加dev前缀
    const convertUrl = (url) => {
      if (!url) return url;
      // 提取路径部分 (test_agent_dev/v1/download/xxx/xxx.png)
      const match = url.match(/test_agent_dev\/v1\/download\/(.+)/);
      if (match) {
        const filePath = match[1]; // 直接使用路径，不再添加dev前缀
        return `http://192.168.0.87:50500/test_agent_dev/v1/download?path=${encodeURIComponent(filePath)}`;
      }
      return url;
    };
    imageSrc.value = convertUrl(result.final_image);
    imageSrc0.value = convertUrl(result.process_image);
    boxDic.value = result.box_dic;
    isNewImageUploaded.value = false;
  } catch (error: any) {
    ElNotification.error({
      title: 'Error',
      message: `请求失败: ${error.message}`,
    });
  }
};

const downloadProcessImage = () => {
  if (!imageSrc0.value) {
    ElNotification.error({
      title: 'Error',
      message: '没有可下载的过程图像',
    });
    return;
  }

  const link = document.createElement('a');
  link.href = imageSrc0.value;
  link.download = 'process_image.png';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
};

const downloadResultImage = () => {
  if (!imageSrc.value) {
    ElNotification.error({
      title: 'Error',
      message: '没有可下载的结果图像',
    });
    return;
  }

  const link = document.createElement('a');
  link.href = imageSrc.value;
  link.download = 'result_image.png';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
};

const reset = () => {
  uploadedImage.value = null;
  serverImagePath.value = '';
  imageSrc.value = null;
  imageSrc0.value = null;
  taskDescription.value = '';
  boxDic.value = null;
  fileList.value = [];
  extraFileList.value = [];
  extraImages.value = [];
  extraText.value = '';
};
</script>

<style scoped>
/* 容器 */
.container {
  height: 100%;
  background: #f5f7fa;
}

.main-wrapper {
  height: 100%;
  gap: 0;
  display: flex;
}

.container .el-main {
  padding: 0;
  overflow-y: auto;
  flex: 1;
  min-width: 0;
}

/* 面板 */
.left-panel {
  background: #ffffff;
  border-right: 1px solid #e4e7eb;
  flex: 1.2;
  min-width: 0;
}

.right-panel {
  background: #ffffff;
  flex: 1;
  min-width: 0;
}

.panel-content {
  padding: 20px;
  height: 100%;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}

/* 标题 */
.panel-title {
  font-size: 18px;
  font-weight: 600;
  margin: 0 0 10px 0;
  color: #303133;
  padding-bottom: 6px;
  border-bottom: 2px solid #409eff;
  flex-shrink: 0;
}

/* 上传区域 */
.upload-main-section {
  margin-bottom: 8px;
  flex-shrink: 0;
}

.upload-main-section :deep(.el-upload-dragger) {
  padding: 40px 20px;
  border-radius: 4px;
}

.upload-icon {
  font-size: 48px;
  color: #409eff;
  margin-bottom: 6px;
}

.upload-text {
  font-size: 16px;
  color: #606266;
}

.upload-tip {
  font-size: 13px;
  color: #909399;
}

/* 图像预览 */
.image-preview {
  margin-bottom: 8px;
  border-radius: 4px;
  overflow: hidden;
  max-height: 300px;
  flex-shrink: 0;
}

/* 输入组 */
.input-group {
  margin-bottom: 8px;
  flex-shrink: 0;
}

.input-label {
  display: block;
  font-size: 15px;
  font-weight: 500;
  margin-bottom: 3px;
  color: #303133;
}

.required {
  color: #f56c6c;
  margin-left: 2px;
}

.input-group :deep(.el-textarea__inner) {
  font-size: 14px;
  padding: 8px 12px;
  border-radius: 4px;
  line-height: 1.5;
}

/* 额外上传 */
.upload-extra :deep(.el-upload-dragger) {
  padding: 24px 16px;
  border-radius: 4px;
}

.upload-icon-small {
  font-size: 32px;
  color: #409eff;
  margin-bottom: 4px;
}

.upload-text-small {
  font-size: 14px;
  color: #606266;
}

/* 参考图预览 */
.extra-preview {
  margin-top: 6px;
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.extra-thumb {
  width: 80px;
  height: 80px;
  border-radius: 2px;
  overflow: hidden;
  border: 1px solid #e4e7eb;
  flex-shrink: 0;
}

.extra-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

/* 按钮 */
.button-section {
  display: flex;
  justify-content: center;
  margin-top: 8px;
  flex-shrink: 0;
}

.submit-btn {
  width: 100%;
  height: 44px;
  font-size: 16px;
  border-radius: 4px;
}

/* 结果 */
.result-container {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.result-item {
  border-radius: 4px;
  overflow: hidden;
  flex-shrink: 0;
}

.result-label {
  font-size: 10px;
  font-weight: 600;
  margin: 0 0 3px 0;
  color: #303133;
  padding-bottom: 2px;
  border-bottom: 1px solid #e4e7eb;
}

.result-item :deep(.el-image) {
  max-height: 100px;
  flex-shrink: 0;
}

/* 操作按钮 */
.result-actions {
  display: flex;
  gap: 4px;
  margin-top: 4px;
  flex-shrink: 0;
}

.result-actions :deep(.el-button) {
  flex: 1;
  height: 26px;
  font-size: 10px;
  padding: 0 6px;
}

/* 空状态 */
.empty-state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100px;
  color: #909399;
  font-size: 11px;
  flex: 1;
  min-height: 0;
}

/* 滚动条 */
.panel-content::-webkit-scrollbar {
  width: 4px;
}

.panel-content::-webkit-scrollbar-track {
  background: transparent;
}

.panel-content::-webkit-scrollbar-thumb {
  background: #d3d4d6;
  border-radius: 2px;
}

.panel-content::-webkit-scrollbar-thumb:hover {
  background: #b9bbbe;
}
</style>
