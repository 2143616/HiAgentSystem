import yaml
from pathlib import Path
import os

def find_config_file():
    """
    智能查找配置文件，兼容两种运行方式：
    1. 从根目录运行: python RAG_workspace_public_copy/app.py
    2. 从RAG_workspace_public目录运行: python app.py
    """
    project_root = Path(__file__).resolve().parents[3]
    config_path = project_root / "config.yml"
    if config_path.exists():
        return config_path
    raise FileNotFoundError(f"找不到配置文件 config.yml: {config_path}")

def load_config(config_path=None):
    """
    加载 YAML 配置文件
    """
    if config_path is None:
        config_file = find_config_file()
    else:
        config_file = Path(config_path)
        if not config_file.is_absolute():
            config_file = (Path.cwd() / config_file).resolve()
    
    if not config_file.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_file}")
    
    with open(config_file, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)
    
def get_LLM_config_aliyun(config_path=None):
    """
    获取API密钥,模型地址，模型名称
    """
    config = load_config(config_path)
    return config.get('LLM', {})

def get_LLM_config(config_path=None):
    """
    读取 LLM 配置（统一从 config.yml 的 LLM 节）
    """
    config = load_config(config_path)
    # return config.get('LLM_78', {})
    return config.get('LLM', {})

def get_embed_config(config_path=None):
    """
    读取 Embedding 模型配置（统一从 config.yml 的 EMBEDDING 节）
    """
    config = load_config(config_path)
    # 旧实现（已废弃）：从 EMBEDDING_78 读取
    # return config.get('EMBEDDING_78', {})
    return config.get('EMBEDDING', {})

def get_database_config(config_path=None):
    """
    获取数据库配置
    """
    config = load_config(config_path)
    # print("配置文件：",config)
    # print("数据库配置：",config.get('Database', {}))
    return config.get('Database', {})

def get_local_embed_config(config_path=None):
    """
    获取本地 embedding/rerank 服务配置（local_embedding）。
    """
    config = load_config(config_path)
    return config.get('local_embedding', {})

def get_local_embedding_service_config(config_path=None):
    """
    获取本地 embedding/rerank 统一服务配置（local_embedding）。
    """
    config = load_config(config_path)
    return config.get('local_embedding', {})

def get_demand_list_config(config_path=None):
    config = load_config(config_path)
    return config.get('DEMAND_LIST_CONFIG', {})

def get_image_describe_config(config_path=None):
    config = load_config(config_path)
    return config.get('IMAGE_DESCRIBE_URL', {})

if __name__ == "__main__":
    get_database_config()
