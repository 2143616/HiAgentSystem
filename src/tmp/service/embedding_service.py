from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
import json
import logging
import re

# 初始化 FastAPI 应用
app = FastAPI(
    title="Ollama 兼容文本嵌入服务",
    description="兼容 Ollama API 格式的文本嵌入服务，使用 BGE-M3 模型",
    version="1.0.0"  # 更新版本号
)

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("embedding_service")

# 加载模型
try:
    model_path = '/workspace/Test-Agent/BAAI/bge-m3'
    logger.info(f"正在加载模型: {model_path}")
    model = SentenceTransformer(model_path)
    logger.info("模型加载成功")
except Exception as e:
    logger.error(f"模型加载失败: {str(e)}")
    raise RuntimeError("无法加载嵌入模型") from e

# 定义 Pydantic 模型
class OllamaEmbeddingRequest(BaseModel):
    """Ollama 兼容嵌入请求模型"""
    model: str  # 模型名称
    prompt: str  # 单个文本提示
    
    class Config:
        schema_extra = {
            "example": {
                "model": "bge-m3:latest",
                "prompt": "The sky is blue because of Rayleigh scattering"
            }
        }

class OllamaEmbeddingResponse(BaseModel):
    """Ollama 兼容嵌入响应模型"""
    embedding: list[float]  # 单个文本的嵌入向量
    
    class Config:
        schema_extra = {
            "example": {
                "embedding": [0.12, -0.34, 0.56]  # 示例向量
            }
        }

# 健康检查端点
@app.get("/", tags=["健康检查"])
async def health_check():
    """服务健康检查"""
    return {
        "status": "ok",
        "message": "Ollama 兼容文本嵌入服务运行正常",
        "model": model_path,
        "version": app.version,
        "supported_api": "/api/embeddings",
        "usage": "curl http://localhost:11435/api/embeddings -d '{\"model\": \"bge-m3:latest\", \"prompt\": \"文本内容\"}'"
    }

# Ollama 兼容嵌入端点
@app.post("/api/embeddings", response_model=OllamaEmbeddingResponse, tags=["嵌入服务"])
async def ollama_embed(request: Request):
    """
    为输入的文本生成嵌入向量（兼容 Ollama API 格式）
    
    支持原始 curl 命令格式：
    curl http://localhost:11435/api/embeddings -d '{
      "model": "bge-m3:latest",
      "prompt": "文本内容"
    }'
    """
    try:
        # 获取原始请求体
        body_bytes = await request.body()
        body_str = body_bytes.decode("utf-8")
        
        logger.debug(f"原始请求体: {body_str}")
        
        # 尝试解析 JSON
        try:
            # 尝试直接解析为 JSON
            body = json.loads(body_str)
            logger.info("成功解析 JSON 请求体")
        except json.JSONDecodeError:
            # 如果不是标准 JSON，尝试处理 curl -d 格式
            logger.info("尝试处理 curl -d 格式")
            
            # 处理可能的换行符和空格
            cleaned_str = re.sub(r'\s+', ' ', body_str).strip()
            
            # 尝试解析为键值对
            if '=' in cleaned_str:
                # 处理 application/x-www-form-urlencoded 格式
                from urllib.parse import parse_qs
                parsed = parse_qs(cleaned_str)
                body = {k: v[0] for k, v in parsed.items()}
                logger.info("解析为表单数据")
            else:
                # 尝试解析为 JSON（可能缺少引号）
                try:
                    # 添加缺失的引号
                    fixed_str = re.sub(r'(\w+):', r'"\1":', cleaned_str)
                    body = json.loads(fixed_str)
                    logger.info("修复并解析 JSON")
                except:
                    # 最后尝试：处理单引号问题
                    try:
                        body = json.loads(cleaned_str.replace("'", '"'))
                        logger.info("替换单引号为双引号并解析")
                    except Exception as e:
                        logger.error(f"无法解析请求体: {str(e)}")
                        raise HTTPException(status_code=400, detail="无法解析请求体")
        
        # 验证请求体
        if "model" not in body or "prompt" not in body:
            logger.warning(f"无效请求体: {body}")
            raise HTTPException(status_code=400, detail="缺少必要字段: model 或 prompt")
        
        model_name = body["model"]
        prompt_text = body["prompt"]
        
        logger.info(f"收到嵌入请求，模型: {model_name}, 文本: {prompt_text}")
        
        # 检查文本是否为空
        if not prompt_text.strip():
            logger.warning("收到空文本")
            return {"embedding": []}
        
        # 生成嵌入向量
        embedding = model.encode([prompt_text])[0].tolist()
        
        logger.info(f"成功生成嵌入向量")
        return {"embedding": embedding}
    
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"处理嵌入请求时出错: {str(e)}")
        raise HTTPException(status_code=500, detail="内部服务器错误")

# 运行服务
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app, 
        host="0.0.0.0",  # 允许所有网络接口访问
        port=11435,
        log_level="info"
    )
