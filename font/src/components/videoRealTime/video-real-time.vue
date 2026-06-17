<template>
    <el-container class="container">
      <el-container>
        <el-main>
          <el-tabs type="border-card">

            <el-tab-pane label="分屏监控" class="tabpane">
              <router-view />
            </el-tab-pane>

            <el-tab-pane label="入侵监测" class="tabpane">
              <div class="video-rows">
                    <div>
                      <videoPlay v-bind="options(src2)" />
                    </div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="实时测距" class="tabpane">
              <div class="video-rows">
                    <div>
                      <videoPlay v-bind="options(src3)" />
                    </div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="离岗监测" class="tabpane">
              <div class="video-rows">
                    <div>
                      <videoPlay v-bind="options(src4)" />
                    </div>
              </div>
            </el-tab-pane>

          </el-tabs>

        </el-main>

      </el-container>
    </el-container>
</template>

<script lang="ts" setup>
//路由传参 to video_all
import { useRouter } from 'vue-router'
const router = useRouter()
import { onMounted } from 'vue';
onMounted(() => {
  router.push({ path: '/home/real-time/small-screen' });
});


import MeetingRoom from './meeting_room.vue';
import { Menu as IconMenu, Message, Setting } from '@element-plus/icons-vue'

import VideoPlayer from './VideoPlayer.vue';

//定义播放源地址，初始化播放组件
import { reactive } from 'vue'
import 'vue3-video-play/style.css'
import { videoPlay } from 'vue3-video-play'

const src1 = "/static/video_info/split/cut1.mp4"
const src2 = "/static/video_info/split/cut2.mp4"
const src3 = "/static/video_info/split/cut3.mp4"
const src4 = "/static/video_info/split/cut4.mp4"

const options = (src:string) => reactive({
    width: '100%',
    height: '100%',
    muted: true, //静音
    autoPlay: true, //自动播放
    loop: true, //循环播放
    control: false, //是否显示控制器
    src: src, //视频源
})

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
.container .toolbar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 100%;
    right: 20px;
}
.tabpane{
    display: flex;
}
</style>
