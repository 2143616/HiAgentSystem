<template>
  <el-container class="container">
    <el-container class="main-wrapper">
      <!-- 左侧面板：上传区域 -->
      <el-main class="left-panel">
        <div class="panel-content">
          <h2 class="panel-title">上传图像 (新版)</h2>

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
              v-model="task"
              type="textarea"
              placeholder="请输入任务描述"
              :rows="4"
              maxlength="250"
              show-word-limit
              clearable
            />
          </div>

          <!-- 提交按钮 -->
          <div class="button-section">
            <el-button type="primary" @click="submit" class="submit-btn" :loading="loading">分析 (新版)</el-button>
          </div>
        </div>
      </el-main>

      <!-- 右侧面板：结果展示 -->
      <el-main class="right-panel">
        <div class="panel-content">
          <h2 class="panel-title">分析结果</h2>

          <!-- 结果内容 -->
          <div v-if="imageSrc" class="result-container">
            <!-- 最终结果 -->
            <div class="result-item">
              <h4 class="result-label">结果图像</h4>
              <el-image
                :src="imageSrc"
                :preview-src-list="[imageSrc]"
                fit="cover"
              />
            </div>

            <!-- 操作按钮 -->
            <div class="result-actions">
              <el-button type="primary" @click="downloadResultImage" size="small">下载结果</el-button>
              <el-button @click="reset" size="small">重置</el-button>
            </div>
          </div>

          <!-- 空状态 -->
          <div v-else class="empty-state">
            <p>{{ loading ? '正在分析中...' : '等待分析...' }}</p>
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
const serverImagePath = ref('');
const imageSrc = ref<string | null>(null);
const task = ref('');
const loading = ref(false);

const drawResult = (base64Image: string, coordinates: number[]) => {
  return new Promise<string>((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement('canvas');
      canvas.width = img.width;
      canvas.height = img.height;
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        reject(new Error('无法获取 Canvas Context'));
        return;
      }
      ctx.drawImage(img, 0, 0);
      
      // 坐标归一化到 [0, 1]，直接乘以对应宽高即可
      const x = coordinates[0] * img.width;
      const y = coordinates[1] * img.height;
      
      // 绘制红框
      const size = Math.min(img.width, img.height) * 0.05; 
      ctx.strokeStyle = '#ff0000';
      ctx.lineWidth = Math.max(2, Math.min(img.width, img.height) * 0.005);
      ctx.strokeRect(x - size/2, y - size/2, size, size);
      
      // 绘制中心点
      ctx.fillStyle = '#ff0000';
      ctx.beginPath();
      ctx.arc(x, y, ctx.lineWidth * 1.5, 0, Math.PI * 2);
      ctx.fill();
      
      resolve(canvas.toDataURL('image/png'));
    };
    img.onerror = () => reject(new Error('图像加载失败'));
    img.src = base64Image;
  });
};

const handleImageUpload = async (file: File) => {
  if (file.size > 4 * 1024 * 1024) {
    ElNotification.error({
      title: '错误',
      message: '图像大小不能超过4MB',
    });
    return false;
  }

  // 本地预览
  const reader = new FileReader();
  reader.onload = (e) => {
    uploadedImage.value = e.target?.result as string;
    fileList.value = [{ name: file.name, url: e.target?.result as string }];
  };
  reader.readAsDataURL(file);

  // 上传
  const formData = new FormData();
  formData.append('file', file);
  formData.append('path', 'gui_agent');

  try {
    const { data: res } = await axios.post(API_CONFIG.FILE_UPLOAD, formData);
    if (res.success && res.full_path) {
      serverImagePath.value = res.full_path;
      ElNotification.success({ title: '成功', message: '图像已上传到服务器' });
    } else {
      ElNotification.error({ title: '错误', message: res.error || '上传失败' });
    }
  } catch (error: any) {
    ElNotification.error({ title: '错误', message: `上传失败: ${error.message}` });
  }

  return false;
};

const handleRemove = () => {
  uploadedImage.value = null;
  fileList.value = [];
};

const submit = async () => {
  if (!serverImagePath.value) {
    ElNotification.error({
      title: '错误',
      message: '请先上传图像',
    });
    return;
  }

  if (!task.value.trim()) {
    ElNotification.error({
      title: '错误',
      message: '请输入任务描述',
    });
    return;
  }

  loading.value = true;
  try {
    const response = await axios.post(API_CONFIG.GUI_AGENT_V2, {
      image: serverImagePath.value,
      task: task.value,
    });

    const result = response.data.data;
    if (result && result.coordinates && result.coordinates.length >= 2) {
      // 使用坐标反算并绘制
      const resultImage = await drawResult(uploadedImage.value!, result.coordinates);
      imageSrc.value = resultImage;
      ElNotification.success({
        title: '成功',
        message: '分析完成',
      });
    } else if (result && result.image) {
      imageSrc.value = `data:image/png;base64,${result.image}`;
      ElNotification.success({
        title: '成功',
        message: '分析完成',
      });
    } else {
        // 尝试兼容旧版格式或直接显示
        const base64Img = result.final_image || result.image || result;
        if (typeof base64Img === 'string' && base64Img.length > 100) {
             imageSrc.value = `data:image/png;base64,${base64Img}`;
        } else {
             ElNotification.warning({
                title: '提示',
                message: '接口返回数据格式异常',
            });
        }
    }
  } catch (error: any) {
    ElNotification.error({
      title: '错误',
      message: `请求失败: ${error.message}`,
    });
  } finally {
    loading.value = false;
  }
};

const downloadResultImage = () => {
  if (!imageSrc.value) return;
  const link = document.createElement('a');
  link.href = imageSrc.value;
  link.download = 'result_v2.png';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
};

const reset = () => {
  uploadedImage.value = null;
  serverImagePath.value = '';
  imageSrc.value = null;
  task.value = '';
  fileList.value = [];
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
  gap: 10px;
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
  font-size: 14px;
  font-weight: 600;
  margin: 0 0 5px 0;
  color: #303133;
  padding-bottom: 3px;
  border-bottom: 1px solid #e4e7eb;
}

.result-item :deep(.el-image) {
  max-height: 500px;
  width: 100%;
}

/* 操作按钮 */
.result-actions {
  display: flex;
  gap: 10px;
  margin-top: 10px;
  flex-shrink: 0;
}

.result-actions :deep(.el-button) {
  flex: 1;
}

/* 空状态 */
.empty-state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 200px;
  color: #909399;
  font-size: 14px;
  flex: 1;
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
</style>
