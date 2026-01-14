"""
FastAPI 文件服务后端
支持在指定目录下进行文件上传和下载
"""

import argparse
import logging
import os
import mimetypes
import shutil
from pathlib import Path
from datetime import datetime
from typing import Dict

import yaml
import uvicorn
from fastapi import FastAPI, File, UploadFile, Query, HTTPException, Body
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(title="File Service")

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 从配置文件读取基础目录（相对路径）
PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = PROJECT_ROOT / "config.yml"

HOST = "0.0.0.0"
PORT = 20500
BASE_DIR = ""

with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)
    file_service = config.get('FILE_SERVICE', {}) if isinstance(config, dict) else {}
    base_dir = (file_service.get('base_dir') or '') if isinstance(file_service, dict) else ''
    base_dir = str(base_dir).strip()
    if not base_dir:
        raise RuntimeError("配置缺失: FILE_SERVICE.base_dir")
    BASE_DIR = base_dir
    HOST = file_service.get('host', '0.0.0.0')
    PORT = file_service.get('port', 20500)

logger.info(f"File Service Configuration: BASE_DIR={BASE_DIR}, HOST={HOST}, PORT={PORT}")

# 确保基础目录存在
os.makedirs(BASE_DIR, exist_ok=True)


# Pydantic models
class FileInfoResponse(BaseModel):
    success: bool
    name: str = None
    path: str = None
    full_path: str = None
    is_dir: bool = None
    size: int = 0
    created_time: str = None
    modified_time: str = None
    mime_type: str = None
    error: str = None


class DeleteRequest(BaseModel):
    path: str = Field(..., description="相对于基础目录的文件或目录路径")


def is_safe_path(base, target):
    """
    检查目标路径是否在基础目录内，防止目录遍历攻击
    """
    base_path = Path(base).resolve()
    target_path = Path(target).resolve()
    try:
        target_path.relative_to(base_path)
        return True
    except ValueError:
        return False


def get_full_path(relative_path):
    """
    根据相对路径获取完整路径
    """
    if not relative_path:
        return BASE_DIR
    
    # 清理路径，移除相对路径标记
    relative_path = relative_path.strip('/').strip('\\')
    full_path = os.path.join(BASE_DIR, relative_path)
    
    # 安全性检查
    if not is_safe_path(BASE_DIR, full_path):
        return None
    
    return full_path


@app.get('/health')
def health():
    """健康检查端点"""
    return JSONResponse({
        'status': 'ok',
        'message': 'File service is running',
        'timestamp': datetime.now().isoformat()
    }, status_code=200)


@app.get('/test_agent_dev/v1/list')
def list_files(path: str = Query('', description="相对于基础目录的路径")):
    """
    列出指定目录下的文件和文件夹
    """
    try:
        full_path = get_full_path(path)
        
        if full_path is None:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        if not os.path.exists(full_path):
            raise HTTPException(status_code=404, detail='Path not found')
        
        if not os.path.isdir(full_path):
            raise HTTPException(status_code=400, detail='Path is not a directory')
        
        items = []
        try:
            for item in os.listdir(full_path):
                item_path = os.path.join(full_path, item)
                item_info = {
                    'name': item,
                    'is_dir': os.path.isdir(item_path),
                    'size': os.path.getsize(item_path) if os.path.isfile(item_path) else 0,
                    'modified_time': datetime.fromtimestamp(os.path.getmtime(item_path)).isoformat()
                }
                items.append(item_info)
        except PermissionError:
            raise HTTPException(status_code=403, detail='Permission denied')
        
        return JSONResponse({
            'success': True,
            'path': path,
            'full_path': full_path,
            'items': items,
            'count': len(items)
        }, status_code=200)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing files: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get('/test_agent_dev/v1/download')
def download_file_get(path: str = Query(None)):
    """
    下载文件 (GET)
    查询参数: path (必需) - 相对于基础目录的文件路径
    """
    try:
        if not path:
            raise HTTPException(status_code=400, detail='path parameter is required')
        
        full_path = get_full_path(path)
        
        if full_path is None:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        if not os.path.exists(full_path):
            raise HTTPException(status_code=404, detail='File not found')
        
        if not os.path.isfile(full_path):
            raise HTTPException(status_code=400, detail='Path is not a file')
        
        filename = os.path.basename(full_path)
        logger.info(f"Downloading file: {full_path}")
        
        return FileResponse(
            full_path,
            media_type='application/octet-stream',
            filename=filename
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error downloading file: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/test_agent_dev/v1/download')
def download_file_post(path: str = Query(None)):
    """
    下载文件 (POST)
    查询参数: path (必需) - 相对于基础目录的文件路径
    """
    try:
        if not path:
            raise HTTPException(status_code=400, detail='path parameter is required')
        
        full_path = get_full_path(path)
        
        if full_path is None:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        if not os.path.exists(full_path):
            raise HTTPException(status_code=404, detail='File not found')
        
        if not os.path.isfile(full_path):
            raise HTTPException(status_code=400, detail='Path is not a file')
        
        filename = os.path.basename(full_path)
        logger.info(f"Downloading file: {full_path}")
        
        return FileResponse(
            full_path,
            media_type='application/octet-stream',
            filename=filename
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error downloading file: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/test_agent_dev/v1/upload')
async def upload_file(file: UploadFile = File(...), path: str = Query('')):
    """
    上传文件
    """
    try:
        target_dir = get_full_path(path)
        
        if target_dir is None:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        os.makedirs(target_dir, exist_ok=True)
        
        filename = os.path.basename(file.filename) if file.filename else ""
        if not filename:
            raise HTTPException(status_code=400, detail='Invalid filename')
        
        save_path = os.path.join(target_dir, filename)
        
        if not is_safe_path(BASE_DIR, save_path):
            raise HTTPException(status_code=400, detail='Invalid save path')
        
        # 保存文件
        contents = await file.read()
        with open(save_path, 'wb') as f:
            f.write(contents)
        
        logger.info(f"File uploaded: {save_path}")
        
        return JSONResponse({
            'success': True,
            'message': 'File uploaded successfully',
            'filename': filename,
            'path': os.path.relpath(save_path, BASE_DIR),
            'full_path': save_path,
            'size': os.path.getsize(save_path)
        }, status_code=200)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading file: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete('/test_agent_dev/v1/delete')
def delete_file(path: str = Query(..., description="相对于基础目录的文件或目录路径")):
    """
    删除文件或目录
    """
    try:
        if not path:
            raise HTTPException(status_code=400, detail='path parameter is required')
        
        full_path = get_full_path(path)
        
        if full_path is None:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        if not os.path.exists(full_path):
            raise HTTPException(status_code=404, detail='Path not found')
        
        if os.path.isfile(full_path):
            os.remove(full_path)
            logger.info(f"File deleted: {full_path}")
        elif os.path.isdir(full_path):
            shutil.rmtree(full_path)
            logger.info(f"Directory deleted: {full_path}")
        
        return JSONResponse({
            'success': True,
            'message': 'File/directory deleted successfully',
            'path': path
        }, status_code=200)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting file: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/test_agent_dev/v1/mkdir')
def create_directory(request_body: DeleteRequest):
    """
    创建目录
    """
    try:
        path = request_body.path
        full_path = get_full_path(path)
        
        if full_path is None:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        if os.path.exists(full_path):
            raise HTTPException(status_code=400, detail='Path already exists')
        
        os.makedirs(full_path, exist_ok=True)
        logger.info(f"Directory created: {full_path}")
        
        return JSONResponse({
            'success': True,
            'message': 'Directory created successfully',
            'path': path,
            'full_path': full_path
        }, status_code=200)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating directory: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get('/test_agent_dev/v1/info')
def get_file_info(path: str = Query(..., description="相对于基础目录的文件或目录路径")):
    """
    获取文件或目录信息
    """
    try:
        if not path:
            raise HTTPException(status_code=400, detail='path parameter is required')
        
        full_path = get_full_path(path)
        
        if full_path is None:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        if not os.path.exists(full_path):
            raise HTTPException(status_code=404, detail='Path not found')
        
        is_dir = os.path.isdir(full_path)
        info = {
            'success': True,
            'name': os.path.basename(full_path),
            'path': path,
            'full_path': full_path,
            'is_dir': is_dir,
            'size': 0 if is_dir else os.path.getsize(full_path),
            'created_time': datetime.fromtimestamp(os.path.getctime(full_path)).isoformat(),
            'modified_time': datetime.fromtimestamp(os.path.getmtime(full_path)).isoformat()
        }
        
        if not is_dir:
            info['mime_type'] = mimetypes.guess_type(full_path)[0] or 'application/octet-stream'
        
        return JSONResponse(info, status_code=200)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting file info: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='File Service')
    parser.add_argument('--host', type=str, default=HOST, help='Host to listen on')
    parser.add_argument('--port', type=int, default=PORT, help='Port to listen on')
    args = parser.parse_args()
    
    logger.info(f"Starting FastAPI File Service")
    logger.info(f"Base directory: {BASE_DIR}")
    logger.info(f"Listening on http://{args.host}:{args.port}")
    
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="info"
    )
