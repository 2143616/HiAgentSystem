<template>
    <el-container>
      <h1>{{src_lis}}</h1>
    </el-container>
</template>

<script lang="ts" setup>
import { useRoute } from 'vue-router'
const route = useRoute()
const mainSrc = route.query.src
const src_lis_old = route.query.src_lis
let src_lis = [mainSrc]
for(let i=0;i<src_lis_old.length;i++){
    if(mainSrc==src_lis_old[i]){
    }
    else{
        src_lis.push(src_lis_old[i])
    }
}

import { useRouter } from 'vue-router'
const router = useRouter()
router.replace({path: '/home/real-time/large-screen', query:{ src_lis }})

</script>

<style scoped>
</style>