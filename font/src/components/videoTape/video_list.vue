<template>
  <el-tree
    :data="treeData"
    :props="defaultProps"
    @node-click="handleNodeClick"
  >
  </el-tree>
</template>

<script>
export default {
  props: {
    treeData: Array,
  },
  data() {
    return {
      defaultProps: {
        children: 'subFolders',
        label: 'name',
      },
    };
  },
  methods: {
    handleNodeClick(data) {
      if (!data.subFolders || data.subFolders.length === 0) {
        this.$emit('select-folder', data);
      }
    },
  },
};
</script>

<style scoped>
.el-tree {
  width: 100%;
}
</style>
