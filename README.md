HiAgentSystem 项目代码逻辑梳理

  一、项目概览
  
  这是一个面向软件测试的 AI Agent 平台，核心能力包括：
  1. 根据需求文本自动生成 XMind 测试大纲
  2. 基于向量数据库（Milvus）的知识库构建与缺陷推荐
  3. 前端可视化界面（Vue 3 + Element Plus）

  技术栈：
  - 后端：Python / FastAPI / LangChain / LangGraph / Milvus / DashScope（通义千问）
  - 前端：Vue 3 + Element Plus + Vite
  - AI：ReAct Agent 架构 + RAG 检索增强生成

  ---
  二、系统架构总览

  ┌─────────────────────────────────────────────────────────────────┐
  │                     Vue 3 前端 (font/)                          │
  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
  │  │Generate.vue   │  │defect_rec.vue│  │  TestAgent (10子页面) │  │
  │  │需求大纲生成    │  │缺陷推荐       │  │  用例/任务/执行/知识库 │  │
  │  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  │
  │         │ SSE流式          │ POST                │ 各独立服务     │
  └─────────┼─────────────────┼─────────────────────┼──────────────┘
            │                 │                     │
            ▼                 ▼                     ▼
  ┌─────────────────────────────────────────────────────────────────┐
  │              FastAPI 后端 (src/web/app.py :8000)                 │
  │  ┌──────────────────────────────────────────────────────────┐   │
  │  │ /api/agent/execute          → 需求大纲生成（SSE流式）       │   │
  │  │ /api/agent/defect_recommend → 缺陷推荐                    │   │
  │  │ /api/agent/knowledge_storage → 知识入库                    │   │
  │  │ /api/agent/download/latest  → 下载最新XMind               │   │
  │  │ /api/agent/status           → 状态查询                     │   │
  │  └──────────────────────────────────────────────────────────┘   │
  └──────────────────────────┬──────────────────────────────────────┘
                             │
            ┌────────────────┼────────────────┐
            ▼                ▼                ▼
  ┌──────────────┐ ┌──────────────┐ ┌──────────────────────┐
  │TestOutline    │ │DefectRecommend│ │StoreKnowledge        │
  │Service        │ │Service        │ │Service               │
  │(Agent + Tools)│ │(解析+提取+匹配)│ │(解析+嵌入+入库)       │
  └───────┬──────┘ └──────┬───────┘ └──────┬───────────────┘
          │               │                │
          ▼               ▼                ▼
  ┌─────────────────────────────────────────────────────────┐
  │                   Skills / Tools 层                      │
  │  ┌────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
  │  │XMind   │ │Embedding │ │Milvus    │ │Retrieval     │ │
  │  │Skill   │ │Tools     │ │Tools     │ │Tools (RAG)   │ │
  │  └────────┘ └──────────┘ └──────────┘ └──────────────┘ │
  │  ┌────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
  │  │File    │ │Transact. │ │FastAPI   │ │File Utils    │ │
  │  │Parse   │ │Extract   │ │Tools     │ │Tools         │ │
  │  └────────┘ └──────────┘ └──────────┘ └──────────────┘ │
  └─────────────────────┬───────────────────────────────────┘
                        │
            ┌───────────┼───────────┐
            ▼           ▼           ▼
      ┌──────────┐ ┌─────────┐ ┌──────────────┐
      │Milvus DB │ │Embedding│ │DashScope LLM │
      │(向量数据库)│ │Service  │ │(qwen-turbo)  │
      │:19530    │ │:20120   │ │              │
      └──────────┘ └─────────┘ └──────────────┘

  ---
  三、核心模块详解

  3.1 Agent 核心框架 (src/core/)

  agent_base.py — BaseAgent 基类

  所有 Agent 的基类，封装了 LLM 调用 + 工具调用的 ReAct 循环：

  初始化流程:
    1. 读取 config.yml 获取 LLM 配置（模型名、API地址、密钥）
    2. 创建 LangChain ChatOpenAI 实例（temperature=0, max_tokens=4096）
    3. 用 LangGraph create_react_agent 构建 ReAct Agent（LLM + tools + MemorySaver）

  调用方式:
    invoke(user_input, history) — 同步执行，返回最终结果
    stream(user_input, history) — 流式执行，逐步 yield 消息

  消息构造:
    SystemMessage(system_prompt) → [历史消息] → HumanMessage(user_input)

  skill_registry.py — 技能注册中心

  实现了**延迟加载（Lazy Loading）**的工具注册机制：

  SkillRegistry:
    ├── 读取 YAML 技能清单（如 xmind_skill.yml）
    ├── 验证依赖关系
    └── get_tools_by_tags(tags) → 返回 LazyTool 列表

  LazyTool (继承 LangChain BaseTool):
    ├── 仅注册元数据（名称、描述、参数Schema）
    ├── _run() 时才 importlib 动态导入实际模块
    └── 参数Schema由YAML动态生成Pydantic Model

  好处： Agent 启动时只加载元数据，LLM 决定调用哪个工具时才真正导入代码，减少启动时间。

  ---
  3.2 Agent 实现 (src/agents/)

  test_outline_agent.py — 测试大纲生成 Agent

  继承 BaseAgent，固定 name="TestOutlineAgent" 和 system_prompt。配置了以下工具：
  - xmind_converter_json_to_xmind — 生成 XMind 文件
  - xmind_converter_xmind_to_json — 解析 XMind 文件
  - check_file_exists — 验证文件是否生成

  Agent 执行流程（由 system_prompt 约束的4步工作流）：
  1. 分析需求 → 识别核心功能点和测试需求
  2. 规划结构 → 设计思维导图层级（中心→主分支→子分支）
  3. 调用工具 → 必须调用 xmind_converter_json_to_xmind 生成 .xmind 文件
  4. 验证结果 → 必须调用 check_file_exists 确认文件已生成

  test_agent.py — LLM 连通性测试脚本

  非 Agent 类，纯粹的开发调试脚本，测试通义千问 API 连通性。

  ---
  3.3 Service 服务层 (src/services/)

  test_outline_service.py — 测试大纲服务

  核心流程:
    initialize():
      SkillRegistry("xmind_skill.yml") → 获取 xmind 标签工具 → +check_file_exists
      → BaseAgent(name, tools, system_prompt)

    stream_execute(task_input):
      1. 确保 Agent 已初始化
      2. 在后台守护线程中运行 agent.stream()
      3. 用 queue.Queue 桥接 同步生成器 → 异步生成器
      4. 过滤掉 HumanMessage/SystemMessage/ToolMessage
      5. 以 SSE 格式发射事件:
         - tool_call: 通知前端正在调用哪个工具
         - token: 流式输出文本
         - done: 完成
         - error: 异常

  defect_recommendation_service.py — 缺陷推荐服务

  四步流水线：
  文件路径 → parse_file() → extract_transactions() → match_transactions() → 推荐结果
     │            │                    │                      │
     │      file_parse_tools    transaction_extract      retrieval_tools
     │      (解析xlsx)          (提取测试点名称+目录)     (向量检索+重排序)
     │
     └─ 支持 type=1(risk) / 2(test_defect) / 3(prod_defect)

  store_knowledge_service.py — 知识入库服务

  两步流水线：
  文件路径 → parse_file() → build_embeddings() → Milvus
                 │                  │
            file_parse_tools   embedding_tools + milvus_tools
            (解析xlsx)         (文本向量化 + 入库upsert)

  ---
  3.4 Skills 技能层 (src/skills/)

  XMind 技能 (general/xmind/xmind_skill.py)

  ┌─────────────────────────────────────┬────────────────────────────────────────────────────────┐
  │                函数                 │                          功能                          │
  ├─────────────────────────────────────┼────────────────────────────────────────────────────────┤
  │ xmind_to_json(file_path)            │ 读取 .xmind 文件，递归解析为 {title, children} JSON 树 │
  ├─────────────────────────────────────┼────────────────────────────────────────────────────────┤
  │ json_to_xmind(json_data, file_name) │ 接收 JSON 树，构建思维导图，保存到 files/xmind/        │
  └─────────────────────────────────────┴────────────────────────────────────────────────────────┘

  文件解析技能 (general/file_parse/file_parser.py)

  parse_file(file_path) — 目前仅支持 .xlsx，委托 file_parse_tools.parse_xlsx_file。

  知识库构建技能 (general/knowledge_base_build/kb_build.py)

  build_embeddings(records, type_name, status) 流程：
  1. 每条 record.data → 拼接为 "key: value\n" 文本
  2. embed_texts() → 生成 1024 维向量
  3. build_milvus_entities() → 组装 Milvus 实体（含 ID 去重、时间戳处理）
  4. upsert_entities_by_type() → 写入对应集合

  交易提取技能 (general/transaction_skills/transaction_extract.py)

  extract_transactions(records) — 从每条记录中提取 测试点名称 + 测试点目录，格式化为 "测试点名称：{name} | 测试点目录 {directory}"。

  交易匹配技能 (general/transaction_skills/transaction_match.py)

  match_transactions(transactions, config_group) — 对每个交易文本：生成嵌入 → 在配置的 Milvus 集合中检索相似项。

    从配置文件 config.yml:52-58 可以看到：
  embed_texts()流程详解

  local_embedding:
    # url: "http://192.168.0.87:20120"                                                                                                                                                              
    url: "http://38.62.184.14:20120"
    use_gpu: true
    embedding_dim: 1024        # ← 关键线索
    rerank_batch_size: 8
    rerank_max_length: 512

  无法从代码中确定具体模型名称，因为代码只调用了 HTTP 接口，模型名称由服务器端决定。但根据以下线索可以推断：

  ┌───────────────────────────────────────────────┬─────────────────────────────┐
  │                     线索                      │            推断             │
  ├───────────────────────────────────────────────┼─────────────────────────────┤
  │ embedding_dim: 1024                           │ 输出向量维度为 1024         │
  ├───────────────────────────────────────────────┼─────────────────────────────┤
  │ 部署在内网服务器 + GPU                        │ 本地私有化部署的模型        │
  ├───────────────────────────────────────────────┼─────────────────────────────┤
  │ 接口路径 /embeddings，请求体 {"texts": [...]} │ 自定义的 Embedding 服务接口 │
  └───────────────────────────────────────────────┴─────────────────────────────┘

  常见维度为 1024 的中文 Embedding 模型包括：BAAI/bge-large-zh-v1.5、BCEmbedding 等。具体是哪个需要查看服务器端的部署配置。

  ---
  调用流程详解

  ┌─────────────────────────────────────────────────────────┐
  │  1. 读取配置                                             │
  │  config.yml → local_embedding.url = "http://38.62.184.14:20120"  │
  └──────────────────────┬──────────────────────────────────┘
                         ▼
  ┌─────────────────────────────────────────────────────────┐
  │  2. 拼接请求地址                                         │
  │  base_url.rstrip("/") + "/embeddings"                    │
  │  → "http://38.62.184.14:20120/embeddings"                │
  └──────────────────────┬──────────────────────────────────┘
                         ▼
  ┌─────────────────────────────────────────────────────────┐
  │  3. 分批处理（关键步骤）                                   │
  │  batch_size = 传入值 or config["rerank_batch_size"]=8    │
  │  将 texts 按 8 条一组切片，循环调用                         │
  └──────────────────────┬──────────────────────────────────┘
                         ▼
  ┌─────────────────────────────────────────────────────────┐
  │  4. 发送 POST 请求                                       │
  │  POST http://38.62.184.14:20120/embeddings               │
  │  Body: {"texts": ["文本1", "文本2", ...]}                │
  │  Headers: accept + Content-Type (application/json)       │
  │  timeout: 30s                                            │
  └──────────────────────┬──────────────────────────────────┘
                         ▼
  ┌─────────────────────────────────────────────────────────┐
  │  5. 解析响应 & 过滤                                       │
  │  response.json() → {"vectors": [[0.12, ...], [...]]}    │
  │  过滤非 list 类型的异常向量，extend 到结果列表              │
  └─────────────────────────────────────────────────────────┘

  核心设计要点

  1. 分批调用（embedding_tools.py:29）：每批最多 8 条文本，避免单次请求数据过大导致超时或内存溢出
  2. 容错过滤（embedding_tools.py:41）：isinstance(vec, list) 确保只收集合法的向量结果，跳过 null 或异常返回
  3. LangChain Tool 封装（embedding_tools.py:45-48）：通过 @tool 装饰器将函数注册为 LangChain 工具，供 Agent 在推理过程中按需调用
  4. 非标准接口：这不是 OpenAI 兼容的 Embedding API（标准格式是 {"input": [...], "model": "..."}），而是自定义接口格式 {"texts": [...]}，说明服务端是自己封装的 Embedding 推理服务


  ---
  3.5 Tools 工具层 (src/tools/)

  ┌──────────────────────────────┬──────────────┬─────────────────────────────────────────────────────────────────────────────────┐
  │           工具文件           │   核心功能   │                                    关键函数                                     │
  ├──────────────────────────────┼──────────────┼─────────────────────────────────────────────────────────────────────────────────┤
  │ embedding_tools.py           │ 文本向量化   │ embed_texts(texts) → POST 到嵌入服务 → 返回 float 向量列表                      │
  ├──────────────────────────────┼──────────────┼─────────────────────────────────────────────────────────────────────────────────┤
  │ milvus_tools.py              │ Milvus CRUD  │ build_milvus_entities(), ensure_collection_by_type(), upsert_entities_by_type() │
  ├──────────────────────────────┼──────────────┼─────────────────────────────────────────────────────────────────────────────────┤
  │ file_parse_tools.py          │ Excel 解析   │ parse_xlsx_file() → {source_file, sheet_name, row_index, data}                  │
  ├──────────────────────────────┼──────────────┼─────────────────────────────────────────────────────────────────────────────────┤
  │ retrieval_tools.py           │ RAG 检索     │ retrieve_by_group() — 混合检索(稠密+BM25稀疏) + RRF融合 + 重排序                │
  ├──────────────────────────────┼──────────────┼─────────────────────────────────────────────────────────────────────────────────┤
  │ transaction_extract_tools.py │ 测试点提取   │ extract_transactions() — 提取测试点名称和目录                                   │
  ├──────────────────────────────┼──────────────┼─────────────────────────────────────────────────────────────────────────────────┤
  │ file_utils_tools.py          │ 文件系统操作 │ check_file_exists(), list_directory()                                           │
  ├──────────────────────────────┼──────────────┼─────────────────────────────────────────────────────────────────────────────────┤
  │ fastapi_tools.py             │ 离线 Swagger │ setup_offline_swagger() — 本地静态文件替代 CDN                                  │
  └──────────────────────────────┴──────────────┴─────────────────────────────────────────────────────────────────────────────────┘


  RAG 检索核心流程 (retrieval_tools.py)：

    #豆包解释
    用户Query
    ├─ BM25关键词召回 → 榜单1（精准抓专有名词）
    └─ Dense向量召回 → 榜单2（抓语义、同义词）
            ↓
    【RRF融合】合并两份榜单 → 统一粗排TopN候选文档
            ↓
    【_rerank_scores重排】你写的Rerank接口精细打分、最终排序
            ↓
    截取TopK文档拼上下文喂LLM
   
    #claudecode解释
    query_text + query_vector
          │
        ├── 优先: 混合检索
        │     ├── BM25 稀疏搜索（query_text → sparse field）
        │     ├── 稠密向量搜索（query_vector → vector field, COSINE）
        │     └── RRF 融合（k=60）
        │
        └── 回退: 纯稠密向量搜索
        │
        ▼
        过滤低分结果 → 可选重排序(rerank) → 截断到 top_k → 返回排序结果

  ---
  3.6 数据存储

  Milvus 向量数据库

  三个知识库集合，Schema 相同：

  ┌────────────────┬──────────┬─────────┐
  │     集合名     │   用途   │ type 值 │
  ├────────────────┼──────────┼─────────┤
  │ kb_risk        │ 风险知识 │ 1       │
  ├────────────────┼──────────┼─────────┤
  │ kb_test_defect │ 测试缺陷 │ 2       │
  ├────────────────┼──────────┼─────────┤
  │ kb_prod_defect │ 生产缺陷 │ 3       │
  └────────────────┴──────────┴─────────┘

  字段结构：
  id          VARCHAR (MD5去重主键)
  vector      FLOAT_VECTOR(1024) + COSINE 索引
  text        VARCHAR (中文分词 + 倒排索引)
  sparse      SPARSE_FLOAT_VECTOR (BM25)
  status      BOOL
  meta_data   JSON (含 created_time, updated_time)

  ---
  3.7 Web API 层 (src/web/app.py)

  ┌──────────────────────────────────┬──────┬─────────────────────────┬───────────┐
  │               端点               │ 方法 │          功能           │   状态    │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/execute               │ POST │ 需求大纲生成（SSE流式） │ ✅ 已实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/download/latest       │ GET  │ 下载最新 XMind 文件     │ ✅ 已实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/status                │ GET  │ 查询 Agent 状态         │ ✅ 已实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/knowledge_storage     │ POST │ 知识入库                │ ✅ 已实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/defect_recommendation │ POST │ 缺陷推荐                │ ✅ 已实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/case_recommendation   │ POST │ 用例推荐                │ ⏳ 未实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/case_revision         │ POST │ 用例修订                │ ⏳ 未实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/agent/case_supplement       │ POST │ 用例补充                │ ⏳ 未实现 │
  ├──────────────────────────────────┼──────┼─────────────────────────┼───────────┤
  │ /api/health                      │ GET  │ 健康检查                │ ✅ 已实现 │
  └──────────────────────────────────┴──────┴─────────────────────────┴───────────┘

  ---
  3.8 前端 (font/)

  路由结构

  /login                              → 登录页
  /home                               → 主布局（顶部导航栏）
    /home/requirement-outline         → 徽商 DEMO
      /generate                       → 需求大纲生成（核心功能）
      /defect-recommendation          → 缺陷推荐
    /home/test-agent                  → 测试智能体 v1.0
      ├─ gui-agent / gui-agent-v2     → GUI 自动化测试
      ├─ task-split                   → 任务拆分
      ├─ case-split                   → 用例拆分
      ├─ execute-judge                → 执行判定
      ├─ test-point                   → 测试点生成
      ├─ test-case                    → 测试用例生成
      ├─ demand-list                  → 需求列表
      ├─ test-message                 → 测试报文生成
      ├─ test-result-report           → 测试结果报告
      └─ kb-chat                      → 知识库问答
    /home/video-detect                → 视频理解
    /home/lmm-search                  → 多模态检索

  核心页面交互

  Generate.vue（需求大纲生成）：
  用户输入需求文本 → 点击"开始生成"
      → POST /api/agent/execute (SSE)
      → 实时显示:
         - 工具调用指示器（哪个工具在运行）
         - Markdown 渲染的流式文本
         - 闪烁光标
      → 完成后出现"下载 XMind"按钮
      → GET /api/agent/download/latest → 下载文件

  defect_recommendation.vue（缺陷推荐）：
  用户输入文件路径 → 点击"缺陷推荐"
      → POST /api/agent/defect_recommendation
      → 展示: 每个测试点的推荐结果表格（rank, text, score, collection_name）

  ---
  3.9 配置体系 (config.yml)

  Log:        日志目录/级别/轮转策略
  Database:   Milvus 连接 (127.0.0.1:19530)
  LLM:        通义千问 DashScope API (qwen-turbo)
  local_embedding: 嵌入/重排序服务 (38.62.184.14:20120, 1024维)
  FileUrl:    文件输出基目录 (files)

  技能配置：src/skills/config/ 下的 YAML 文件定义了技能元数据、集合 Schema 和检索策略。

  ---
  四、核心数据流总结

  流程1：需求大纲生成

  用户需求文本
    → FastAPI (/api/agent/execute)
    → TestOutlineService.stream_execute()
    → BaseAgent.stream() [ReAct Agent]
    → LLM (qwen-turbo) 推理
    → 调用 xmind_converter_json_to_xmind 工具
    → 生成 files/xmind/*.xmind
    → 调用 check_file_exists 验证
    → SSE 流式返回结果
    → 前端实时展示 + 提供下载

  流程2：缺陷推荐

  文件路径 (xlsx)
    → FastAPI (/api/agent/defect_recommendation)
    → DefectRecommendationService.recommend()
    → parse_file() → 解析 Excel 为记录列表
    → extract_transactions() → 提取测试点文本
    → match_transactions()
      → embed_texts() → 生成查询向量
      → retrieve_by_group() → Milvus 混合检索 + 重排序
    → 返回推荐缺陷列表

  流程3：知识入库

  文件路径 + 类型(1/2/3)
    → FastAPI (/api/agent/knowledge_storage)
    → StoreKnowledgeService.store()
    → parse_file() → 解析 Excel 为记录列表
    → build_embeddings()
      → embed_texts() → 文本向量化
      → build_milvus_entities() → 组装实体
      → upsert_entities_by_type() → Milvus 入库
    → 返回入库统计

  ---
  五、项目特点与问题

  ✅ 设计优点

  1. 技能延迟加载 — LazyTool 机制减少启动开销
  2. ReAct Agent — LLM 自主决策调用工具，灵活性强
  3. 混合检索 — 稠密向量 + BM25 稀疏检索 + RRF 融合 + 重排序，检索质量高
  4. SSE 流式 — 前端实时展示 Agent 推理过程，用户体验好
  5. 模块化 — Skills/Tools/Service 三层分离，配置驱动

  ⚠️ 潜在问题

  1. API 地址硬编码 — 前端有三套不同的后端地址（localhost:8000、38.62.87.88:8000、192.168.0.87:xxxx），未统一管理
  2. 无统一 HTTP 客户端 — 前端没有 axios 实例或拦截器，各组件各自 fetch
  3. 无全局状态管理 — 没有 Vuex/Pinia，跨组件状态共享困难
  4. 3个 Stub 端点 — case_recommendation/revision/supplement 返回 None
  5. API Key 暴露 — test_agent.py 中硬编码了 DashScope API Key
