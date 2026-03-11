#!/bin/bash

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[0;33m'
NC='\033[0m'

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
    
    echo -e "响应内容: $response"
    
    if [[ $response == *"000000"* ]] || [[ $response == *"OK"* ]] || [[ $response == *"success\":true"* ]]; then
        echo -e "${GREEN}结论: 成功${NC}"
    else
        echo -e "${RED}结论: 失败${NC}"
    fi
    echo -e "------------------------------------------------------------\n"
}

URL_BASE="http://localhost:20220"
# 使用相对路径获取测试数据图片
IMG_PATH="$(dirname "$0")/tmp/ex1-001.png"

if [ ! -f "$IMG_PATH" ]; then
    echo -e "${RED}错误: 找不到测试图片 $IMG_PATH${NC}"
    exit 1
fi

# 将图片转换为 base64
IMG_B64=$(base64 -w 0 "$IMG_PATH")

echo -e "开始 gui-actor 服务直接测试 (使用数据: $(basename $IMG_PATH))...\n"

check_api "GET" "1. 健康检查" "$URL_BASE/healthCheck"

check_api "POST" "2. GUI Actor 坐标预测" "$URL_BASE/test_agent/v1/gui_actor" "{\"image\": \"$IMG_B64\", \"task\": \"点击屏幕中央\", \"topk\": 1}"

check_api "POST" "3. YOLO 图标检测" "$URL_BASE/test_agent/v1/yolo_infer" "{\"image\": \"$IMG_B64\"}"

check_api "POST" "4. OCR 文本识别" "$URL_BASE/test_agent/v1/ocr_infer" "{\"image\": \"$IMG_B64\"}"

