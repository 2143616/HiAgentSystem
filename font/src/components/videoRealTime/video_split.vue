<template>
    <el-container class="container">
      <el-container>
        <el-aside width="200px">
          <div class="video-aside" @click="makeItMain(src1, src_lis)">
            <videoPlay v-bind="options(src1)" />
          </div>
          <div class="video-aside" @click="makeItMain(src2, src_lis)">
            <videoPlay v-bind="options(src2)" />
          </div>
          <div class="video-aside" @click="makeItMain(src3, src_lis)">
            <videoPlay v-bind="options(src3)" />
          </div>
          <div class="video-aside" @click="makeItMain(src4, src_lis)">
            <videoPlay v-bind="options(src4)" />
          </div>
        </el-aside>
        <el-main>
          <videoPlay v-bind="options(mainSrc)" />
        </el-main>
        <el-aside width="200px" @click="makeItMain(src5, src_lis)">
          <div class="video-aside">
            <videoPlay v-bind="options(src5)" />
          </div>
          <div class="video-aside" @click="makeItMain(src6, src_lis)">
            <videoPlay v-bind="options(src6)" />
          </div>
          <div class="video-aside" @click="makeItMain(src7, src_lis)">
            <videoPlay v-bind="options(src7)" />
          </div>
          <div class="video-aside" @click="makeItMain(src8, src_lis)">
            <videoPlay v-bind="options(src8)" />
          </div>
        </el-aside>
      </el-container>
    </el-container>
</template>

<script lang="ts" setup>
import { ref, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { videoPlay } from 'vue3-video-play'
import 'vue3-video-play/style.css'

const route = useRoute()
const mainSrc = ref('')
const src1 = ref('')
const src2 = ref('')
const src3 = ref('')
const src4 = ref('')
const src5 = ref('')
const src6 = ref('')
const src7 = ref('')
const src8 = ref('')
const src_lis = ref([])

watchEffect(() => {
    if (Array.isArray(route.query.src_lis)) {
        mainSrc.value = route.query.src_lis[0]
        src1.value = route.query.src_lis[1]
        src2.value = route.query.src_lis[2]
        src3.value = route.query.src_lis[3]
        src4.value = route.query.src_lis[4]
        src5.value = route.query.src_lis[5]
        src6.value = route.query.src_lis[6]
        src7.value = route.query.src_lis[7]
        src8.value = route.query.src_lis[8]
        src_lis.value = [mainSrc.value, src1.value, src2.value, src3.value, src4.value, src5.value, src6.value, src7.value, src8.value]
    }
})

const router = useRouter()
const makeItMain = (src:string, src_lis:string[]) => {
    router.replace({path: '/home/real-time/change', query:{ src, src_lis }})
}

//定义播放源地址，初始化播放组件
import { reactive } from 'vue'
import 'vue3-video-play/style.css'
import { videoPlay } from 'vue3-video-play'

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
.container .el-aside {
  color: var(--el-text-color-primary);
  background: var(--el-color-primary-light-7);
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
.video-aside {
  height: 125px;
  box-shadow: var(--el-box-shadow-light);
  text-align: center;
  box-sizing: border-box;
  color: var(--el-text-color-primary);
  background: var(--el-color-primary-light-8);
}
</style>
