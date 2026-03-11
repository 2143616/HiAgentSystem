#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgentDev
Author  : huxing
Date    : 2025-12-08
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
from prompts import split_case_prompt
# 导入工具配置
from utils import pil_to_b64, extract_and_parse_json
# 设置当前目录
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = "/root/TestAgent"


class Case_Split:
    def __init__(self):
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("Case-Split 模块初始化...")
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
        self.logger.info("Case-Split 初始化完成...")
        
    def infer(self, case=None, img_lis=None, device_type="web"):
        #入参缺失判定
        final_res = None
        if not case:
            self.logger.error("缺少目标任务...", exc_info=True)
            return final_res
        
        #提示词构建
        try:
            system_prompt = split_case_prompt.NAV_SYSTEM.format(_APP=device_type, _ACTION_SPACE=split_case_prompt.ACTION_MAP[device_type]) + split_case_prompt.NAV_FORMAT + split_case_prompt.EXAMPLE
            query = split_case_prompt.QUERY.format(_TASK=case)

            # 允许不传图像，直接通过task进行步骤拆解
            if not img_lis:
                self.logger.info("no images input, generate with text only...", exc_info=False)
                system_prompt = system_prompt.replace("Given a test case and reference images", "Given a test case")
                content = [{"type": "text", "text": query}]
            else:
                content = [{"type": "text", "text": "Here are the reference images:"}]
                for img in img_lis:                    
                    content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}})
                content.append({"type": "text", "text": query})


            self.logger.debug(f"system prompts:\n {system_prompt}")
            self.logger.debug(f"user query:\n {query}")
            schema = split_case_prompt.get_nav_schema(device_type)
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
            #print(f"aliyun result: {result}")
            self.logger.debug(f"BaseModel Feedback: {result}")
            final_res = extract_and_parse_json(result)
            tokens = json.loads(completion.model_dump_json())["usage"]["total_tokens"]
            self.logger.debug(f"tokens usage: {tokens}")
            self.logger.debug(f"final result: {final_res}")
        except Exception as e:
            self.logger.error("结果解析失败...", exc_info=True)

        return final_res


if __name__ == '__main__':
    splitor = Case_Split()
    img_dir = "./tmp/case1208"
    img_lis = []
    for img_name in os.listdir(img_dir):
        img_path = os.path.join(img_dir, img_name)
        img_pil = Image.open(img_path)
        img_b64 = pil_to_b64(img_pil)
        img_lis.append(img_b64)

    case = '''
{
  "test_case_name": "支持分页展示所有数据申请信息",
  "steps": [
    {
      "step_name":"登录平台并进入数据管理平台-数据申请列表页面",
      "idx":1,
      "step_description": "打开平台，【使用普通用户权限账号登录平台】，点击进入数据管理平台的数据申请列表页面",      
      "step_result": "成功登录系统，并正确显示数据申请列表页面。",
      "test_data": ""
    },
    {
      "step_name":"检查分页展示功能",
      "idx":2,
      "step_description": "在数据申请列表页面中，向下滚动到页码处，点击上一页、下一页按钮以及指定每页显示条数和点击页码跳转。",
      "step_result": "系统能够正确地按照设定的条件进行分页，并且每一页的数据展示是正确的。",
      "test_data": ""
    }
  ]
}
'''
    start = time.time()
    final_res = splitor.infer(case=case, img_lis=img_lis)
    cost = time.time() - start

    print("----------FINAL RESULT----------")
    for res in final_res["list"]:
        print(res)
    print(f"Total time: {cost:.2f} s")










