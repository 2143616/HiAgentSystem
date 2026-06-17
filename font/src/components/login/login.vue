<template>
<div class="all">
  <el-card class="box-card">
    <template #header>
      <div class="card-header">
        <span>视频及多模态算法服务平台</span>
           <!-- <span>测试智能体系统</span> -->
      </div>
    </template>
    <div class="card-content">
      <el-form
      :label-position="top"
      label-width="80px"
      :model="loginDate">
        <el-form-item label="账号">
            <el-input placeholder="请输入账号" style="width:240px"/>
        </el-form-item>
        <el-form-item label="密码">
            <el-input placeholder="请输入密码" show-password style="width:240px"/>
        </el-form-item>
        <el-form-item>
            <el-button class="button" type="primary" style="width:240px" @click="login('/home')">登&nbsp;&nbsp;&nbsp;&nbsp;录</el-button>
        </el-form-item>
      </el-form>
    </div>
  </el-card>
</div>
</template>

<script lang="ts" setup>
import { useRouter } from 'vue-router'
const router = useRouter()
const login = (url:string) => {
  router.push({ path: url })
}
</script>

<style>
.all {
  display: flex;
  background-image: url("/public/static/img/back-ground.png");
  background-size: 100%;
  background-attachment: fixed;
}
.card-header {
  font-size: 16px;
  text-align: center;
  justify-content: space-between;
  align-items: center;
}
.box-card {
  width: 420px;
  margin: 160px auto;
}
</style>
