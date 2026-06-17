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
                <el-menu-item index="/home/requirement-outline/generate">需求大纲生成</el-menu-item>
                <el-menu-item index="/home/requirement-outline/defect-recommendation">缺陷推荐</el-menu-item>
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
import { ref, watchEffect } from 'vue'
import { useRouter, useRoute } from 'vue-router'

const activeIndex = ref('/')
const router = useRouter()
const route = useRoute()

watchEffect(() => {
  activeIndex.value = route.path
})

const handleSelect = (key: string, keyPath: string[]) => {
  console.log(key, keyPath)
}
</script>

<style scoped>
.container {
  height: auto;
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
  background: #f5f7fa;
}
</style>
