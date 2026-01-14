#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgent
Author  : huxing
Date    : 2025-09-17
"""
import base64
from io import BytesIO
import json
from openai import OpenAI
import os
from PIL import Image
import requests
import sys
import yaml
#添加系统路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
# 导入日志配置
from log_set import LogManager
# 导入提示词配置
from prompts import execute_prompt
# 导入工具配置
from utils import pil_to_b64, extract_and_parse_json
# 设置当前目录
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = "/root/TestAgent"


def concat_images_vertically(*b64_list):
    """
    把任意张 base64 png 拼成一张长图，返回 base64 字符串。
    空图（None）自动跳过。
    """
    imgs = []
    for b64 in b64_list:
        if b64:
            imgs.append(Image.open(BytesIO(base64.b64decode(b64))))
    if not imgs:
        raise ValueError("至少提供一张有效图片")
    # 等宽拼接
    width = max(i.width for i in imgs)
    # 统一宽度
    resized = []
    for im in imgs:
        if im.width != width:
            im = im.resize((width, int(im.height * width / im.width)), Image.LANCZOS)
        resized.append(im)
    total_height = sum(i.height for i in resized)
    target = Image.new("RGB", (width, total_height), (255, 255, 255))
    y = 0
    for im in resized:
        target.paste(im, (0, y))
        y += im.height
    return target


class Execution_Judgment:
    def __init__(self):
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("Excution-Judgment 模块初始化...")
        try:
            config_file = os.path.join(ROOT_DIR, "config.yml")
            with open(config_file, 'r') as f:
                config = yaml.safe_load(f)
            self.logger.debug("配置文件加载成功...")
        except Exception as e:
            self.logger.error("配置文件加载失败...", exc_info=True)
        try:
            self.file_path = config['FILE_SERVICE']['base_dir']
            self.logger.debug(f"load file_path: {self.file_path}") 
            self.lvm_server = config['LVM']['url']
            self.lvm_api_key = config['LVM']['api_key']
            self.lvm_model = config['LVM']['model_name']
            self.logger.debug(f"lvm server url: {self.lvm_server}")  
            self.logger.debug(f"lvm model name: {self.lvm_model}")
        except Exception as e:
            self.logger.error("配置参数加载失败...", exc_info=True)
        self.logger.info("Task-Split 初始化完成...")    

    def infer_single_step(self, step=None, expected_res=None,
                          img_before=None, img_execute=None, img_after=None,
                          device_type="web"):
        final_res = None
        if not step or not expected_res:
            self.logger.error("缺少目标任务或预期结果...")
            return final_res
        if not img_after:          # 至少要有 after
            self.logger.error("缺少原始图像...")
            return final_res
        device_type = device_type or "web"

        # --- qwen25vl单次请求只支持单张图像，因此将输入拼成一张长图 ---
        try:
            concat_image = concat_images_vertically(img_before, img_execute, img_after)            
        except Exception as e:
            self.logger.error("图像拼接失败...", exc_info=True)
            return final_res
        # 存储临时图像
        try:
            file_dir = os.path.join(self.file_path, "execute_judge")
            os.makedirs(file_dir, exist_ok=True)
            image_path = os.path.join(file_dir, "temp.png")
            concat_image.save(image_path)
        except Exception as e:
            self.logger.error("临时图像文件存储失败...", exc_info=True)

        # 构造请求：content 里只放一张图 + 文字
        concat_b64 = pil_to_b64(concat_image)
        system_prompt = (execute_prompt.JUDGE_SYSTEM.format(_APP=device_type) +
                         execute_prompt.JUDGE_FORMAT +
                         execute_prompt.EXAMPLE)
        query = f"The task is: {step}. And the expected result is: {expected_res}"

        content = [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{concat_b64}"}},
            {"type": "text", "text": query}
        ]

        # 调用模型
        try:
            client = OpenAI(api_key=self.lvm_api_key, base_url=self.lvm_server)
            completion = client.chat.completions.create(
                model=self.lvm_model,
                messages=[
                    {"role": "system", "content": [{"type": "text", "text": system_prompt}]},
                    {"role": "user",   "content": content}
                ]
            )
        except Exception as e:
            self.logger.error("调用模型失败...", exc_info=True)
            return final_res

        # 解析返回
        try:
            result = completion.choices[0].message.content
            final_res = extract_and_parse_json(result)
            tokens = completion.usage.total_tokens
            self.logger.debug(f"tokens usage: {tokens}")
        except Exception as e:
            self.logger.error("结果解析失败...", exc_info=True)

        return final_res




if __name__ == '__main__':
    judgmentor = Execution_Judgment()
    step = "修改数据集名称为'bbb'."
    expected_res = "数据集名称输入框显示'bbb'."
    img_before = pil_to_b64(Image.open("./tmp/ex1-001.png"))
    img_during = pil_to_b64(Image.open("./tmp/ex1-002.png"))
    img_after = pil_to_b64(Image.open("./tmp/ex1-003.png"))

    import time    
    start = time.time()
    final_res = judgmentor.infer_single_step(step=step, expected_res=expected_res, img_before=img_before, img_execute=img_during, img_after=img_after)
    cost = time.time() - start

    print("--------------------")
    print(f"TASK: {step}")
    print(f"Expected result is: {expected_res}")
    print(f"FINAL RESULT:\n {final_res}")
    print(f"Total time: {cost:.2f} s")















