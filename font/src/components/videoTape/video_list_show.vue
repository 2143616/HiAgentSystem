<template>
  <div class="video-list">
    <el-row :gutter="20">
      <el-col :span="8" v-for="video in videos" :key="video.name">
        <el-card @dblclick="playVideo(video.path)">
          <p>{{ video.name }}</p>
        </el-card>
      </el-col>
    </el-row>
    <el-dialog v-model="dialogVisible" width="50%" @open="onDialogOpen" @close="onDialogClose">
      <videoPlay v-bind="options(currentVideo)" />
      <template #footer>
        <div class="dialog-footer">
          <el-button @click="dialogVisible = false">Cancel</el-button>
          <el-button type="primary" @click="dialogVisible = false">Confirm</el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import { reactive } from 'vue';
import 'vue3-video-play/style.css';
import { videoPlay } from 'vue3-video-play';

export default {
  components: {
    videoPlay,
  },
  props: {
    videos: Array,
  },
  data() {
    return {
      currentVideo: null,
      dialogVisible: false,
    };
  },
  methods: {
    playVideo(path) {
      console.log('Double-click detected');
      console.log('Playing video:', path);
      const resolvedPath = path.replace('/public', ''); // 确保路径正确
      console.log('Resolved path:', resolvedPath);
      this.currentVideo = resolvedPath;
      this.dialogVisible = true;
      console.log('Dialog should be visible now');
    },
    options(src) {
      return reactive({
        width: '100%',
        height: '100%',
        muted: true,
        autoPlay: true,
        loop: true,
        control: false,
        src: src,
      });
    },
    onDialogOpen() {
      console.log('Dialog opened');
    },
    onDialogClose() {
      console.log('Dialog closed');
    },
  },
};
</script>

<style scoped>
.video-list {
  padding: 20px;
}

.el-card {
  cursor: pointer;
  text-align: center;
}

.dialog-footer {
  text-align: right;
}
</style>
