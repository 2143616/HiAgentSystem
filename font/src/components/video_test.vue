<template>
  <div>
    <video ref="videoElement" controls></video>
  </div>
</template>

<script>
import { onMounted, ref } from 'vue'
import Hls from 'hls.js'

export default {
  setup() {
    const videoElement = ref(null)

    onMounted(() => {
      if(Hls.isSupported()) {
        const hls = new Hls()
        hls.loadSource('http://192.168.0.80:11000/hls/test_stream.m3u8') // 替换为你的HLS流的URL
        hls.attachMedia(videoElement.value)
        hls.on(Hls.Events.MANIFEST_PARSED, function() {
          videoElement.value.play()
        })
      } else if (videoElement.value.canPlayType('application/vnd.apple.mpegurl')) {
        videoElement.value.src = 'http://192.168.0.80:11000/hls/test_stream.m3u8' // 替换为你的HLS流的URL
        videoElement.value.addEventListener('loadedmetadata', function() {
          videoElement.value.play()
        })
      }
    })

    return {
      videoElement
    }
  }
}
</script>

<style scoped>
video {
  width: 100%;
  height: auto;
}
</style>
