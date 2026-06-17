<template>
  <el-container>
    <el-aside width="20%">
      <Tree :treeData="treeData" @select-folder="handleSelectFolder" />
    </el-aside>
    <el-main>
      <VideoListShow :videos="videos" />
    </el-main>
  </el-container>
</template>

<script>
import Tree from './video_list.vue';
import VideoListShow from './video_list_show.vue';

export default {
  components: {
    Tree,
    VideoListShow,
  },
  data() {
    return {
      treeData: [],
      videos: [],
    };
  },
  created() {
    this.fetchTreeData();
  },
  methods: {
    fetchTreeData() {
      // 使用正确的路径获取 mp4 文件
      const videoFiles = import.meta.glob('/public/static/video_tape/**/*.mp4');
      // 打印 videoFiles 以调试文件获取情况
      // console.log('videoFiles:', videoFiles);
      // 构建树形结构
      const treeData = this.buildTree(videoFiles);
      // 设置 treeData
      this.treeData = treeData;
    },
    buildTree(files) {
      const tree = {};
      for (const path in files) {
        const parts = path.replace('/public/static/video_tape/', '').split('/');
        if (parts.length < 3) continue; // 确保目录结构有两级子目录
        const [firstLevel, secondLevel, ...rest] = parts;
        if (!tree[firstLevel]) {
          tree[firstLevel] = { name: firstLevel, subFolders: {} };
        }
        if (!tree[firstLevel].subFolders[secondLevel]) {
          tree[firstLevel].subFolders[secondLevel] = { name: secondLevel, files: [] };
        }
        tree[firstLevel].subFolders[secondLevel].files.push({
          name: rest.join('/'),
          path,
        });
      }
      return Object.values(tree).map(folder => this.flattenTree(folder));
    },
    flattenTree(node) {
      if (node.subFolders) {
        node.subFolders = Object.values(node.subFolders);
      }
      return node;
    },
    handleSelectFolder(folder) {
      this.videos = folder.files || [];
    },
  },
};
</script>

<style>
.el-container {
  height: 100vh;
}

.el-aside {
  background-color: #f2f2f2;
}

.el-main {
  padding: 20px;
}
</style>
