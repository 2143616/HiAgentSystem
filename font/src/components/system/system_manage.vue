<template>
    <el-container class="container">
      <el-container>
        <el-aside>
          <el-menu
          class="el-menu-demo"
          :router='true'
          mode="vertical"
          @select="handleSelect"
          background-color="#FFF"
          text-color="#303133"
          active-text-color="#409EFF">
            <el-menu-item index="/home/system/user">用户管理</el-menu-item>
            <el-menu-item index="/home/system/params">参数设置</el-menu-item>
          </el-menu>
        </el-aside>
        <el-main>
            <router-view />
        </el-main>
      </el-container>
    </el-container>
</template>

<script lang="ts" setup>
import { Menu as IconMenu, Message, Setting } from '@element-plus/icons-vue';
import { ref } from 'vue'
const handleSelect = (key: string, keyPath: string[]) => {
  console.log(key, keyPath)
}
</script>

<style scoped>
.container {
  height: 100%;
}
.container .el-aside {
  width: 200px;
  height: 480px;
  color: #FFF;
  background: #FFF;
}
.container .el-main {
  padding: 0;
  color: var(--el-text-color-primary);
  background: #FFF;
}
</style>
