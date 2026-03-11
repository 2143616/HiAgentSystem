# coding:utf-8
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import base64
import json
import time
import asyncio
from PIL import Image
from io import BytesIO
import datetime
import os
import sys

# 添加路径以导入自定义模块
sys.path.append("/home/Test-Agent-Poc")
sys.path.append("/home/Test-Agent-Poc/gui-agent")
from infer_qwvl_with_omni import GUI_Agent
from utils import draw_action_on_image_xyxy

# 初始化 FastAPI 应用
app = FastAPI(title="GUI Agent API", version="1.0")

# 允许跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许的前端来源
    allow_credentials=False,
    allow_methods=["*"],  # 允许所有 HTTP 方法
    allow_headers=["*"],  # 允许所有头部
)

# 心跳请求
@app.get("/healthCheck")
def health_check():
    return "OK"

# 初始化 Agent
agent = GUI_Agent('/home/Test-Agent-Poc/config.yml')

# 请求体模型
class GUIAgentRequest(BaseModel):
    mode: int = 0
    image: str  # base64 string
    task_description: str
    split: str = "web"
    elem_dic: dict = None
    box_dic: dict = None

@app.post("/test_agent/v1/gui_agent")
async def gui_agent_endpoint(req: GUIAgentRequest):
    try:
        image_data = req.image
        task = req.task_description
        split = req.split

        if not image_data or not task:
            raise HTTPException(status_code=400, detail="image and task_description are required")

        if req.mode == 1 and (not req.elem_dic or not req.box_dic):
            raise HTTPException(status_code=400, detail="elem_dic and box_dic are required in mode 1")

        # 解码图像
        try:
            image_bytes = base64.b64decode(image_data)
            image = Image.open(BytesIO(image_bytes))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to decode image: {str(e)}")

        # 调用 agent
        start = time.time()
        action_lis, icon_base64, elem_dic, box_dic = await agent.visual_navigation(
            img_base64=image_data,
            task=task,
            split=split,
        )
        infer_time = time.time() - start

        # 绘制动作
        if action_lis:
            for k, action in enumerate(action_lis):
                image = draw_action_on_image_xyxy(image, action, k, agent.font_path)
        else:
            action_lis = [{"action": None, "value": None, "bbox": None, "reason": "未找到指定元素"}]

        # 图像转 base64
        buffered = BytesIO()
        image.save(buffered, format="PNG")
        final_image_base64 = base64.b64encode(buffered.getvalue()).decode("utf-8")

        return {
            "action_lis": action_lis,
            "inference_time": f"{infer_time:.2f} s",
            "process_image": icon_base64,
            "final_image": final_image_base64,
            "elem_dic": elem_dic,
            "box_dic": box_dic
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# 启动命令（可选，建议用 uvicorn 命令行）
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("execute_service:app", host="0.0.0.0", port=30200)










