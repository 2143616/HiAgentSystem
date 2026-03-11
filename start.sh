#!/usr/bin/env bash
set -e

# 使用 Python 安全解析 YAML 配置
get_config() {
  local section=$1
  local key=$2
  python3 -c "import yaml; config=yaml.safe_load(open('/root/TestAgent/config.yml')); print(config.get('$section', {}).get('$key', ''))"
}

# 服务列表：文件:配置键名
declare -A SERVICES=(
  [vector_storage.py]="vector"
  [generate_service.py]="generate"
  [execute_service.py]="gui-agent"
  [chat_service.py]="chat"
  [quality_control.py]="quality"
  [file_service.py]="file"
)

# 1. 动态获取日志目录（自动处理引号）
LOG_DIR=$(get_config "Log" "log_dir")
if [ -z "$LOG_DIR" ]; then
  LOG_DIR="/var/log/app"
fi
mkdir -p "$LOG_DIR"

# 启动函数
start_service(){
  local py=$1
  local key=$2
  # 2. 动态获取端口
  local port=$(get_config "Port" "$key")
  
  if [ -z "$port" ]; then
    echo "[!] Error: Could not find port for $key in config.yml"
    return 1
  fi

  echo "[*] Starting $py on port $port (config key: $key) ..."
  # 设置 PYTHONPATH 确保能找到 src 包
  export PYTHONPATH=$PYTHONPATH:/root/TestAgent
  # 用 python 直接启动，监听 0.0.0.0
  python "/root/TestAgent/src/service/$py" --host 0.0.0.0 --port "$port" \
       >> "$LOG_DIR/${port}.log" 2>&1 &
  echo $! >> /tmp/pids          # 记录 pid，便于优雅退出
}

# 依次启动
for py in "${!SERVICES[@]}"; do
  start_service "$py" "${SERVICES[$py]}"
done

echo "[+] All services started. Ports: ${SERVICES[*]}"

# 信号处理：收到 SIGTERM/SIGINT 时关闭
shutdown(){
  echo "[-] Shutdown signal received, stopping services..."
  while read -r pid; do
    kill -TERM "$pid" 2>/dev/null || true
  done < /tmp/pids
  wait
  exit 0
}
trap shutdown TERM INT

# 保持容器前台运行
tail -F "$LOG_DIR"/*.log



