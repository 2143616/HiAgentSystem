<template>
  <div class="app-container" v-loading="loading" element-loading-text="生成测试报文中..." element-loading-background="rgba(255,255,255,0.6)">
    <el-form ref="formRef" :model="formData" label-width="140px" class="form-container">
      <div class="form-actions">
        <el-button type="primary" :loading="loading" @click="handleSubmit">生成测试报文</el-button>
        <el-button @click="addParam">新增参数</el-button>
      </div>

      <div v-for="(param, idx) in formData.requestList" :key="idx" class="param-card">
        <div class="param-header">
          <span>参数 {{ idx + 1 }}</span>
          <el-button link type="danger" @click="removeParam(idx)" :disabled="formData.requestList.length === 1">删除</el-button>
        </div>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.fieldName`" label="英文字段名" :rules="requiredRule">
              <el-input v-model="param.fieldName" placeholder="price" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.fieldChn`" label="中文字段名" :rules="requiredRule">
              <el-input v-model="param.fieldChn" placeholder="价格" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.type`" label="字段类型" :rules="requiredRule">
              <el-input v-model="param.type" placeholder="double" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.length`" label="字段最大长度" :rules="requiredRule">
              <el-input v-model="param.length" placeholder="10" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.required`" label="是否必填" :rules="requiredRule">
              <el-select v-model="param.required" placeholder="true">
                <el-option value="true" label="true" />
                <el-option value="false" label="false" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.fieldDesc`" label="字段说明" :rules="requiredRule">
              <el-input v-model="param.fieldDesc" placeholder="商品价格" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.dataRule`" label="数据规则" :rules="requiredRule">
              <el-input v-model="param.dataRule" placeholder="小数点后2位" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item :prop="`requestList.${idx}.pointRule`" label="测试点规则" :rules="requiredRule">
              <el-input v-model="param.pointRule" placeholder="数值边界检查" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :span="24">
            <el-form-item :prop="`requestList.${idx}.enumValue`" label="枚举值">
              <el-input v-model="param.enumValue" placeholder="" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="24">
            <el-form-item :prop="`requestList.${idx}.valueRangeMin`" label="取值范围">
              <div class="range-inputs">
                <el-input v-model="param.valueRangeMin" placeholder="1" style="width: 120px;" />
                <span class="range-sep">~</span>
                <el-input v-model="param.valueRangeMax" placeholder="100" style="width: 120px;" />
              </div>
            </el-form-item>
          </el-col>
        </el-row>
      </div>
    </el-form>

    <div v-if="result" class="result-block">
      <el-card shadow="never" class="result-card">
        <div class="result-header">
          <div class="result-left">
            <span v-if="caseList && caseList.length" class="case-count">测试用例数量：{{ caseList.length }}</span>
          </div>
          <div class="result-actions"></div>
        </div>
        <div v-if="caseList && caseList.length" style="margin-bottom: 12px;">
          <el-table :data="caseList" size="small" style="width:100%; margin-bottom: 12px;">
            <el-table-column label="#" width="60">
              <template #default="scope">{{ scope.$index + 1 }}</template>
            </el-table-column>
            <el-table-column prop="fieldName" label="fieldName" width="120" />
            <el-table-column prop="pointValue" label="pointValue" width="120" />
            <el-table-column prop="pointResult" label="pointResult" width="120" />
            <el-table-column prop="pointRule" label="pointRule" />
            <el-table-column prop="pointJson" label="pointJson" />
          </el-table>
        </div>
        <div class="sub-header">
          <span class="sub-title">响应结果</span>
          <el-button size="small" @click="copyResult">复制</el-button>
        </div>
        <pre class="json-output" v-html="resultHtml"></pre>
      </el-card>
    </div>
  </div>
</template>

<script>
import axios from 'axios'
import { API_CONFIG } from '../../api/config'

export default {
  name: 'TestMessageGenerator',
  data() {
    return {
      loading: false,
      result: null,
      resultText: '',
      resultHtml: '',
      caseList: [],
      formData: {
        interfaceId: '1',
        requestList: [
          {
            fieldName: 'price',
            fieldChn: '价格',
            type: 'double',
            length: '10',
            required: 'true',
            fieldDesc: '商品价格',
            dataRule: '小数点后2位',
            pointRule: '数值边界检查',
            enumValue: '',
            valueRangeMin: '1',
            valueRangeMax: '100',
          },
        ],
      },
      requiredRule: [
        { required: true, message: '必填', trigger: ['blur', 'change'] },
      ],
    }
  },
  methods: {
    addParam() {
      this.formData.requestList.push({
        fieldName: '',
        fieldChn: '',
        type: '',
        length: '',
        required: 'true',
        fieldDesc: '',
        dataRule: '',
        pointRule: '',
        enumValue: '',
        valueRangeMin: '1',
        valueRangeMax: '100',
      })
    },
    removeParam(index) {
      if (this.formData.requestList.length === 1) return
      this.formData.requestList.splice(index, 1)
    },
    async handleSubmit() {
      try {
        // 校验
        await this.$refs.formRef.validate()
        this.loading = true
        const payload = {
          requestList: [
            {
              interfaceId: this.formData.interfaceId || '1',
              items: this.formData.requestList.map(p => ({
            fieldName: p.fieldName,
            fieldChn: p.fieldChn,
            type: p.type,
            length: p.length,
            required: String(p.required),
            fieldDesc: p.fieldDesc,
            dataRule: p.dataRule,
            pointRule: p.pointRule,
                enumValue: p.enumValue,
                ...(function () {
                  const min = String(p.valueRangeMin ?? '').trim()
                  const max = String(p.valueRangeMax ?? '').trim()
                  const vr = (min || max) ? `[${min || ''},${max || ''}]` : undefined
                  return vr !== undefined ? { valueRange: vr } : {}
                })(),
          })),
            },
          ],
        }
        const { data } = await axios.post(
          API_CONFIG.TEST_MESSAGE,
          payload,
          { headers: { 'Content-Type': 'application/json' } }
        )
        this.result = data
        this.resultText = this.pretty(data)
        this.resultHtml = this.highlightJson(data)
        this.caseList = this.extractCases(data)
      } catch (e) {
        // 若是校验失败，不报错提示
        if (e) console.error('生成失败', e)
      } finally {
        this.loading = false
      }
    },
    extractCases(resp) {
      try {
        const arr =
          Array.isArray(resp?.data) ? resp.data
          : Array.isArray(resp?.result) ? resp.result
          : Array.isArray(resp?.list) ? resp.list
          : []
        if (!Array.isArray(arr)) return []
        return arr.map(it => ({
          interfaceId: it?.interfaceId ?? '',
          fieldName: it?.fieldName ?? '',
          pointValue: it?.pointValue ?? '',
          pointResult: it?.pointResult ?? '',
          pointRule: it?.pointRule ?? '',
          pointJson: it?.pointJson ?? ''
        }))
      } catch { return [] }
    },
    pretty(v) {
      try { return JSON.stringify(v, null, 2) } catch { return String(v) }
    },
    highlightJson(v) {
      let json
      try { json = JSON.stringify(v, null, 2) } catch { json = String(v) }
      json = json.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      return json.replace(/(\"(?:\\u[a-fA-F0-9]{4}|\\[^u]|[^\\\"])*\"\s*:)|(\"(?:\\u[a-fA-F0-9]{4}|\\[^u]|[^\\\"])*\")|\b(true|false|null)\b|(-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g,
        (match, key, string, bool, num) => {
          if (key) return '<span class="json-key">' + key + '</span>'
          if (string) return '<span class="json-string">' + string + '</span>'
          if (bool) return '<span class="json-boolean">' + bool + '</span>'
          if (num) return '<span class="json-number">' + num + '</span>'
          return match
        })
    },
    copyResult() {
      try {
        navigator.clipboard.writeText(this.resultText)
        this.$message && this.$message.success && this.$message.success('已复制')
      } catch {}
    },
  },
}
</script>

<style scoped>
.app-container {
  padding: 20px;
}
.form-container {
  max-width: 900px;
  margin: 0 auto 16px;
}
.form-actions {
  display: flex;
  gap: 12px;
  margin-bottom: 12px;
}
.param-card {
  margin-bottom: 16px;
  padding: 12px;
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}
.param-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
  font-weight: 600;
}
.result-block {
  max-width: 900px;
  margin: 12px auto 0;
}
.result-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.result-left {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.result-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.case-count {
  font-weight: 700;
  font-size: 16px;
}
.sub-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin: 6px 0 8px 0;
}
.sub-title { font-weight: 600; }
.json-output {
  white-space: pre;
  word-break: normal;
  overflow: auto;
  background: #0b1e07;
  color: #e8f5e9;
  padding: 12px;
  border-radius: 6px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
  font-size: 13px;
}
.json-key { color: #66d9ef; }
.json-string { color: #a6e22e; }
.json-number { color: #ae81ff; }
.json-boolean { color: #fd971f; }
.range-inputs {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.range-sep {
  color: var(--el-text-color-regular);
}
</style>