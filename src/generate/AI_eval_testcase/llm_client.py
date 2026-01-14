import logging
import requests
from typing import Dict

from src.generate.utils.config_loader import get_LLM_config

logger = logging.getLogger("LLMClient")

class LLMClient:
    def __init__(self):
        cfg = get_LLM_config()
        self.url = cfg.get('url', '')
        self.model = cfg.get('model_chat', cfg.get('model_name', ''))
        self.api_key = cfg.get('api_key', '')
        self.headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.api_key}'
        }

    def chat_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.0, timeout: int = 60) -> Dict:
        payload = {
            'model': self.model,
            'messages': [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            'stream': False,
        }
        try:
            resp = requests.post(self.url, headers=self.headers, json=payload, timeout=timeout)
            if getattr(resp, "status_code", None) != 200:
                raise RuntimeError(f"llm http {getattr(resp, 'status_code', '')}")
            data = resp.json()
            content = data.get('choices', [{}])[0].get('message', {}).get('content', '') or \
                      data.get('message', {}).get('content', '')
        except Exception as e:
            logger.error("[LLMClient] LLM调用失败: %s", str(e))
            raise
        return {'raw': data, 'content': content}


