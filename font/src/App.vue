<template>
<div class="home">
    <router-view />
</div>
</template>

<script lang="ts" setup>
import { useRouter } from 'vue-router'
const router = useRouter()
router.push('/login')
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