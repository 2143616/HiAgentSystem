#!/bin/bash

# ============================================================
# TestAgent 全量接口响应测试脚本 (最终增强版)
# ============================================================

# 颜色定义
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[0;33m'
NC='\033[0m'

# 测试接口函数
check_api() {
    local method=$1
    local name=$2
    local url=$3
    local data=$4
    
    echo -e "${YELLOW}正在测试 $name ($url)...${NC}"
    
    if [ "$method" == "POST" ]; then
        response=$(curl -s -X POST "$url" \
            -H "Content-Type: application/json" \
            -d "$data" \
            --max-time 60)
    else
        response=$(curl -s -G "$url" --max-time 30)
    fi
    
    # 【核心修改】始终打印完整的返回内容内容
    echo -e "请求数据: $data"
    echo -e "响应内容: $response"
    
    # 检查响应是否包含成功标识 (增强版：兼容转义字符、空格和各种响应格式)
    if [[ $response == *"000000"* ]] || \
       [[ $response == *"\"success\":true"* || $response == *"\"success\": true"* ]] || \
       [[ $response == *"\"status\":\"成功\""* ]] || [[ $response == *"\"status\":\"healthy\""* ]] || \
       [[ $response == *"OK"* ]] || [[ $response == *"\"message\":\"success\""* ]] || [[ $response == *"\"message\": \"success\""* ]]; then
        echo -e "${GREEN}结论: 成功${NC}"
    else
        echo -e "${RED}结论: 失败${NC}"
    fi
    echo -e "------------------------------------------------------------\n"
}

echo -e "开始全量业务接口测试...\n"

# 1. Generate Service (20100)
DEMAND_FILE="/root/TestAgent/tests/file/test.docx"
check_api "POST" "1.1 需求解析入库" "http://localhost:20100/test_agent/v1/demand_list" "{\"file_path\": \"$DEMAND_FILE\"}"
check_api "POST" "1.2 测试点生成" "http://localhost:20100/test_agent/v1/test_point" '{"mode": 0, "items": [{"demand_list_id": "D001", "demand_list_description": "登录验证", "use_rag": true}]}'
check_api "POST" "1.3 测试用例生成" "http://localhost:20100/test_agent/v1/test_case" '{"mode": 0, "items": [{"test_point_id": "TP001", "demand_list_id": "D001", "prompt": "测试身份认证平台，验证码为6位数字", "use_rag": true}]}'
check_api "GET"  "1.4 RAG 状态检查" "http://localhost:20100/test_agent/v1/rag/stats"

# 2. Chat Service (20400)
check_api "POST" "2.1 基础对话" "http://localhost:20400/test_agent/v1/simple_chat" '{"user_input": "你好"}'
check_api "POST" "2.2 知识库对话" "http://localhost:20400/test_agent/v1/kb_chat" '{"query": "如何新增数据库连接？", "kb_name": "yc_guidebook", "top_k": 3, "use_rag": true}'

# 3. Quality Control (20300)
TEST_RESULT_DATA=$(cat <<'EOF'
{
  "mode": 0,
  "user_input": "分析缺陷趋势",
  "business_data": [
    {
      "json_str": "[{\"\u9879\u76ee\":\"\u6d4b\u7ba1\",\"\u4e25\u91cd\":3,\"\u8b66\u544a\":2,\"\u4e00\u822c\":5,\"\u5efa\u8bae\":8,\"\u6539\u8fdb\":1},{\"\u9879\u76ee\":\"\u6d4b\u7ba1AI\",\"\u4e25\u91cd\":1,\"\u8b66\u544a\":0,\"\u4e00\u822c\":3,\"\u5efa\u8bae\":2,\"\u6539\u8fdb\":0}]"
    },
    {
      "json_str": "[{\"\u9879\u76ee\":\"\u6027\u80fd\u6d4b\u8bd5\",\"\u4e25\u91cd\":5,\"\u8b66\u544a\":3,\"\u4e00\u822c\":6,\"\u5efa\u8bae\":10,\"\u6539\u8fdb\":2}]"
    }
  ]
}
EOF
)
check_api "POST" "3.1 智能分析报告" "http://localhost:20300/test_agent/v1/test_result_report" "$TEST_RESULT_DATA"

# 4. Execute Service (20200)
# 4.1 任务拆解
check_api "POST" "4.1 任务拆解" "http://localhost:20200/test_agent/v1/task_split" '{"mode": 0, "step": "查看申请记录", "device": "web"}'

# 4.2 用例拆解
CASE_SPLIT_DATA=$(cat <<'EOF'
{
  "mode": 0, 
  "last_instruction_list": null, 
  "regeneration_case_id": null, 
  "data": [
      {
        "script_id": "myuu-111111",
        "test_case_name": "查询员工的个人信息",
        "test_case_id": "uuid-123001",
        "device": "web",
        "image_list": [],
        "step_list": [
            {
                "idx": 1,
                "step_name": "登录系统",
                "step_description": "输入用户名，密码，登录系统",
                "step_result": "成功打开系统主页面",
                "test_data": "用户名：jay.chou；密码：123456；"
            },
            {
                "idx": 2,
                "step_name": "进入员工中心",
                "step_description": "在系统主页面点击菜单【员工中心】，进入员工中心子页面",
                "step_result": "成功打开员工中心页面",
                "test_data": ""
            },
            {
                "idx": 3,
                "step_name": "执行查询",
                "step_description": "在姓名输入框输入员工姓名，点击搜索按钮",
                "step_result": "页面显示查询结果，包含员工的个人信息",
                "test_data": "员工姓名：周杰伦"
            }
        ]
      },
      {
        "script_id": "myuu-222222",
        "test_case_name": "搜索指定日期的新闻",
        "test_case_id": "uuid-123666",
        "device": "phone",
        "image_list": [],
        "step_list": [
            {
                "idx": 1,
                "step_name": "打开百度",
                "step_description": "找到并打开浏览器，输入地址，回车确认",
                "step_result": "正确打开百度页面",
                "test_data": "地址：www.baidu.com"
            },
            {
                "idx": 2,
                "step_name": "搜索新闻",
                "step_description": "输入日期+新闻,回车确认",
                "step_result": "页面显示搜索结果",
                "test_data": "日期：2025-12-08"
            }
        ]
      }
  ]
}
EOF
)
check_api "POST" "4.2 用例拆解" "http://localhost:20200/test_agent/v1/case_split" "$CASE_SPLIT_DATA"

# 4.3 GUI Agent 决策 (带图)
IMG_PATH="/root/TestAgent/tests/tmp/ex1-001.png"
GUI_AGENT_DATA=$(cat <<'EOF'
{
  "mode": 0,
  "image": "/root/TestAgent/tests/tmp/ex1-001.png",
  "task_description": "点击搜索框"
}
EOF
)
check_api "POST" "4.3 GUI Agent 决策" "http://localhost:20200/test_agent/v1/gui_agent" "$GUI_AGENT_DATA"

# 4.4 执行校验 (带图)
EXECUTE_JUDGE_DATA=$(cat <<'EOF'
{
  "task": "点击按钮",
  "image_before_path": "/root/TestAgent/tests/tmp/ex1-001.png",
  "image_after_path": "/root/TestAgent/tests/tmp/ex1-002.png",
  "expected_res": "页面跳转"
}
EOF
)
check_api "POST" "4.4 执行校验" "http://localhost:20200/test_agent/v1/execute_judge" "$EXECUTE_JUDGE_DATA"

# 5. Vector Storage (20000)
check_api "POST" "5.1 测试点同步" "http://localhost:20000/test_agent_dev/v1/vector_storage" '{"type": 3, "status": false, "data_json": [{"test_point_id": "TP1", "test_point_name": "测试点", "demand_list_id": "D001", "demand_list_name_path": "路径"}]}'
check_api "POST" "5.2 测试用例同步" "http://localhost:20000/test_agent_dev/v1/vector_storage" '{"type": 4, "status": false, "data_json": [{"test_case_id": "TC1", "test_case_name": "测试用例", "test_point_id": "TP1", "test_point_name": "测试点", "test_case_type": "业务功能用例", "case_step": "步骤"}]}'
check_api "POST" "5.3 通用知识同步" "http://localhost:20000/test_agent_dev/v1/vector_storage" '{"type": 1, "status": false, "data_json": [{"knowledge_id": "K001", "knowledge_name": "测试文档", "file_name": "/root/TestAgent/tests/file/test.docx", "knowledge_type": "industry"}]}'


# 6. File Service (20500)
# check_api "GET"  "6.1 列出文件" "http://localhost:20500/test_agent_dev/v1/list?path="
check_api "POST" "6.2 下载文件" "http://localhost:20500/test_agent_dev/v1/download?path=test.txt"

echo -e "\n全量业务测试完成。"
