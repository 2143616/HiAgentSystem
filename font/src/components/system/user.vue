<template>
  <div class="content">
    <div class="list">
      <el-descriptions class="margin-top" title="用户列表" :column="3" :size="size" border>
        <template #extra>
          <el-button type="primary" @click="dialogCreateVisible=true">新建用户</el-button>
          <el-dialog v-model="dialogCreateVisible" title="创建用户" center>
            <el-form :model="ruleForm" ref="ruleFormRef" :rules="rules" status-icon>
              <el-form-item label="用户名" :label-width="formLabelWidth">
                <el-input v-model="ruleForm.name" autocomplete="off" />
              </el-form-item>
              <el-form-item label="密码" :label-width="formLabelWidth">
                <el-input v-model="ruleForm.password" autocomplete="off" />
              </el-form-item>
              <el-form-item label="用户角色" :label-width="formLabelWidth">
                <el-select v-model="ruleForm.role" placeholder="User Role">
                    <el-option label="管理员" value="管理员" />
                    <el-option label="普通用户" value="普通用户" />
                </el-select>
              </el-form-item>
              <el-form-item>
              </el-form-item>
              <el-form-item label="" :label-width="formLabelWidth">
                <el-button @click="dialogCreateVisible=false" type="success">确认</el-button>
                <el-button @click="dialogCreateVisible=false" type="danger">取消</el-button>
              </el-form-item>
            </el-form>
          </el-dialog>
        </template>
      </el-descriptions>
      <el-table :data="tableData" style="width: 100%">
            <el-table-column label="创建时间" width="180">
              <template #default="scope">
                <div style="display: flex; align-items: center">
                  <el-icon><timer /></el-icon>
                  <span style="margin-left: 10px">{{ scope.row.date }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="用户名" width="180">
              <template #default="scope">
                <span style="margin-left:10px">{{ scope.row.name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="账户角色" width="180">
              <template #default="scope">
                  <el-tag>{{ scope.row.role }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="180">
              <template #default="scope">
                <el-button size="small" @click="handleEdit(scope.$index, scope.row)">编辑</el-button>
                <el-button size="small" type="danger" @click="dialogDeleteVisible=true">删除</el-button>
                <el-dialog v-model="dialogDeleteVisible" title="提示" width="30%" center>
                    <span>
                      确认永久删除该用户？
                    </span>
                  <template #footer>
                      <span class="dialog-footer">
                        <el-button type="primary" @click="dialogDeleteVisible=false">确认</el-button>
                        <el-button @click="dialogDeleteVisible=false">取消</el-button>
                      </span>
                  </template>
                </el-dialog>
              </template>
            </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script lang="ts" setup>
import { Timer } from '@element-plus/icons-vue'
interface User {
  date: string
  name: string
  address: string
}
const handleEdit = (index: number, row: User) => {
  console.log(index, row)
}
const handleDelete = (index: number, row: User) => {
  console.log(index, row)
}
const tableData: User[] = [
  {
    date: '2022-11-17',
    name: 'zhangSan',
    role: '管理员',
    address: 'No. 189, Grove St, Los Angeles',
  },
  {
    date: '2022-11-16',
    name: 'liSi',
    role: '普通用户',
    address: 'No. 189, Grove St, Los Angeles',
  },
  {
    date: '2022-11-15',
    name: 'wangWu',
    role: '普通用户',
    address: 'No. 189, Grove St, Los Angeles',
  },
  {
    date: '2022-11-14',
    name: 'zhaoLiu',
    role: '普通用户',
    address: 'No. 189, Grove St, Los Angeles',
  },
]

import { reactive, ref } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
const dialogCreateVisible = ref(false)
const dialogEditVisible = ref(false)
const dialogDeleteVisible = ref(false)
const formLabelWidth = '160px'
const ruleFormRef = ref<FormInstance>()
const ruleForm  = reactive({
  name: '',
  password: '',
  role: '',
})
const rules = reactive<FormRules> ({
  name: [
    { required: true, message: 'Please input user name', trigger: 'blur' },
  ],
  password: [
    { required: true, message: 'Please input password', trigger: 'blur' },
    { min: 6, max: 24, message: 'Length should be 6 to 24', trigger: 'blur' },
  ],
  role: [
    { required: true, message: 'Please select user role', trigger: 'change' },
  ],
})
</script>

<style scoped>
.content {
}
.list {
  margin: 40px 60px;
}
.el-input {
  width: 320px;
}
.el-select {
  width: 320px;
}
</style>