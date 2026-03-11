import ast
import base64
from io import BytesIO
import json
import math
import numpy as np
import os
import re
import requests
import time
from PIL import Image, ImageDraw, ImageFont
from paddlex_hps_client import triton_request
from paddlex_hps_client import utils as ocr_utils
from tritonclient import grpc as triton_grpc
from typing import Sequence
# 设置当前目录
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))


def extract_coordinates_from_prediction(prediction: str, image: Image.Image = None):
    """
    从模型输出中提取坐标
    处理格式: <answer>{"coordinate":[x,y]}</answer>
    坐标范围是0-999，需要规范化为0-1
        
    Args:
        prediction: 模型的输出文本
        image: PIL Image 对象
    """
    if not prediction:
        return None
        
    try:
        prediction_str = str(prediction)
        SCALE_FACTOR = 999
        
        match = re.search(r'\{\s*"coordinate"\s*:\s*\[([0-9.]+)\s*,\s*([0-9.]+)\s*\]\s*\}', prediction_str)
        if match:
            x, y = float(match.group(1)), float(match.group(2))
            if 0 <= x <= SCALE_FACTOR and 0 <= y <= SCALE_FACTOR:
                return (x / SCALE_FACTOR, y / SCALE_FACTOR)
                
        return None
    except:
        return None


# 添加白边，使手机截屏趋近长宽比一致
def pad_to_square(img: Image.Image) -> Image.Image:
    """
    若 img.width < img.height，则在左右两侧补白边，使宽度等于高度；
    否则直接返回原图（copy 避免外部修改）。
    返回: 新的 Pillow Image 对象, 填充量
    """
    w, h = img.size
    if w >= h:                      # 无需处理
        return img

    pad_total = h - w
    pad_left = pad_right  = pad_total // 2

    # 新建白色背景
    new_img = Image.new(img.mode, (h, h), 255 if img.mode != 'RGBA' else (255, 255, 255, 255))
    new_img.paste(img, (pad_left, 0))
    return new_img

def distance_point_and_bbox(point: Sequence[float], bbox: Sequence[float]) -> float:
    """
    计算二维归一化坐标系中，点 (x, y) 到轴对齐 bbox 的最短欧氏距离。

    参数
    ----
    point : [x, y] ∈ [0, 1]²
    bbox  : [x1, y1, x2, y2] ∈ [0, 1]⁴，要求 x1 ≤ x2 且 y1 ≤ y2

    返回
    ----
    float
        点与 bbox 边界之间的最短欧氏距离；
        若点在 bbox 内部或边界上，返回 0。
    """
    px, py = point
    x1, y1, x2, y2 = bbox

    #  clamp 点到 bbox 的投影区间
    closest_x = max(x1, min(px, x2))
    closest_y = max(y1, min(py, y2))

    dx = px - closest_x
    dy = py - closest_y
    return math.hypot(dx, dy)


# pil图像转base64格式
def pil_to_b64(pil_img: Image.Image, format="PNG") -> str:
    buf = BytesIO()
    pil_img.save(buf, format=format)
    return base64.b64encode(buf.getvalue()).decode()


# 判断点是否在box里
def is_in_box(point, box):
    """
    判断点是否在矩形框内。
    """
    x, y = point
    x1, y1, x2, y2 = box
    return x1 <= x <= x2 and y1 <= y <= y2


# 绘制检测框
def draw_bbox_on_image(image, box, text, color='red'):
    image_source = np.array(image)
    h, w, _ = image_source.shape
    draw = ImageDraw.Draw(image)
    bbox = np.array(box) * np.array([w, h, w, h])
    if bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
        return image
    draw.rectangle(bbox.tolist(), outline=color, width=1)
    # 计算文本位置
    text_x = bbox[0]
    text_y = bbox[1] - 12
    if text_y < 0:
        text_y = bbox[-1]  # 如果超出上边界，将文本移到框的下方
    draw.text((text_x, text_y), str(text), fill=color)
    return image


def draw_all_bbox_on_image(image, filtered_boxes):
    """
    一次性绘制全部 bbox 及索引文本，返回绘制后的图像。
    :param image:          PIL.Image 对象
    :param filtered_boxes: 包含 'bbox' 字段的列表
    :return:               绘制后的 PIL.Image 对象
    """
    out = image.copy()
    draw = ImageDraw.Draw(out)
    w, h = out.size

    for idx, item in enumerate(filtered_boxes):
        x1, y1, x2, y2 = np.array(item['bbox']) * [w, h, w, h]
        if x1 >= x2 or y1 >= y2:
            continue
        draw.rectangle([x1, y1, x2, y2], outline='green', width=1)
        draw.text((x1, y1 - 12) if y1 - 12 >= 0 else (x1, y2), str(idx), fill='green')
    return out


# 绘制检测结果xy格式
def draw_point_on_image(image, point, color="red"):
    image_source = np.array(image)
    h, w, _ = image_source.shape
    draw = ImageDraw.Draw(image)
    x, y = np.array(point) * np.array([w, h])    
    draw.ellipse([(x - 5, y - 5), (x + 5, y + 5)], outline=(255, 0, 0), width=2)
    return image


# 绘制检测结果xyxy格式
def draw_action_on_image_xyxy(image, action, color="red"):
    if not action["bbox"]:
        print(f"Draw action error: no bbox")
        return image
    image_source = np.array(image)
    h, w, _ = image_source.shape
    draw = ImageDraw.Draw(image)
    # 设置字体
    font_path = os.path.join(CURRENT_DIR, "simfang.ttf")
    font = ImageFont.truetype(font_path, 10)
    text = f"{action['action']}, {action['value']}"
    bbox = np.array(action["bbox"]) * np.array([w, h, w, h])
    # 计算文本位置
    text_x = bbox[0]
    text_y = bbox[1] - 10
    if text_y < 0:
        text_y = bbox[-1] + 10  # 如果超出上边界，将文本移到框的下方    
    draw.rectangle(bbox.tolist(), outline="red", width=3)
    draw.text((text_x, text_y), text, font=font, fill=color)
    return image


def extract_and_parse_json(text):
    # 使用正则表达式提取 JSON 部分
    json_pattern = r'```json(.*?)```'
    match = re.search(json_pattern, text, re.DOTALL)

    if match:
        json_str = match.group(1).strip()  # 提取匹配到的内容并去除多余空白
        json_str = json_str.replace("True", "true").replace("False", "false").replace("None", "null")  #python风格的输出替换为json风格，防止解析报错
        # 临时解决阿里云返回json串丢掉了最后的括号
        if json_str and json_str[-1] != '}':
            json_str += '}'

        try:
            # 将提取到的 JSON 字符串解析为 Python 对象
            json_data = json.loads(json_str)
            return json_data
        except json.JSONDecodeError as e:
            print(f"解析 JSON 时出错: {e}")
            return None
    else:
        try:
            # 将提取到的 JSON 字符串解析为 Python 对象
            json_data = json.loads(text)
            return json_data
        except json.JSONDecodeError as e:
            print(f"解析 JSON 时出错: {e}")
            return None   

def predict_yolo(image_path, yolo_url):
    with open(image_path, "rb") as f:
        b64str = base64.b64encode(f.read()).decode()
    resp = requests.post(yolo_url, json={"image": b64str}, timeout=60)
    if resp.status_code != 200:
        return None
    return resp.json()["data"][0]

def predict_ocr_old_old(image_path, ocr_url):    
    client = triton_grpc.InferenceServerClient(ocr_url)
    input_ = {"file": ocr_utils.prepare_input_file(image_path)}
    input_["fileType"] = 1
    ocr_response = triton_request(client, "ocr", input_)
    if ocr_response["errorCode"] != 0:
        ocr_res = None
        print("ocr server error. ", ocr_response["errorCode"])
    else:    
        ocr_res = ocr_response["result"]["ocrResults"][0]["prunedResult"]
    return ocr_res

def predict_ocr_old(image_path: str, ocr_url: str):
    """
    通过 Triton HTTP v2 做 OCR，返回字段与原 gRPC 完全一致
    :return: ocr_response["result"]["ocrResults"][0]["prunedResult"]  或 None
    """
    # 1. 裸 base64（去掉 data: 前缀）
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode().replace("\n", "")

    # 2. 构造 Triton v2 请求体
    inner = json.dumps({"file": b64, "fileType": 1}, separators=(",", ":"))
    body = {
        "inputs": [{
            "name": "input",
            "shape": [1, 1],
            "datatype": "BYTES",
            "data": [inner]
        }],
        "outputs": [{"name": "output"}]
    }

    # 3. 发送
    try:
        rsp = requests.post(ocr_url,
                            headers={"Content-Type": "application/json"},
                            data=json.dumps(body),
                            timeout=15)
        rsp.raise_for_status()
    except requests.RequestException as e:
        print("ocr server error. ", e)
        return None

    # 4. 解析
    try:
        ocr_response = json.loads(rsp.json()["outputs"][0]["data"][0])
    except Exception as e:
        print("ocr server error. ", e)
        return None

    if ocr_response["errorCode"] != 0:
        print("ocr server error. ", ocr_response["errorCode"])
        return None

    # 5. 返回与老代码完全一致的结构
    return ocr_response["result"]["ocrResults"][0]["prunedResult"]

def predict_ocr(image_path, ocr_url):
    # 1. 裸 base64（去掉 data: 前缀）
    try:
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode().replace("\n", "")
    except Exception as e:
        print("[ERROR] OCR: base64 转码失败")
        return None
    # 2. 构造请求
    try:
        rsp = requests.post(ocr_url, json={"image": b64}, timeout=30)
    except requests.exceptions.Timeout:
        print("[ERROR] OCR请求超时")
        return None
    except requests.exceptions.ConnectionError:
        print("[ERROR] 无法连接到OCR服务，请确认接口已启动")
        return None
    except Exception as e:
        print(f"[ERROR] 请求失败：{e}")
        return None
    # 解析
    try:
        ocr_response = rsp.json()["data"]
        return ocr_response
    except Exception as e:
        print(f"[ERROR] OCR解析失败. {e}")
        return None

def remove_overlap(boxes, iou_threshold, ocr_bbox=None):
    '''
    ocr_bbox format: [{'type': 'text', 'bbox':[x,y], 'interactivity':False, 'content':str }, ...]
    boxes format: [{'type': 'icon', 'bbox':[x,y], 'interactivity':True, 'content':None }, ...]

    '''
    assert ocr_bbox is None or isinstance(ocr_bbox, list)

    def box_area(box):
        return (box[2] - box[0]) * (box[3] - box[1])

    def is_duplicate(box1, box2, epsilon=1e-7):
        # 检查两个框是否几乎完全相同（考虑浮点数精度）
        return all(abs(b1 - b2) < epsilon for b1, b2 in zip(box1, box2))

    def intersection_area(box1, box2):
        x1 = max(box1[0], box2[0])
        y1 = max(box1[1], box2[1])
        x2 = min(box1[2], box2[2])
        y2 = min(box1[3], box2[3])
        return max(0, x2 - x1) * max(0, y2 - y1)

    def IoU(box1, box2):
        intersection = intersection_area(box1, box2)
        union = box_area(box1) + box_area(box2) - intersection + 1e-6
        if box_area(box1) > 0 and box_area(box2) > 0:
            ratio1 = intersection / box_area(box1)
            ratio2 = intersection / box_area(box2)
        else:
            ratio1, ratio2 = 0, 0
        return max(intersection / union, ratio1, ratio2)

    def is_inside(box1, box2, inside_threshold):        
        intersection = intersection_area(box1, box2) 
        try:
            ratio1 = intersection / box_area(box1)
        except ZeroDivisionError:
            ratio1 = 0  # 设定默认值，避免程序崩溃
        return ratio1 > inside_threshold

    # boxes = boxes.tolist()
    filtered_boxes = []
    if ocr_bbox:
        filtered_boxes.extend(ocr_bbox)
    for i, box1_elem in enumerate(boxes):
        box1 = box1_elem['bbox']
        is_valid_box = True
        for j, box2_elem in enumerate(boxes):
            # keep the smaller box
            box2 = box2_elem['bbox']
            if i != j and IoU(box1, box2) > iou_threshold and box_area(box1) > box_area(box2):
                is_valid_box = False
                break
        if is_valid_box:
            # add the following 2 lines to include ocr bbox
            if ocr_bbox:
                # keep yolo boxes + prioritize ocr label
                box_added = False
                inside = 0
                for box3_elem in ocr_bbox:
                    if not box_added:
                        box3 = box3_elem['bbox']
                        if is_duplicate(box1, box3): # ocr = icon
                            box_added = True
                            break
                        if is_inside(box3, box1, 0.8): # ocr inside icon
                            # delete the box3_elem from ocr_bbox
                            try:
                                filtered_boxes.append({'type': 'text', 'bbox': box1_elem['bbox'], 'interactivity': True, 'content': box3_elem['content']})
                                filtered_boxes.remove(box3_elem)
                            except:
                                continue
                        elif is_inside(box1, box3, 0.1): # icon inside ocr                            
                            inside += 1
                            if is_inside(box1, box3, 0.5):
                                box_added = True
                                break
                        else:
                            continue
                if not box_added and inside < 2:
                    filtered_boxes.append({'type': 'icon', 'bbox': box1_elem['bbox'], 'interactivity': True, 'content': None})
                            
            else:
                filtered_boxes.append({'type': 'icon', 'bbox': box1, 'interactivity': True, 'content': None})
    # 整体去重
    unique_boxes = []
    for box in filtered_boxes:
        box11 = box['bbox']
        is_unique = True
        for unique_box in unique_boxes:
            box22 = unique_box['bbox']
            if is_duplicate(box11, box22):
                is_unique = False
                break
        if is_unique:
            unique_boxes.append(box)
    return unique_boxes


def get_icon_base64(image, icon_bbox):
    """
    输入图像和图标坐标（归一化值），裁剪图标区域并返回 Base64 编码的字符串。
    
    参数:
        image (PIL.Image): 输入的图像对象。
        icon_bbox (list): 图标的归一化边界框坐标 [x1, y1, x2, y2]。
        
    返回:
        str: 图标区域的 Base64 编码字符串。
    """
    # 将归一化坐标转换为像素坐标
    width, height = image.size
    x1, y1, x2, y2 = int(icon_bbox[0] * width), int(icon_bbox[1] * height), int(icon_bbox[2] * width), int(icon_bbox[3] * height)
    # 裁剪图标区域
    icon_image = image.crop((x1, y1, x2, y2))
    # 将裁剪后的图标转换为 Base64 编码
    buffered = BytesIO()
    icon_image.save(buffered, format="PNG")
    icon_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
    return icon_base64



