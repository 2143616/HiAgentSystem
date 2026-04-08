<template>
  <div class="app-container" v-loading="loading" element-loading-text="生成测试点中..." element-loading-background="rgba(255,255,255,0.6)">
    <el-form ref="formRef" :model="formData" label-width="150px" class="form-container">
      <el-form-item label="功能点ID" prop="demand_list_id">
        <el-input v-model="formData.demand_list_id" placeholder="请输入功能点ID" />
      </el-form-item>
      <el-form-item label="系统名称" prop="sys_name">
        <el-input v-model="formData.sys_name" placeholder="请输入系统名称" />
      </el-form-item>
      <el-form-item label="功能模块" prop="func_module">
        <el-input v-model="formData.func_module" placeholder="请输入功能模块" />
      </el-form-item>
      <el-form-item label="功能描述" prop="demand_list_description">
        <el-input
          v-model="formData.demand_list_description"
          type="textarea"
          :rows="3"
          placeholder="请输入功能描述"
        />
      </el-form-item>
      <el-form-item label="测试点数量" prop="testpoint_max_number">
        <el-input-number
          v-model="formData.testpoint_max_number"
          :min="1"
          :max="10"
          label="测试点数量"
        />
      </el-form-item>
      <el-form-item label="是否使用 RAG" prop="use_rag">
        <el-switch v-model="formData.use_rag" />
      </el-form-item>
      <el-form-item label="生成模式" prop="mode">
        <el-select v-model="formData.mode" placeholder="初次生成" @change="handleModeChange">
          <el-option :value="0" label="初次生成" />
          <el-option :value="1" label="单条重生成" />
          <el-option :value="2" label="全部重生成" />
        </el-select>
      </el-form-item>
      <el-form-item v-if="formData.mode !== 0" label="上次测试点结果" prop="last_test_point_name">
        <el-input
          v-model="formData.last_test_point_name"
          type="textarea"
          :rows="4"
          placeholder='["测试点3：登录"] 或 ["测试点1：登录","测试点2：登出"]'
        />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="loading" @click="submitForm">生成测试点</el-button>
      </el-form-item>
    </el-form>

    <div v-if="testPoints" class="result-container">
      <h3>生成的测试点：</h3>
      <el-table :data="testPoints" style="width: 100%">
        <el-table-column prop="index" label="序号" width="60">
          <template #default="scope">
            {{ scope.$index + 1 }}
          </template>
        </el-table-column>
        <el-table-column prop="content" label="测试点内容" />
      </el-table>
    </div>

    <div v-if="formData.use_rag && retrievedDocs && retrievedDocs.length" class="retrieval-container">
      <h3>检索结果：</h3>
      <el-table :data="retrievedDocs" style="width: 100%">
        <el-table-column prop="testPointName" label="功能点" />
        <el-table-column prop="testPointDirectory" label="功能描述" />
        <el-table-column prop="metadata.source" label="来源" />
        <el-table-column prop="metadata.row_id" label="行号" />
        <el-table-column prop="similarity_score" label="相似度分数" />
      </el-table>
    </div>
  </div>
</template>



<script>
import axios from 'axios';
import { ElMessage } from 'element-plus';
import { API_CONFIG } from '../../api/config'

export default {
  name: 'TestPointGenerator',
  data() {
    return {
      formData: {
        demand_list_id: 'UUID111',
        sys_name: '数据管理平台',
        func_module: '',
        func_module_desc: '',
        demand_list_description: '验证是否可成功登入',
        testpoint_max_number: 10,
        use_rag: true,
        rag_fallback: true, // 新增字段
        // 新增参数
        mode: 0,
        last_test_point_name: '',
        use_memory: false,
      },
      testPoints: null,
      retrievedDocs: null,
      loading: false,
    };
  },
  methods: {
    handleModeChange(val) {
      if (val === 0) {
        this.formData.last_test_point_name = '';
      } else if (val === 1) {
        this.formData.last_test_point_name = '["测试点3：登录"]';
      } else if (val === 2) {
        this.formData.last_test_point_name = '["测试点1：登录","测试点2：登出"]';
      }
    },
    async submitForm() {
      try {
        this.loading = true;
        const { mode, ...item } = this.formData;
        const payload = {
          mode,
          items: [item],
        };
        const response = await axios.post(
          API_CONFIG.TEST_POINT,
          payload,
          {
            headers: {
              'Content-Type': 'application/json',
            },
          }
        );

        const res = response.data;

        if (res.code === '000000') {
          // ✅ 处理测试点数据（兼容多种返回结构）
          let testPointArray = [];
          const payload = res.data;

          if (Array.isArray(payload) && payload.length > 0 && payload[0] && payload[0].test_point !== undefined) {
            const tp = payload[0].test_point;
            if (typeof tp === 'string') {
              try {
                testPointArray = JSON.parse(tp);
              } catch {
                testPointArray = tp
                  .replace(/^\["|"\]$/g, '')
                  .split('","')
                  .map(s => s.trim());
              }
            } else if (Array.isArray(tp)) {
              testPointArray = tp;
            }
          } else if (typeof payload === 'string') {
            try {
              testPointArray = JSON.parse(payload);
            } catch {
              testPointArray = payload
                .replace(/^\["|"\]$/g, '')
                .split('","')
                .map(s => s.trim());
            }
          } else if (Array.isArray(payload)) {
            testPointArray = payload;
          }

          // ✅ 映射为表格所需格式
          this.testPoints = testPointArray.map((content, index) => ({
            index,
            content,
          }));

          // ✅ 处理检索结果（仅在使用 RAG 且存在时）
          let docs = null;
          if (this.formData.use_rag) {
            if (Array.isArray(payload) && payload[0] && Array.isArray(payload[0].retrieved_docs)) {
              docs = payload[0].retrieved_docs;
            } else if (Array.isArray(res.retrieved_docs)) {
              docs = res.retrieved_docs;
            }
          }

          if (docs && docs.length > 0) {
            this.retrievedDocs = docs.map(doc => {
              const content = doc.content || ''
              const getField = (label) => {
                const re = new RegExp(label + "\\s*[：:]\\s*([\\s\\S]*?)(?:\\||$)")
                const m = content.match(re)
                return m ? m[1].trim() : ''
              }
              let testPointName = getField('测试点名称')
              let testPointDirectory = getField('测试点目录')
              if (!testPointName && content.includes('|')) {
                const parts = content.split('|').map(s => s.trim())
                testPointName = parts[0] || ''
                testPointDirectory = parts[1] || ''
              }
              const cleanPrefix = (s) => {
                if (typeof s !== 'string') return s
                return s
                  .replace(/^\s*(功能模块\/功能点|功能点|测试点名称|测试点目录|功能描述)\s*[：:]\s*/,'')
                  .replace(/^\s*\/\s*/, '')
              }
              testPointName = cleanPrefix(testPointName)
              testPointDirectory = cleanPrefix(testPointDirectory)
              const md = doc.metadata || {}
              // 若未匹配到“功能点”，尝试使用 metadata.demand_list_title 兜底
              if (!testPointName) {
                testPointName = md.demand_list_title || ''
              }
              // 若未匹配到“功能描述”，显式填充“无”
              if (!testPointDirectory) {
                testPointDirectory = '无'
              }
              const normalizedMetadata = {
                ...md,
                row_id: md.row_id || md.data_id || md.id || ''
              }
              return {
                testPointName,
                testPointDirectory,
                metadata: normalizedMetadata,
                similarity_score: doc.similarity_score || 0,
              };
            });
          } else {
            this.retrievedDocs = null;
          }

          ElMessage.success('生成成功！');
        } else {
          ElMessage.error(`生成失败：${res.message}`);
        }
      } catch (error) {
        this.testPoints = null;
        this.retrievedDocs = null;
        ElMessage.error(`生成失败：${error.message}`);
        console.error('API 请求失败:', error);
      } finally {
        this.loading = false;
      }
    },
  },
};
</script>



<style scoped>
.app-container {
  padding: 20px;
}
.form-container {
  max-width: 600px;
  margin: 0 auto;
}
.result-container, .retrieval-container {
  margin-top: 20px;
}
h3 {
  margin-bottom: 10px;
}
</style>
