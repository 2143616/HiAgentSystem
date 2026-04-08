<template>
  <el-container class="container">
    <el-container>
      <el-main class="left-panel">
        <div class="video-split-1">
          上传图像
          <el-upload
            class="upload-demo"
            drag
            :before-upload="handleImageUpload"
            :on-remove="handleRemove"
            :file-list="fileList"
            multiple
            accept="image/*"
          >
            <el-icon class="el-icon--upload" style="height:210px;"><upload-filled /></el-icon>
            <div class="el-upload__text">
              拖拽文件到此处 或 <em>点击 上传</em>
            </div>
            <template #tip>
              <div class="el-upload__tip">
                单个文件大小不要超过 2 MB
              </div>
            </template>
          </el-upload>
          <div class="toolbar">
            <el-input
              v-model="taskDescription"
              placeholder="请输入任务描述"
              clearable
            />
            <el-select v-model="split" placeholder="请选择模式">
              <el-option label="Web" value="web"></el-option>
              <el-option label="Phone" value="phone"></el-option>
            </el-select>
            <el-input
              v-model="apiKey"
              placeholder="请输入 API Key"
              clearable
              show-password
            />
            <el-button type="primary" @click="submit">确认</el-button>
          </div>
          <!-- 显示上传的文件 -->
          <div v-if="uploadedImage" class="uploaded-image-container">
            <el-image
              :src="uploadedImage"
              alt="Uploaded Image"
              class="fixed-width-image"
              :preview-src-list="[uploadedImage]"
              fit="cover"
            />
          </div>
        </div>
      </el-main>
      <el-main class="right-panel">
        <div class="video-split-2">
          屏幕解析结果
          <div v-if="imageSrc" class="result-container">
            <!-- 显示后端返回的图像 -->
            <el-image
              :src="imageSrc0"
              alt="Result Image"
              class="fixed-width-image"
              :preview-src-list="[imageSrc0]"
              fit="cover"
            />
          最终结果
            <el-image
              :src="imageSrc"
              alt="Result Image"
              class="fixed-width-image"
              :preview-src-list="[imageSrc]"
              fit="cover"
            />
            <!-- 显示 推理时间和原因 
            <div v-if="inferenceTime" class="inference-time">
              推理时间: {{ inferenceTime }}
            </div>  -->
            <div v-if="reason" class="reason-container">
              <div class="reason-text">
                推理过程: {{ reason }}
              </div>
            </div>
            <!-- 操作按钮 -->
            <div class="button-group">
              <el-button type="primary" @click="downloadImage">下载处理后的图像</el-button>
              <el-button type="danger" @click="reset">重置</el-button>
            </div>
          </div>
          <el-empty v-else description="请上传图像并进行预测" />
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
const uploadedImage = ref(null); // 用于存储上传的图像的URL
const isNewImageUploaded = ref(false); // 新增变量，标记是否上传了新的图像
const imageSrc = ref(null); // 用于存储后端返回的图像(final)的URL
const imageSrc0 = ref(null); // 用于存储后端返回的图像(中间值)的URL
const elemDic = ref(null); // 用于存储后端返回的elem_dic
const boxDic = ref(null); // 用于存储后端返回的box_dic
const taskDescription = ref('');
const split = ref('web'); // 默认值为 'web'
const reason = ref(''); // 用于存储后端返回的 Reason
const inferenceTime = ref(''); // 用于存储推理时间
const apiKey = ref(''); // 用于存储 API Key

const handleImageUpload = (file: File) => {
  if (file.size > 5 * 1024 * 1024) {
    ElNotification.error({
      title: 'Error',
      message: '图像大小不能超过2MB',
    });
    return false;
  }
  const reader = new FileReader();
  reader.onload = (e) => {
    uploadedImage.value = e.target.result; // 更新上传的图像URL
    fileList.value = [{ name: file.name, url: e.target.result }];
    isNewImageUploaded.value = true; // 标记为上传了新的图像
  };
  reader.readAsDataURL(file);
  return false; // 阻止自动上传
};

const handleRemove = (file: File) => {
  uploadedImage.value = null; // 清空上传的图像URL
  fileList.value = [];
};

const submit = async () => {
  if (!uploadedImage.value) {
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

  if (!apiKey.value.trim()) {
    ElNotification.error({
      title: 'Error',
      message: 'API Key 不能为空',
    });
    return;
  }

  let mode = 0; // 默认模式为0
  let image_data = null;
  let parsed_image_data = null;
  let elem_dic = null;
  let box_dic = null;

  if (isNewImageUploaded.value) {
    // 如果上传了新图像，使用新图像进行推理
    image_data = uploadedImage.value.split(',')[1]; // 去掉data URL前缀
    parsed_image_data = null;
    mode = 0; // 设置模式为0
    ElNotification.info({
      title: 'Info',
      message: '正在使用新图像进行推理',
    });
  } else if (elemDic.value && boxDic.value) {
    // 如果没有上传新图像，使用上次的解析结果进行推理
    image_data = uploadedImage.value.split(',')[1]; // 去掉data URL前缀
    parsed_image_data = imageSrc0.value.split(',')[1];
    elem_dic = elemDic.value;
    box_dic = boxDic.value;
    mode = 1; // 设置模式为1
    ElNotification.info({
      title: 'Info',
      message: '正在使用上次的解析结果进行推理',
    });
  } else {
    ElNotification.error({
      title: 'Error',
      message: '请先上传图像或使用上次的解析结果',
    });
    return;
  }

  try {
    const response = await axios.post(API_CONFIG.GUI_AGENT_WEB, {
    //const response = await axios.post('http://192.168.0.80:30200/test_agent/v1/gui_agent', {
      mode: mode,
      image: image_data,
      parsed_image: parsed_image_data,
      elem_dic: elem_dic,
      box_dic: box_dic,
      task_description: taskDescription.value,
      split: split.value, // 传递 split 参数
      api_key: apiKey.value, // 传递 API Key
    });

    const data = response.data;
    imageSrc.value = `data:image/png;base64,${data.final_image}`; // 更新后端返回的图像URL
    imageSrc0.value = `data:image/png;base64,${data.process_image}`; // 更新后端返回的图像URL
    inferenceTime.value = data.inference_time; // 获取推理时间
    reason.value = data.action_lis[0]?.reason || ''; // 获取 Reason
    // 更新存储的解析结果
    elemDic.value = data.elem_dic;
    boxDic.value = data.box_dic;

    // 重置 isNewImageUploaded 为 false
    isNewImageUploaded.value = false;
  } catch (error) {
    ElNotification.error({
      title: 'Error',
      message: `请求失败: ${error.message}`,
    });
  }
};

const downloadImage = () => {
  if (!imageSrc.value) {
    ElNotification.error({
      title: 'Error',
      message: '没有可下载的图像',
    });
    return;
  }

  // 创建一个 a 标签并模拟点击以下载图像
  const link = document.createElement('a');
  link.href = imageSrc.value;
  link.download = 'processed_image.png'; // 设置下载文件的名称
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
};

const reset = () => {
  // 清除所有图像和状态
  uploadedImage.value = null;
  imageSrc.value = null;
  taskDescription.value = '';
  split.value = 'web'; // 重置 split 为默认值
  reason.value = ''; // 清空 Reason
  elemDic.value = null; // 清空存储的解析结果
  boxDic.value = null;
  fileList.value = [];
};
</script>

<style scoped>
.container {
  height: 100%;
}
.container .el-main {
  padding: 0;
  color: var(--el-text-color-primary);
}
.left-panel {
  background: var(--el-color-primary-light-9);
  box-shadow: var(--el-box-shadow-light);
}
.right-panel {
  background: var(--el-color-primary-light-7);
  box-shadow: var(--el-box-shadow-light);
}
.video-split-1, .video-split-2 {
  height: 100%;
  font-size: 22px;
  text-align: center;
  box-sizing: border-box;
}
.result-container {
  margin-top: 20px;
}
.toolbar {
  display: flex;
  justify-content: center;
  align-items: center;
  margin-top: 20px;
}
.uploaded-image-container {
  margin-top: 20px;
}
.fixed-width-image {
  width: 100%; /* 设置宽度为100%，与result-container一致 */
  height: auto; /* 自动调整高度以保持宽高比例 */
}
.button-group {
  margin-top: 20px;
  display: flex;
  justify-content: center;
  gap: 10px;
}
.reason-container {
  margin-top: 20px;
  text-align: center;
}
.reason-text {
  font-size: 20px; /* 设置字体大小 */
  color: #333; /* 设置字体颜色 */
  margin: 10px 0; /* 添加上下外边距 */
}
</style>
