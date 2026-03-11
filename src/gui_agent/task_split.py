#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env GUIAgent  (/home/cv_team/miniforge3/envs/GUIAgent)
Author  : huxing
Date    : 2025-09-09
"""
import json
from openai import OpenAI
import os
from PIL import Image
import sys
import time
import yaml
#添加系统路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
# 导入日志配置
from log_set import LogManager
# 导入提示词配置
from prompts import split_task_prompt
# 导入工具配置
from utils import pil_to_b64, extract_and_parse_json
# 设置当前目录
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = "/root/TestAgent"


class Task_Split:
    def __init__(self):
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("Task-Split 模块初始化...")
        try:
            config_file = os.path.join(ROOT_DIR, "config.yml")
            with open(config_file, 'r') as f:
                config = yaml.safe_load(f)              
            self.logger.debug("配置文件加载成功...")
        except Exception as e:
            self.logger.error("配置文件加载失败...", exc_info=True)
        try:
            self.lvm_server = config['LVM']['url']
            self.lvm_api_key = config['LVM']['api_key']
            self.lvm_model = config['LVM']['model_name']
            self.logger.debug(f"lvm server url: {self.lvm_server}")  
            self.logger.debug(f"lvm model name: {self.lvm_model}")
        except Exception as e:
            self.logger.error("配置参数加载失败...", exc_info=True)
        self.logger.info("Task-Split 初始化完成...")
        
    def infer(self, mode=0, task=None, img_base64=None, last_res=None, re_number=None, device_type="web"):
        #入参缺失判定
        final_res = None
        if not mode:
            mode = 0
        if not task:
            self.logger.error("缺少目标任务...", exc_info=True)
            return final_res
        if not device_type:
            device_type = "web"
        #提示词构建
        try:
            if mode == 0:                                    
                system_prompt = split_task_prompt.NAV_SYSTEM.format(_APP=device_type, _ACTION_SPACE=split_task_prompt.ACTION_MAP[device_type]) + split_task_prompt.NAV_FORMAT + split_task_prompt.EXAMPLE
                query = f"The task is: {task}"
            elif mode == 1:                
                if not last_res or not re_number:
                    self.logger.error("缺少初始生成结果或重新生成指令编号...", exc_info=True)
                    return final_res
                system_prompt = split_task_prompt.NAV_SYSTEM.format(_APP=device_type)
                query = split_task_prompt.EXAMPLE_1.format(_TASK=task, _LAST_RES=last_res, _RE_NUMBER=re_number)
            elif mode == 2:
                if not last_res:
                    self.logger.error("缺少初始生成结果...", exc_info=True)
                    return final_res
                system_prompt = split_task_prompt.NAV_SYSTEM.format(_APP=device_type)
                query = split_task_prompt.EXAMPLE_2.format(_TASK=task, _LAST_RES=last_res)

            # 允许不传图像，直接通过task进行步骤拆解
            if not img_base64:
                self.logger.info("no img_base64 input, generate with task only...", exc_info=True)
                system_prompt = system_prompt.replace("Given a task and a ScreenShot", "Given a task")
                content = [{"type": "text", "text": query}]
            else:
                content = [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_base64}"}},
                    {"type": "text", "text": query}
                ]
            
            self.logger.debug(f"system prompts:\n {system_prompt}")
            self.logger.debug(f"user query:\n {query}")
            schema = split_task_prompt.get_nav_schema(device_type)
            self.logger.debug(f"json schema:\n {schema}")
            #调用模型
            client = OpenAI(api_key=self.lvm_api_key, base_url=self.lvm_server)
            completion = client.chat.completions.create(
                model=self.lvm_model,
                temperature=0.0,
                max_tokens=4096,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                      "name": "NAVSteps",
                      "schema": schema
                    }
                },
                messages=[
                    {
                        "role": "system",
                        "content": [{"type":"text","text": system_prompt}]
                    },
                    {
                        "role": "user",
                        "content": content
                    }
                ]
            )
        except Exception as e:
            self.logger.error("调用模型失败...", exc_info=True)
            return final_res
        #生成结果处理
        try:
            result = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
            print(f"aliyun result: {result}")
            self.logger.debug(f"aliyun result: {result}")
            final_res = extract_and_parse_json(result)
            tokens = json.loads(completion.model_dump_json())["usage"]["total_tokens"]
            self.logger.debug(f"tokens usage: {tokens}")
            self.logger.debug(f"final result: {final_res}")
        except Exception as e:
            self.logger.error("结果解析失败...", exc_info=True)

        return final_res


if __name__ == '__main__':
    task_split = Task_Split()
    img = "./tmp/20250417.png"
    img_pil = Image.open(img)
    img_b64 = pil_to_b64(img_pil)
    #task = "根据姓名、部门、邮箱，精确搜索员工。"
    #task = "搜索今天的新闻"
    #task = "断言文本'请输入验证码'，存在则登录"
    #task = "输入用户名张三，输入密码12324"
    #task = "右滑找到并打开EDM，输入用户名zhangsan和密码123245登录"
    task = "登录系统"
    last = [{'num': 1, 'action': 'INPUT', 'description': '在姓名输入框中输入员工姓名。', 'element': True}, {'num': 2, 'action': 'SELECT', 'description': '选择部门下拉菜单中的目标部门。', 'element': True}, {'num': 3, 'action': 'INPUT', 'description': '在邮箱输入框中输入员工邮箱。', 'element': True}, {'num': 4, 'action': 'CLICK', 'description': '点击查询按钮进行搜索。', 'element': True}]
    num = 2
    start = time.time()
    #final_res = task_split.infer(0, task)
    #final_res = task_split.infer(1, task, None, last, num)
    #final_res = task_split.infer(2, task, None, last)
    final_res = task_split.infer(mode=0, task=task, img_base64=None, device_type="web")
    #final_res = task_split.infer(1, task, img_b64, last, num)
    #final_res = task_split.infer(2, task, img_b64, last)
    cost = time.time() - start

    print("--------------------")
    print(f"TASK:\n {task}")
    print(f"FINAL RESULT:\n {final_res}")
    print(f"Total time: {cost:.2f} s")










