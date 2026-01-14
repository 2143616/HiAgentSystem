## 测试用例评审接口说明（AI_eval_testcase）

### 执行流程（/test_agent/test_case_feedback）
1. 前端 POST 发送 `TestCaseInput` 到 `app.py` 的 `@app.post("/test_agent/test_case_feedback")`。
2. 接口调用 `AI_eval_testcase.evaluator.evaluate_test_case`：
   - 使用 `prompt.py` 组装 System/User Prompt，将入参序列化为 JSON 传给大模型。
   - 通过 `llm_client.py`（复用 `utils/config_loader.get_LLM_config()`）请求 LLM，期望返回仅包含 JSON 的字符串。
   - 解析出 `completeness_score/redundancy_score` 和对应 `reason`，带有容错清洗（截取花括号）。
   - 通过 `sensitive_words.py` 读取同目录 `sensitive_words.txt` 并匹配敏感词：命中→0 分，未命中→5 分。
   - 三项分数等权平均并四舍五入，得到总分 `score`，封装为 `TestCaseFeedback`。
3. `app.py` 将 `result.model_dump()` 写入响应：`{"code":"000000","data":...,"message":"success"}`。

---

### 模块一览

- schemas.py
  - `TestCaseStep`：用例步骤字段（`idx/step_name/step_description/step_result`）。
  - `TestCaseInput`：接口入参（含 `test_case_steps: List[TestCaseStep]`）。
  - `LLMReviewRaw`：LLM 的原始打分结构（完整性/冗余 0-5 及理由）。
  - `TestCaseFeedback`：接口最终返回的数据结构。

- prompt.py
  - `SYSTEM_PROMPT`：评审角色与评分标准的说明，强约束“仅输出 JSON”。
  - `USER_PROMPT_TEMPLATE`：放入用户用例 JSON，并要求输出固定字段的 JSON。

- sensitive_words.py
  - `load_sensitive_words(file_path=None)`：读取同目录 `sensitive_words.txt`，逐行一个词；忽略空行与以 `#`/`//` 开头的注释行；文件缺失或为空返回空列表。
  - `detect_sensitive_words(text, words=None)`：大小写不敏感、包含匹配；返回 `(是否命中, 命中词列表)`。
  - `DEFAULT_SENSITIVE_WORDS` 默认置空，方便纯文件维护。

- sensitive_words.txt
  - 敏感词维护文件，可按分类添加注释，如：`# 分类：政治相关`；每行一个词。
  - 接口每次调用都会读取文件内容，无需重启即可生效。

- llm_client.py
  - 通过 `get_LLM_config()` 读取 `url/model_chat/api_key`，统一请求头 `Authorization: Bearer <api_key>`。
  - `chat_json(system_prompt, user_prompt)`：请求 LLM；适配返回 `{"message":{"content":"..."}}`，并返回 `{raw, content}`。

- evaluator.py
  - 组装提示词→调用 LLM→解析 JSON（含容错）→敏感词匹配→计算总分。
  - `_safe_int` 将分数限定在 0-5；`_avg_round_int` 等权平均并四舍五入。
  - 返回 `TestCaseFeedback`，供接口序列化输出。

- __init__.py
  - 包导出，便于 `app.py` 直接导入。

---

### 接口定义
- 路径：`POST /test_agent/test_case_feedback`
- 入参（`TestCaseInput`）：
```json
{
  "test_case_name": "用户登录验证",
  "test_case_type": "",
  "test_case_steps": [
    {
      "step_name": "使用有效账号登录平台",
      "idx": 1,
      "step_description": "输入正确的用户名和密码，点击登录按钮",
      "step_result": "成功进入系统首页或指定页面"
    },
    {
      "step_name": "检查登录后的用户信息",
      "idx": 2,
      "step_description": "查看登录后显示的个人信息区域",
      "step_result": "正确显示用户的姓名、头像等基本信息"
    }
  ]
}
```
- 出参（成功示例）：
```json
{
  "code": "000000",
  "data": {
    "score": 4,
    "completeness_score": 3,
    "completeness_reason": "关键步骤相对完整",
    "redundancy_score": 4,
    "redundancy_reason": "有1条冗余步骤",
    "sensitive_word_score": 5,
    "have_sensitive_word": false
  },
  "message": "success"
}
```

---

### 评分口径（0-5）
- 完整性 completeness_score：
  - 关注每步是否具备 `idx/name/description/result`，是否清晰可执行。
- 冗余度 redundancy_score：
  - 是否存在重复、无关或无效步骤；影响理解与执行的程度。
- 敏感词 sensitive_word_score：
  - 命中敏感词→0；未命中→5（由本地词表严格判定）。
- 总分 score：
  - 三项等权平均后四舍五入为整数。

---

### 运行与测试
- 启动服务：
  - 在项目根目录：`python RAG_workspace_public_copy/app.py --host 0.0.0.0 --port 50100`
  - 或：`cd RAG_workspace_public_copy && python app.py`
- 快速自测：
```bash
curl -X POST "http://127.0.0.1:50100/test_agent/test_case_feedback" \
  -H "Content-Type: application/json" \
  -d '{
    "test_case_name": "用户登录验证",
    "test_case_type": "",
    "test_case_steps": [
      {"step_name": "使用有效账号登录平台", "idx": 1, "step_description": "输入正确的用户名和密码，点击登录按钮", "step_result": "成功进入系统首页或指定页面"},
      {"step_name": "检查登录后的用户信息", "idx": 2, "step_description": "查看登录后显示的个人信息区域", "step_result": "正确显示用户的姓名、头像等基本信息"}
    ]
  }'
```

---

### 配置依赖
- `config.yml` → `LLM_78`：`url`、`model_chat`（或 `model_name`）、`api_key` 必填。
- 如模型支持原生 JSON 格式控制，可在 `llm_client.py` 增加 `response_format` 等参数以进一步降低解析风险。

---

### 可定制点
- 权重：如需调整三项权重，可在 `evaluator.py` 修改总分计算逻辑。
- 词表：`sensitive_words.txt` 可随时增删；每次调用都会读取，无需重启。
- 维度：可在 `prompt.py/schemas.py/evaluator.py` 增加新的评估指标（如可执行性、可维护性等）。

---

### 异常与容错
- LLM 输出非 JSON 时，尝试截取首尾花括号重试一次解析，仍失败则使用安全默认值（0 分或空字符串）。
- 发生异常时接口返回 `code: 000011`，`message` 含错误信息，便于排查。


