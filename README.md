# 版本：V1.4
# 最后更新时间： 2026.01.13

## 0. 快速开始


## 1. 项目整体结构说明
```
- /TestAgent                             #项目根目录
-- /TestAgent/config.yml                 #项目配置文件
-- /TestAgent/src                        #主程序代码
-- /TestAgent/data                       #临时文件
-- /TestAgent/logs                       #日志
```

# 2. 代码结构说明
--

# 3.配置参数
## (1) 主程序配置参数
```
/TestAgent/config.yml
```
### 端口配置
```
Port:
  vector: 20000     # 向量库服务的默认端口
  generate: 20100   # 智能生成服务的默认端口
  gui-agent: 20200  # 智能执行服务的默认端口
  quality: 20230    # 测试质量管理服务的默认端口
  chat: 20240       # 智能引导助手服务的默认端口
  file: 20500       # 文件服务
```
### 日志配置
```
Log:
  log_dir: "/root/Test-Agent/logs"  # 日志文件保存目录
  filename: "test_agent.log"             # 日志文件名
  level: "WARNING"                       # DEBUG, INFO, WARNING, ERROR
  console: true                          # 控制台是否输出
  rotation:                              # 日志文件切分方式
    mode: "time"                         # time / size
    when: "D"                            # 按天切分
    interval: 7                          # 切分频率
    backup_count: 180                    # 保留最近 180 份（180 天）
  # mode="size" 时,配置 max_bytes 参数,删去 when, interval 参数
```
### 向量库配置
```
Database:
  url: "宿主机IP:19530"                                    # 向量库服务的地址，需要修改为宿主机IP
  token: "root:password"                                  # 默认用户root，密码替换为实际密码（在向量库配置文件中修改）
  db_name: "TestAgent"                                    # 向量库名，不用改
```
### 文件服务器地址
```
FILE_SERVER:
  url: "http://cctp.northking.net/api/cctp-files/pub/download"  # 替换为实际的文件服务器地址（应用程序部署的IP）
```

### 生成服务demand_list接口处理相关路径配置
```
不建议修改
```

### 生成大模型配置
```
LLM:
  url: "http://宿主机IP:20240/v1"          #改IP
  model_name: "qwen25vl"                  #不能修改
  api_key: "xxxxxxxx"                     #网关鉴权参数，默认任意值
```

### 多模态大模型配置（可以跟LLM是同一个）
```
LVM:
  url: "http://宿主机IP:20240/v1"          #改IP
  model_name: "qwen25vl"                  #不能修改
  api_key: "xxxxxxxx"                     #网关鉴权参数，默认任意值
```

### Embedding 模型配置
```
local_embedding:
  url: "http://宿主机IP:20120" #改IP
```

### Rerank 配置
```
不建议修改
```

### GUI-Agent模块配置
```
GUI:
  ocr_server: "实际IP:20211"                                                      # OCR模型，gRPC协议
  gui_actor_server: "http://实际IP:20220/test_agent/v1/gui_actor"                 # UI元素定位模型，http协议  
```

### 文件服务配置
```
FILE_SERVICE:
  url: "http://api.cv.dev.northking.net"
  base_dir: "/root/TestAgent/data/test_agent_file"  # 文件服务的基础目录
```

## (2) 向量库配置参数(user.yaml)
```
# 目前的部署包只需要修改密码，如果需要配置端口等操作，请仔细阅读后修改standalone_embed.sh
# Extra config to override default milvus.yaml
common:
  security:
    authorizationEnabled: true
    # Set the root password
    rootPassword: "password"
