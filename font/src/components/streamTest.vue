<template>
  <div>
    <img :src="imageUrl" />
  </div>
</template>

<script>
import axios from 'axios'

export default {
  data() {
    return {
      imageUrl: '',
    }
  },
  mounted() {
    // 定义一个定时器，每隔1秒更新图片流

  },
  created(){

      this.fetchImageStream()

  },
  methods: {
    fetchImageStream() {
        console.log("dddd");
      axios.get('http://localhost:5000/video_test/0', { responseType: 'arraybuffer' })
        .then(response => {
           console.log("dddd",response);
          const blob = new Blob([response.data], { type: 'image/jpg' })
          const url = URL.createObjectURL(blob)
          this.imageUrl = url


        })
        .catch(error =>{
         console.log(error)
        })
    }
  }
}
</script>
