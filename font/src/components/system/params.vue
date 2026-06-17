<template>
  <div class="content">
    <div class="list">
      <el-descriptions class="margin-top" title="相机参数" :column="3" :size="size" border>
      </el-descriptions>
      <el-form :model=CameraForm label-width="120px">
        <el-form-item label="镜头视角">
            <el-slider v-model="value1" show-input max=360 step=10 />
        </el-form-item>
        <el-form-item label="亮度">
            <el-slider v-model="value2" show-input />
        </el-form-item>
        <el-form-item label="对比度">
            <el-slider v-model="value3" show-input />
        </el-form-item>
        <el-form-item label="饱和度">
            <el-slider v-model="value4" show-input />
        </el-form-item>
        <el-form-item label="输出帧率">
            <el-radio-group v-model="radio1">
                <el-radio label="1">25</el-radio>
                <el-radio label="2">30</el-radio>
                <el-radio label="3">60</el-radio>
            </el-radio-group>
        </el-form-item>
        <el-form-item label="" class="Options">
            <el-button type="success">确认</el-button>
            <el-button >重置</el-button>
        </el-form-item>
      </el-form>
      <el-descriptions class="margin-top" title="画面参数" :column="3" :size="size" border>
      </el-descriptions>
      <el-form :model=VideoForm label-width="120px">
          <el-form-item label="分辨率">
            <el-radio-group v-model="radio2">
                <el-radio label="1">360P</el-radio>
                <el-radio label="2">720P</el-radio>
                <el-radio label="3">1080P</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="画面帧率">
            <el-radio-group v-model="radio3">
                <el-radio label="1">25</el-radio>
                <el-radio label="2">30</el-radio>
                <el-radio label="3">60</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="分屏数量">
            <el-radio-group v-model="radio4">
                <el-radio label="1">4</el-radio>
                <el-radio label="2">9</el-radio>
                <el-radio label="3">16</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="" class="Options">
            <el-button type="success">确认</el-button>
            <el-button >重置</el-button>
          </el-form-item>
      </el-form>
      <el-descriptions class="margin-top" title="模型参数" :column="3" :size="size" border>
      </el-descriptions>
      <el-form :model=ModelForm label-width="120px">
        <el-form-item label="model_dir">
            <el-input v-model="input" placeholder="Please input" />
        </el-form-item>
        <el-form-item label="m_items_dir">
            <el-input v-model="input" placeholder="Please input" />
        </el-form-item>
        <el-form-item label="dataset_path">
            <el-input v-model="input" placeholder="Please input" />
        </el-form-item>
        <el-form-item label="GPU">
            <el-input-number v-model="num1" :min="0" :max="10" @change="handleChange" />
        </el-form-item>
        <el-form-item label="num_workers">
            <el-input-number v-model="num1" :min="0" :max="10" @change="handleChange" />
        </el-form-item>
        <el-form-item label="" class="Options">
            <el-button type="success">确认</el-button>
            <el-button >重置</el-button>
        </el-form-item>
      </el-form>
      <el-descriptions class="margin-top" title="监控录像存储参数" :column="3" :size="size" border>
      </el-descriptions>
      <el-form :model=VideoTapeForm label-width="120px">
        <el-form-item label="存储路径">
            <el-input v-model="input" placeholder="Please input" />
        </el-form-item>
        <el-form-item label="保留时间">
            <el-input-number v-model="num1" :min="0" :max="10" @change="handleChange" />天
        </el-form-item>
        <el-form-item label="清理频率">
            <el-radio-group v-model="radio1">
                <el-radio label="1">每周</el-radio>
                <el-radio label="2">每月</el-radio>
                <el-radio label="3">每季度</el-radio>
                <el-radio label="3">每年</el-radio>
            </el-radio-group>
        </el-form-item>
        <el-form-item label="" class="Options">
            <el-button type="success">确认</el-button>
            <el-button >重置</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script lang="ts" setup>
import { ref } from 'vue'
const value1 = ref([0, 360])
const radio1 = ref(1)
const num1 = ref(0)
</script>

<style scoped>
.content {
}
.list {
  margin: 40px 60px;
}
.el-input-number {
  margin: 0 40px;
}
.el-input {
  margin: 0 40px;
}
.el-slider {
  margin: 0 40px;
}
.el-radio {
  margin: 0 40px;
}
.Options {
  margin: 30px 40px;
}
</style>