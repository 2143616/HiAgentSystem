<template>
    <div class="page-header">
        <el-page-header :icon="null">
            <template #title>
              <span></span>
            </template>
            <template #content>
              <el-menu
              class="el-menu-demo"
              :router='true'
              :default-active="activeIndex"
              mode="horizontal"
              :ellipsis="false"
              @select="handleSelect"
              background-color="#409EFF"
              text-color="#FFF"
              active-text-color="#FFF">
                <!-- <el-menu-item index="/home/real-time">实时监控</el-menu-item> -->
                <!-- <el-menu-item index="/home/videotape">监控录像</el-menu-item> -->
                <!-- <el-menu-item index="/home/meeting-room">会议室监控</el-menu-item> -->
                <el-menu-item index="/home/video-detect">视频理解</el-menu-item>
                <el-menu-item index="/home/lmm-search">多模态检索</el-menu-item>
                <el-menu-item index="/home/test-agent">测试智能体 v1.0</el-menu-item>
                <el-menu-item index="/home/requirement-outline">徽商 DEMO</el-menu-item>
                <!-- <el-menu-item index="/home/system">系统管理</el-menu-item> -->
              </el-menu>
            </template>
            <template #extra>
              <el-menu
              class="el-menu-demo"
              :default-active="activeIndex"
              mode="horizontal"
              :ellipsis="false"
              @select="handleSelect"
              background-color="#409EFF"
              text-color="#FFF"
              active-text-color="#FFF">
                <el-sub-menu index="2" style="float: right">
                  <template #title>当前用户</template>
                  <el-menu-item index="2-1">切换用户</el-menu-item>
                  <el-menu-item index="2-2">退出</el-menu-item>
                </el-sub-menu>
              </el-menu>
            </template>
        </el-page-header>
    </div>
    <el-container class="container">
        <el-main>
            <router-view />
        </el-main>
    </el-container>
</template>

<script lang="ts" setup>
import { Menu as IconMenu, Message, Setting } from '@element-plus/icons-vue'
import { ref } from 'vue'
import { useRouter } from 'vue-router'
const activeIndex = ref('/')
const router = useRouter()

const handleSelect = (key: string, keyPath: string[]) => {
  console.log(key, keyPath)
  if (key === '2-1' || key === '2-2') {
    // Navigate to login page
    router.push('/login')
  }
}
</script>

<style scoped>
.container {
  height: 100%;
}
.page-header {
  height: 50px;
  color: #FFFFFF;
  background-color: #409EFF;
}
:deep(.el-menu) {
  height: 50px;
  border: none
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
</style>
