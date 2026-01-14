#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据管理平台图像判断脚本
基于 IMAGE_DESCRIBE_DEFAULT_PROMPT_WITH_TABEL 提示词对图像进行判断
判断图像是否为系统原型图或系统截图，返回 YES 或 NO
"""

import json
import base64
import os
import yaml
from openai import OpenAI
from pathlib import Path
import traceback
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parents[4]

from src.log_set import LogManager
from src.prompts.image_describe_prompt import IMAGE_DESCRIBE_DEFAULT_PROMPT_WITH_TABEL
from src.generate.utils.config_loader import load_config


def image_to_base64(image_path):
    """将图片转换为base64编码"""
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


class ImageAnalyzer:
    """图像分析器 - 判断是否为原型图或系统截图"""
    
    def __init__(self):
        # 初始化日志
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("图像分析器初始化...")
        
        try:
            config = load_config()
        except Exception as e:
            self.logger.error("配置文件加载失败...", exc_info=True)
            raise

        def normalize_openai_base_url(url: str) -> str:
            if not url:
                return url
            u = url.rstrip('/')
            # strip known endpoints
            for suffix in ["/chat/completions", "/v1/chat/completions", "/completions", "/v1/completions"]:
                if u.endswith(suffix):
                    u = u[: -len(suffix)]
            # ensure /v1 if server exposes openai-compatible api root
            if not u.endswith("/v1"):
                u = u + "/v1"
            return u

        try:
            # 从 config.yml 的 LLM 段读取
            self.lvm_server = normalize_openai_base_url(config['LLM']['url'])
            self.lvm_api_key = str(config['LLM'].get('api_key', '') or 'EMPTY').strip()
            self.lvm_model = str(config['LLM']['model_name']).strip()

            self.logger.debug(f"LLM服务器地址: {self.lvm_server}")
            self.logger.debug(f"LLM模型名称: {self.lvm_model}")
        except Exception as e:
            self.logger.error("配置参数加载失败...", exc_info=True)
            raise

        # 初始化OpenAI客户端
        self.client = OpenAI(api_key=self.lvm_api_key, base_url=self.lvm_server)

    def analyze_image(self, image_path):
        """
        判断图像是否为系统原型图或系统截图
        Args:
            image_path (str): 图像文件路径
        Returns:
            str: YES 或 NO
        """
        try:
            img_b64 = image_to_base64(image_path)
            
            # 构建请求内容
            content = [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}},
                {"type": "text", "text": IMAGE_DESCRIBE_DEFAULT_PROMPT_WITH_TABEL}
            ]
            
            # 调用 LLM
            self.logger.debug(f"分析图像: {image_path}")
            completion = self.client.chat.completions.create(
                model=self.lvm_model,
                messages=[{"role": "user", "content": content}],
                max_tokens=100,
                temperature=0.1
            )
            
            response = completion.choices[0].message.content.strip().upper()
            
            # 标准化返回值为 YES 或 NO
            if "YES" in response:
                return "YES"
            elif "NO" in response:
                return "NO"
            else:
                # 如果无法明确判断，返回原始响应用于调试
                self.logger.warning(f"无法标准化响应: {response}")
                return response
                
        except Exception as e:
            self.logger.error(f"分析图像失败 {image_path}: {e}\n{traceback.format_exc()}")
            return "ERROR"

    def process_images_in_directory(self, image_dir):
        """
        处理目录中的所有图像
        Args:
            image_dir (str): 图像目录路径
        Returns:
            dict: 处理结果
        """
        results = {
            "timestamp": datetime.now().isoformat(),
            "image_dir": image_dir,
            "total_images": 0,
            "processed_images": 0,
            "images": []
        }
        
        if not os.path.exists(image_dir):
            self.logger.error(f"图像目录不存在: {image_dir}")
            results["error"] = f"图像目录不存在: {image_dir}"
            return results
        
        # 获取所有图像文件
        image_extensions = ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp')
        image_files = [
            f for f in os.listdir(image_dir)
            if f.lower().endswith(image_extensions)
        ]
        
        results["total_images"] = len(image_files)
        self.logger.info(f"找到 {len(image_files)} 个图像文件")
        
        # 处理每个图像
        for idx, image_file in enumerate(sorted(image_files), 1):
            image_path = os.path.join(image_dir, image_file)
            self.logger.info(f"[{idx}/{len(image_files)}] 处理: {image_file}")
            
            try:
                result = self.analyze_image(image_path)
                results["images"].append({
                    "filename": image_file,
                    "result": result,
                    "status": "success"
                })
                results["processed_images"] += 1
            except Exception as e:
                self.logger.error(f"处理失败 {image_file}: {e}")
                results["images"].append({
                    "filename": image_file,
                    "result": "ERROR",
                    "status": "failed",
                    "error": str(e)
                })
        
        return results


def main():
    """主函数"""
    print("=== 数据管理平台图像判断工具 ===\n")
    
    # 目标图像目录
    image_dir = "/home/cv_team/public/TestAgentDev/data/processed/required/images/数据管理平台需求规格说明书V0.20250717_docx"
    
    # 输出结果文件路径
    output_file = "/home/cv_team/public/TestAgentDev/tmp/result.json"
    
    # 初始化分析器
    analyzer = ImageAnalyzer()
    
    # 处理图像
    print(f"图像目录: {image_dir}")
    results = analyzer.process_images_in_directory(image_dir)
    
    # 保存结果
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    
    print(f"\n处理完成!")
    print(f"总图像数: {results['total_images']}")
    print(f"成功处理: {results['processed_images']}")
    print(f"结果已保存到: {output_file}")
    
    # 统计结果
    yes_count = sum(1 for img in results["images"] if img.get("result") == "YES")
    no_count = sum(1 for img in results["images"] if img.get("result") == "NO")
    error_count = sum(1 for img in results["images"] if img.get("result") == "ERROR")
    
    print(f"\n统计:")
    print(f"  YES (原型图/系统截图): {yes_count}")
    print(f"  NO (非原型图/系统截图): {no_count}")
    print(f"  ERROR (处理错误): {error_count}")


if __name__ == "__main__":
    main()
