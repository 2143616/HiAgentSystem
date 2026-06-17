<template>
    <el-container class="container">
      <el-container>
        <el-main>
            <div class="main-content">
              <div class="video-rows">
                  <div class="video-row">
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src1,src2,src3,src4,src5,src6,src7,src8,src9])">
                      <videoPlay v-bind="options(src1)" />
                    </div>
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src2,src1,src3,src4,src5,src6,src7,src8,src9])">
                      <videoPlay v-bind="options(src2)" />
                    </div>
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src3,src1,src2,src4,src5,src6,src7,src8,src9])">
                      <videoPlay v-bind="options(src3)" />
                    </div>
                  </div>
                  <div class="video-row">
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src4,src1,src2,src3,src5,src6,src7,src8,src9])">
                      <videoPlay v-bind="options(src4)" />
                    </div>
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src5,src1,src2,src3,src4,src6,src7,src8,src9])">
                      <videoPlay v-bind="options(src5)" />
                    </div>
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src6,src1,src2,src3,src4,src5,src7,src8,src9])">
                      <videoPlay v-bind="options(src6)" />
                    </div>
                  </div>
                  <div class="video-row">
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src7,src1,src2,src3,src4,src5,src6,src8,src9])">
                      <videoPlay v-bind="options(src7)" />
                    </div>
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src8,src1,src2,src3,src4,src5,src6,src7,src9])">
                      <videoPlay v-bind="options(src8)" />
                    </div>
                    <div class="video-split"
                    @click="largeScreen('/large-screen', [src9,src1,src2,src3,src4,src5,src6,src7,src8])">
                      <videoPlay v-bind="options(src9)" />
                    </div>
                  </div>
              </div>

              <div class="data-count">
                <el-menu mode="horizontal" background-color="#545c64" text-color="#fff">
                    <el-menu-item> 异常数据查询 </el-menu-item>
                </el-menu>
                <br />
                <el-form :inline="true" :model="form" class="search">
                    <el-form-item label="开始时间" style="margin-left: 20px;">
                        <el-date-picker
                        v-model="form.startDate"
                        type="datetime"
                        >
                        </el-date-picker>
                    </el-form-item>
                    <el-form-item label="结束时间" style="margin-left: 20px;">
                        <el-date-picker
                        v-model="form.endDate"
                        type="datetime"
                        >
                        </el-date-picker>
                    </el-form-item>
                    <el-form-item label="查询目标" style="margin-left: 20px;">
                        <el-cascader
                        v-model="form.identity"
                        :options="identityOptions"
                        placeholder="请选择部门/姓名">
                        </el-cascader>
                    </el-form-item>
                    <el-form-item style="margin-left: 20px;">
                        <el-button @click="search" type="success" :icon="Search">搜索</el-button>
                        <el-button @click="reset" type="danger">重置</el-button>
                    </el-form-item>
                </el-form>
                <div v-if="showResults">
                    <el-table :data="tableData" style="height: 280px;">
                        <el-table-column prop="" label="" width="10"></el-table-column>
                        <el-table-column prop="name" label="姓名" width="80"></el-table-column>
                        <el-table-column prop="entryCount" label="进入次数" width="80"></el-table-column>
                        <el-table-column prop="totalTime" label="进入时长" width="100"></el-table-column>
                        <el-table-column prop="violationCount" label="违规次数" width="80"></el-table-column>
                    </el-table>
                </div>

              </div>
            </div>
        </el-main>

      </el-container>
    </el-container>
</template>

<script lang="ts" setup>

import { Menu as IconMenu, Message, Setting } from '@element-plus/icons-vue'

//路由传参 to video_split
import { useRouter } from 'vue-router'
const router = useRouter()

const largeScreen = (url:string, src_lis:list) => {
    console.log('largeScreen method is called with url:', url, 'and src_lis:', src_lis);
    router.replace({path: "/home/real-time" + url, query:{ src_lis }})
}

//定义播放源地址，初始化播放组件
import { reactive } from 'vue'
import 'vue3-video-play/style.css'
import { videoPlay } from 'vue3-video-play'

const src1 = "/static/video_info/cut1.mp4"
const src2 = "/static/video_info/cut2.mp4"
const src3 = "/static/video_info/cut3.mp4"
const src4 = "/static/video_info/cut4.mp4"
const src5 = "/static/video_info/cut5.mp4"
const src6 = "/static/video_info/cut6.mp4"
const src7 = "/static/video_info/cut7.mp4"
const src8 = "/static/video_info/cut8.mp4"
const src9 = "/static/video_info/cut9.mp4"

const options = (src:string) => reactive({
    width: '100%',
    height: '100%',
    muted: true, //静音
    autoPlay: true, //自动播放
    loop: true, //循环播放
    control: false, //是否显示控制器
    src: src, //视频源
})

import { ref } from 'vue';

// Model for the form
const form = ref({
  startDate: '',
  endDate: '',
  identity: [],
});
// Options for the cascader
const identityOptions = [
  {
    value: 'department1',
    label: '技术研发部',
    children: [
      { value: 'all', label: '全部' },
      { value: 'name0', label: '张三' },
      { value: 'name1', label: '李四' },
      // ... more names
    ]
  },
  {
    value: 'department2',
    label: '行业产品部',
    children: [
      { value: 'all', label: '全部' },
      { value: 'name0', label: '王五' },
      { value: 'name1', label: '赵六' },
      // ... more names
    ]
  },
  // ... more departments
];
const showResults = ref(false);
const tableData = ref([
    { name: '张三', entryCount: 5, totalTime: '2h 05min', violationCount: 1},
    { name: '李四', entryCount: 3, totalTime: '0h 45min', violationCount: 0},
    { name: '王五', entryCount: 4, totalTime: '1h 10min', violationCount: 2},
    { name: '赵六', entryCount: 3, totalTime: '0h 45min', violationCount: 1},
    { name: '汤姆', entryCount: 2, totalTime: '0h 20min', violationCount: 0},
    { name: '鲍勃', entryCount: 1, totalTime: '0h 15min', violationCount: 0},
    { name: '梅西', entryCount: 7, totalTime: '4h 20min', violationCount: 3},
    { name: 'C罗', entryCount: 6, totalTime: '2h 40min', violationCount: 1},
    { name: '科比', entryCount: 0, totalTime: '0h 0min', violationCount: 0},
    { name: '詹姆斯', entryCount: 3, totalTime: '0h 45min', violationCount: 2},
]);  // Add your table data here
const search = () => {
  // Handle the search logic here
  showResults.value = true;
};
const reset = () => {
  form.value.startDate = '';
  form.value.endDate = '';
  form.value.identity = [];
  showResults.value = false;
};

import VideoPlayer from './VideoPlayer.vue';

</script>

<style scoped>
.container {
  height: 100%;
}

.container .el-main {
  padding: 0;
  color: var(--el-text-color-primary);
  background: var(--el-color-primary-light-9);
}

/* 新增的样式 */
.main-content {
  display: flex; /* 使子元素横向排列 */
  justify-content: space-between; /* 在容器内均匀分布元素 */
  width: 100%;
}

.video-rows {
  width: 70%;
}

.data-count {
  width: 30%;
  color: var(--el-color-primary-light-9);
}

/* 保持其他样式不变 */
.video-row {
  display: flex;
  justify-content: space-between;
}

.video-split {
  width: 34%;
  height: 180px;
  box-shadow: var(--el-box-shadow-light);
  text-align: center;
  box-sizing: border-box;
  color: var(--el-text-color-primary);
}
</style>
