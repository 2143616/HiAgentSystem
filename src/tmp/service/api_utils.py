import re
import json
import hmac
import base64
import datetime
import uuid
from typing import Dict, Any, Union, List, Tuple
from urllib.parse import quote

def convert_value(value: Any) -> str:
    """转换值为字符串格式"""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    elif isinstance(value, dict):
        items = [f"{convert_value(k)}={convert_value(v)}" for k, v in sorted(value.items())]
        return "{" + ", ".join(items) + "}"
    elif isinstance(value, list):
        items = [convert_value(item) for item in value]
        return "[" + ", ".join(items) + "]"
    else:
        return str(value)

def generate_signature(params: Dict[str, Any], secret_key: str) -> str:
    """生成签名，基于 HMAC-SHA256 算法"""
    sorted_params = sorted(params.items())
    query_params = []

    for k, v in sorted_params:
        k_str = convert_value(k)
        v_str = convert_value(v)
        query_params.append(f"{k_str}={v_str}")

    query_string = "&".join(query_params)
    hmac_obj = hmac.new(secret_key.encode('utf-8'), digestmod='sha256')
    hmac_obj.update(query_string.encode('utf-8'))

    signature = base64.b64encode(hmac_obj.digest()).decode('utf-8')
    return signature

def generate_auth_params(params: Dict[str, Any], access_key: str, secret_key: str, timestamp: str = None, nonce: str = None) -> Tuple[Dict[str, str], str]:
    """
    生成认证参数和签名
    Args:
        params: 请求参数
        access_key: 访问密钥
        secret_key: 签名密钥
        timestamp: 时间戳，如果为None则自动生成
        nonce: 随机数，如果为None则自动生成
    Returns:
        Tuple[Dict[str, str], str]: (认证头信息, 签名)
    """
    if timestamp is None:
        timestamp = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    if nonce is None:
        nonce = str(uuid.uuid4())
    
    # 合并签名参数
    all_params = {**params, **{
        "AccessKey": access_key,
        "Timestamp": timestamp,
        "Nonce": nonce
    }}
    
    # 生成签名
    signature = generate_signature(all_params, secret_key)
    
    # 返回认证头信息
    auth_headers = {
        "AccessKey": access_key,
        "Timestamp": timestamp,
        "Nonce": nonce,
        "Signature": signature
    }
    
    return auth_headers, signature

def parse_curl(curl_command: str) -> Tuple[str, str, Dict[str, str], Dict[str, Any], List[Tuple[str, str]]]:
    """解析curl命令"""
    # 预处理curl命令，处理多行和转义
    curl_command = curl_command.replace('\\\n', ' ').replace('\\', ' ')
    curl_command = ' '.join(curl_command.split())
    
    # 1. method
    method_match = re.search(r"curl\s+(?:-X\s+)?'?(\w+)'?", curl_command)
    method = method_match.group(1) if method_match else "POST"
    
    # 2. url
    url_match = re.search(r"(?:'|\")(https?://[^\s'\\]+)(?:'|\")", curl_command)
    url = url_match.group(1) if url_match else ""
    
    # 3. headers
    headers = {}
    for match in re.finditer(r'(?:-H|--header)\s+([\'"])(.*?)\1', curl_command):
        header_str = match.group(2)
        if ':' in header_str:
            key, value = header_str.split(':', 1)
            headers[key.strip()] = value.strip()
    
    # 4. body
    body_json = {}
    files = []
    content_type = headers.get('Content-Type', '').lower()
    
    # 处理form-data
    if "-F" in curl_command or "--form" in curl_command:
        for match in re.finditer(r'(?:-F|--form)\s+([\'"])(.*?)\1', curl_command):
            form_str = match.group(2)
            if "=" in form_str:
                key, value = form_str.split("=", 1)
                key = key.strip()
                if value.startswith("@"):
                    file_path = value[1:].strip("'\"")
                    file_name = file_path.split("/")[-1]
                    existing_files = [f for f in files if f[0] == key]
                    if existing_files:
                        existing_file = existing_files[0]
                        files.remove(existing_file)
                        files.append((key, f"{existing_file[1]};{file_name}"))
                    else:
                        files.append((key, file_name))
                else:
                    value = value.strip("'\"")
                    body_json[key] = value
    else:
        # 处理其他类型的body
        for match in re.finditer(r'--data-urlencode\s+([\'"])(.*?)\1', curl_command):
            param = match.group(2)
            if "=" in param:
                key, value = param.split("=", 1)
                key = key.strip()
                value = value.strip("'\"")
                body_json[key] = '['+value+']'
        
        body_match = re.search(r'(?:-d|--data)\s+([\'"])(.*?)\1', curl_command, re.DOTALL)
        if body_match:
            body = body_match.group(2)
            try:
                body = body.strip()
                if 'application/json' in content_type:
                    body_json = json.loads(body) if body else {}
                elif 'application/x-www-form-urlencoded' in content_type:
                    if body:
                        for param in body.split('&'):
                            if '=' in param:
                                key, value = param.split('=', 1)
                                try:
                                    from urllib.parse import unquote
                                    key = unquote(key.strip())
                                    value = unquote(value.strip())
                                except:
                                    pass
                                body_json[key] = value
                elif 'text/plain' in content_type or not content_type:
                    body_json = {'body': body} if body else {}
                else:
                    try:
                        body_json = json.loads(body) if body else {}
                    except:
                        body_json = {'body': body} if body else {}
            except Exception as e:
                print(f"Error parsing body: {e}")
                body_json = {}
    
    return method, url, headers, body_json, files

def build_curl(method: str, url: str, headers: Dict[str, str], body_json: Dict[str, Any], files: List[Tuple[str, str]]) -> str:
    """构建curl命令"""
    parts = [f"curl -X \"{method}\"", f"'{url}'"]
    
    # 添加headers
    header_parts = [f"-H \"{k}: {v}\"" for k, v in headers.items()]
    parts.extend(header_parts)
    
    # 处理body
    content_type = headers.get('Content-Type', '').lower()
    
    if files:
        for k, v in body_json.items():
            parts.append(f"-F \"{k}={v}\"")
        for key, file_name in files:
            parts.append(f"-F \"{key}=@{file_name}\"")
    elif 'application/json' in content_type:
        if body_json:
            json_str = json.dumps(body_json, ensure_ascii=False)
            parts.append(f"-d '{json_str}'")
    elif 'application/x-www-form-urlencoded' in content_type:
        if body_json:
            for k, v in body_json.items():
                parts.append(f"--data-urlencode '{k}={v.replace('[','').replace(']','')}'")
    elif 'text/plain' in content_type or not content_type:
        if body_json:
            body = body_json.get('body', '')
            parts.append(f"-d '{body}'")
    
    return " \\\n  ".join(parts)

def process_curl(curl_command: str, target_url_prefix: str = "api.nlpmp.dev.northking.net", 
                access_key: str = "h8jIP60rkVjJR63Wr2KIgw", 
                secret_key: str = "0jFUZAFqXVY5l-KXgdkJjiZy-KOcILClxN8S3Qvm8Ss",
                timestamp: str = None,
                nonce: str = None) -> str:
    """
    处理curl命令，添加认证信息
    Args:
        curl_command: 原始curl命令
        target_url_prefix: 目标URL前缀
        access_key: 访问密钥
        secret_key: 签名密钥
        timestamp: 时间戳，如果为None则自动生成
        nonce: 随机数，如果为None则自动生成
    Returns:
        str: 处理后的curl命令
    """
    method, url, headers, body_json, files = parse_curl(curl_command)
    
    # 替换 URL
    url = re.sub(r"https?://[^/]+", f"https://{target_url_prefix}", url)
    
    # 合并签名参数
    all_params = body_json.copy()
    for key, file_name in files:
        all_params[key] = file_name
    
    # 生成认证参数
    auth_headers, _ = generate_auth_params(all_params, access_key, secret_key, timestamp, nonce)
    
    # 更新headers
    headers.update(auth_headers)
    
    # 构建新curl
    return build_curl(method, url, headers, body_json, files)

def main():
    """主函数"""
    print("1. 生成签名")
    print("2. 处理curl命令")
    choice = input("请选择功能 (1/2): ")
    
    if choice == "1":
        # 生成签名
        params = {}
        while True:
            key = input("请输入参数键 (输入空行结束): ")
            if not key:
                break
            value = input("请输入参数值: ")
            params[key] = value
        
        access_key = input("请输入AccessKey: ")
        secret_key = input("请输入SecretKey: ")
        timestamp = input("请输入时间戳 (可选，直接回车使用当前时间): ")
        nonce = input("请输入随机数 (可选，直接回车自动生成): ")
        
        timestamp = timestamp if timestamp else None
        nonce = nonce if nonce else None
        
        auth_headers, signature = generate_auth_params(params, access_key, secret_key, timestamp, nonce)
        print("\n生成的认证头信息:")
        for k, v in auth_headers.items():
            print(f"{k}: {v}")
        print(f"\n签名: {signature}")
    
    elif choice == "2":
        # 处理curl命令
        curl_command = input("请输入curl命令:\n")
        target_url = input("请输入目标URL前缀 (直接回车使用默认值): ")
        access_key = input("请输入AccessKey: ")
        secret_key = input("请输入SecretKey: ")
        timestamp = input("请输入时间戳 (可选，直接回车使用当前时间): ")
        nonce = input("请输入随机数 (可选，直接回车自动生成): ")
        
        target_url = target_url if target_url else "api.nlpmp.dev.northking.net"
        timestamp = timestamp if timestamp else None
        nonce = nonce if nonce else None
        
        new_curl = process_curl(curl_command, target_url, access_key, secret_key, timestamp, nonce)
        print("\n处理后的curl命令:")
        print(new_curl)
    
    else:
        print("无效的选择")

if __name__ == "__main__":
    main()
