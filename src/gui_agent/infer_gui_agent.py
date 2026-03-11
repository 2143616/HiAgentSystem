#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env GUIAgent  (/home/nlp/miniforge3/envs/GUIAgent)
Author  : huxing
Date    : 2025-09-02
"""
import base64
from io import BytesIO
import numpy as np
import os
from PIL import Image
import re
import requests
import sys
import time
import yaml
#添加系统路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
# 导入日志配置
from log_set import LogManager
# 导入工具配置
from utils import predict_yolo, predict_ocr, remove_overlap, is_in_box, pil_to_b64, draw_bbox_on_image, draw_all_bbox_on_image, distance_point_and_bbox, pad_to_square
# 设置当前目录
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = "/root/TestAgent"


class GUI_Agent:
    def __init__(self):
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("GUI-Agent 模块初始化...")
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
            #self.ocr_server = config['GUI']['ocr_server'].rstrip("/") + "/v2/models/ocr/infer"
            self.ocr_server = config['GUI']['gui_actor_server'].rstrip("/") + "/test_agent/v1/ocr_infer"
            self.icon_detect_server = config['GUI']['gui_actor_server'].rstrip("/") + "/test_agent/v1/yolo_infer"
            self.gui_actor_server = config['GUI']['gui_actor_server'].rstrip("/") + "/test_agent/v1/gui_actor"
            self.logger.debug(f"load ocr_server: {self.ocr_server}")
            self.logger.debug(f"load icon_detect_server: {self.icon_detect_server}") 
            self.logger.debug(f"load gui_actor_server: {self.gui_actor_server}")
            self.logger.debug("全部配置参数加载成功...")
        except Exception as e:
            self.logger.error("配置参数加载失败...", exc_info=True)
        self.logger.info("GUI-Agent 初始化完成...")

    def get_parsed_image(self, image, box_threshold=0.05, iou_threshold=0.1):
        # 临时存储文件（base64转png）
        image_source = np.array(image)
        h, w, _ = image_source.shape
        try:
            file_dir = os.path.join(self.file_path, "gui_agent")
            os.makedirs(file_dir, exist_ok=True)
            image_path = os.path.join(file_dir, "temp.png")
            image.save(image_path)
        except Exception as e:
            self.logger.error("临时图像文件存储失败...", exc_info=True)
        # icon_detect
        try:
            xyxy = []
            yolo_start = time.time()
            res_yolo = predict_yolo(image_path, self.icon_detect_server)
            if res_yolo:
                xyxy = res_yolo["boxes"]
            yolo_time = time.time() - yolo_start
            self.logger.debug(f"yolo infer time: {yolo_time:.2f}s")
        except Exception as e:
            self.logger.error("YOLO检测失败...", exc_info=True)
        # ocr
        try:
            ocr_bbox_elem = []
            ocr_start = time.time()
            ocr_res = predict_ocr(image_path, self.ocr_server)                        
            #rec_polys = ocr_res['rec_polys']
            #rec_texts = ocr_res['rec_texts']
            if ocr_res:
                for res in ocr_res:
                    bbox = res["box"]                    
                    bbox_xyxy = [bbox[0][0]/w, bbox[0][1]/h, bbox[2][0]/w, bbox[2][1]/h]                
                    txt = res["text"]
                    filtered_string = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', '', txt)
                    if filtered_string and len(filtered_string) >= 2:
                        ocr_bbox_elem.append({'type': 'text', 'bbox': bbox_xyxy, 'interactivity': False, 'content': txt})
            ocr_time = time.time() - ocr_start
            self.logger.debug(f"ocr infer time: {ocr_time:.2f}s")
        except Exception as e:
            self.logger.error("OCR检测失败...", exc_info=True)
        # nms
        try:
            nms_start = time.time()
            icon_bbox_elem = [{'type': 'icon', 'bbox': box, 'interactivity': True, 'content': None} for box in xyxy]
            self.logger.debug(f"icon number: {len(icon_bbox_elem)}")
            self.logger.debug(f"ocr number: {len(ocr_bbox_elem)}")        
            filtered_boxes = remove_overlap(boxes=icon_bbox_elem, iou_threshold=iou_threshold, ocr_bbox=ocr_bbox_elem)
            nms_time = time.time() - nms_start
            self.logger.debug(f"filtered_box number: {len(filtered_boxes)}")
            self.logger.debug(f"nms time: {nms_time:.2f} s")
        except Exception as e:
            self.logger.error("NMS处理失败...", exc_info=True)
        # 中间结果处理
        try:
            box_dic = {}
            for i, icon in enumerate(filtered_boxes):
                box_dic[str(i)] = icon['bbox']
            parsed_image = image.copy()
            draw_start = time.time()
            try:
                parsed_image = draw_all_bbox_on_image(parsed_image, filtered_boxes)
            except Exception as e:
                self.logger.error(f"Draw icon {i} error:", exc_info=True)            
            draw_time = time.time() - draw_start
            self.logger.debug(f"draw box time: {draw_time:.2f} s")
        except Exception as e:
            self.logger.error("图像UI检测中间结果处理失败...", exc_info=True)

        return parsed_image, box_dic

    def visual_navigation(self, mode=0, img_base64=None, parsed_img_base64=None, box_dic=None, task=None):                
        final_res = None
        if not mode:
            mode = 0
        if not img_base64:
            self.logger.error("缺少原始图像...", exc_info=True)            
            return final_res, img_base64, parsed_img_base64, box_dic
        #打开图像
        try:
            image = Image.open(BytesIO(base64.b64decode(img_base64)))
        except Exception as e:
            self.logger.error("打开原始图像失败...", exc_info=True)
        #初次推理
        if int(mode) == 0:
            #解析图像
            try:
                st1 = time.time()
                parsed_image, box_dic = self.get_parsed_image(image)
                ct1 = time.time() - st1
                self.logger.debug(f"Parsed time: {ct1:.2f}s")                
            except Exception as e:
                self.logger.error("图像解析失败...", exc_info=True)
            #临时存储
            try:
                file_dir = os.path.join(self.file_path, "gui_agent")
                if not os.path.exists(file_dir):
                    print(f"创建目录: {file_dir}")
                    os.makedirs(file_dir, exist_ok=True)  
                parsed_image.save(os.path.join(file_dir, "tmp_omni.png"))            
                parsed_img_base64 = pil_to_b64(parsed_image)
                self.logger.debug(f"Parsed image saved as {os.path.join(file_dir, 'tmp_omni.png')}")
            except Exception as e:
                self.logger.error("解析图像存储失败...", exc_info=True)
        
        if not parsed_img_base64:
            self.logger.error("缺少已解析图像...", exc_info=True)
        if not box_dic:
            self.logger.error("缺少解析结果...", exc_info=True)

        #根据图像解析结果，获取UI定位
        try:
            result_xy = None
            st2 = time.time()
            request_data = {
                "image": img_base64,
                "task": task,
                "topk": 1
            }            
            response = requests.post(self.gui_actor_server, json=request_data)
            ct2 = time.time() - st2
            self.logger.debug(f"gui actor infer time: {ct2:.2f}s")
            if response.status_code == 200:
                result = response.json()
                if result["code"] == "000000":
                    result_xy = [float(result["data"][0]["x"]), float(result["data"][0]["y"])]
                else:                    
                    self.logger.error("UI定位服务（GUI-ACTOR模块）返回非0代码...", exc_info=True)
                self.logger.debug(f"gui actor res: {result}, {type(result)}")
        except Exception as e:
            self.logger.error("UI定位（GUI-ACTOR模块）失败...", exc_info=True)

        #后处理，返回结果
        if not result_xy:
            self.logger.info("GUI-AGENT未检测到正确坐标...")
            return final_res, img_base64, parsed_img_base64, box_dic
        min_distance = 1
        for bbox in box_dic.values():            
            if is_in_box(result_xy, bbox):
                final_res = bbox
                break
            else:
                distance = distance_point_and_bbox(result_xy, bbox)
                if distance < min_distance:
                    min_distance = distance
                    final_res = bbox
        if final_res:
            self.logger.debug(f"gui agent's final res: {final_res}")
            final_image = draw_bbox_on_image(image, final_res, "result")
            final_img_base64 = pil_to_b64(final_image)
        else:
            self.logger.debug(f"gui agent's finale res is None.")
            final_img_base64 = None

        return final_res, final_img_base64, parsed_img_base64, box_dic




if __name__ == '__main__':
    agent = GUI_Agent()
    img_input = "./tmp/20250417.png"
    img_output = "./tmp/test_gui_agent_local.png"
    image = Image.open(img_input)
    image_pad = pad_to_square(image)
    img_base64 = pil_to_b64(image_pad)
    task = "点击周宁的下属"
    start = time.time()
    _, final_img, _, _ = agent.visual_navigation(mode=0, img_base64=img_base64, parsed_img_base64=None, box_dic=None, task=task)
    if final_img:
        Image.open(BytesIO(base64.b64decode(final_img))).save(img_output)
        print(f"final res image saved as {img_output}")
    else:
        print(f"no final res.")
    infer_time = time.time() - start
    print(f"Total time: {infer_time:.2f} s")






