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
                <el-menu-item index="/home/test-agent/demand-list">需求文档解析</el-menu-item>
                <el-menu-item index="/home/test-agent/test-point">测试点生成</el-menu-item>
                <el-menu-item index="/home/test-agent/test-case">测试用例生成</el-menu-item>
                <el-menu-item index="/home/test-agent/test-message">报文数据生成</el-menu-item>
                <div class="menu-divider" aria-hidden="true"></div>
                <el-menu-item index="/home/test-agent/task-split">UI脚本步骤拆解</el-menu-item>
              <el-menu-item index="/home/test-agent/case-split">测试用例拆解</el-menu-item>
              <el-menu-item index="/home/test-agent/gui-agent">UI自动化导航</el-menu-item>
              <el-menu-item index="/home/test-agent/execute-judge">执行结果判定</el-menu-item>
              <div class="menu-divider" aria-hidden="true"></div>
              <el-menu-item index="/home/test-agent/test-result-report">测试结果分析</el-menu-item>
              <div class="menu-divider" aria-hidden="true"></div>
                <el-menu-item index="/home/test-agent/kb-chat">智能测试助手</el-menu-item>
              </el-menu>
            </template>
        </el-page-header>
    </div>
    <div v-if="isGuiAgentPath" class="sub-nav-bar">
      <el-menu
        :router="true"
        :default-active="activeIndex"
        mode="horizontal"
        class="sub-menu"
        :ellipsis="false"
        background-color="#f0f2f5"
        text-color="#606266"
        active-text-color="#409EFF"
      >
        <el-menu-item index="/home/test-agent/gui-agent">旧版</el-menu-item>
        <el-menu-item index="/home/test-agent/gui-agent-v2">新版</el-menu-item>
      </el-menu>
    </div>
    <el-container class="container">
        <el-main>
            <router-view />
        </el-main>
    </el-container>
</template>

<script lang="ts" setup>
import { Menu as IconMenu, Message, Setting } from '@element-plus/icons-vue'
import { ref, watchEffect, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
const activeIndex = ref('/')
const router = useRouter()
const route = useRoute()

const isGuiAgentPath = computed(() => {
  return route.path === '/home/test-agent/gui-agent' || route.path === '/home/test-agent/gui-agent-v2'
})

watchEffect(() => {
  activeIndex.value = route.path
})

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
.sub-nav-bar {
  height: 40px;
  background-color: #f0f2f5;
  border-bottom: 1px solid #dcdfe6;
  display: flex;
  justify-content: flex-start;
  padding-left: 20px;
}
.sub-menu {
  height: 40px !important;
  border: none !important;
}
.sub-menu :deep(.el-menu-item) {
  height: 40px !important;
  line-height: 40px !important;
  font-size: 13px;
}
.menu-divider {
  display: inline-block;
  align-self: center;
  width: 0;
  height: 13px; /* 缩短，与左侧竖线视觉一致 */
  border-left: 1px solid rgba(255, 255, 255, 0.85); /* 与最左侧竖线风格一致 */
  margin: 0 12px;
  pointer-events: none;
}
</style>

