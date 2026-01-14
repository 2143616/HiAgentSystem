from typing import List, Tuple, Optional
from pathlib import Path


DEFAULT_SENSITIVE_WORDS: List[str] = []


def load_sensitive_words(file_path: Optional[str] = None) -> List[str]:
    """从同目录 sensitive_words.txt 加载敏感词（逐行），若不存在或为空则返回空列表。"""
    try:
        path = Path(file_path) if file_path else Path(__file__).with_name('sensitive_words.txt')
        if not path.exists():
            return []
        words: List[str] = []
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                w = line.strip()
                if not w:
                    continue
                # 跳过注释行
                if w.startswith('#') or w.startswith('//'):
                    continue
                words.append(w)
        return words
    except Exception:
        return []


def detect_sensitive_words(text: str, words: List[str] = None) -> Tuple[bool, List[str]]:
    if not text:
        return False, []
    corpus = text.lower()
    dict_words_src = words if words is not None else load_sensitive_words()
    dict_words = [w for w in (dict_words_src or DEFAULT_SENSITIVE_WORDS) if isinstance(w, str) and w.strip()]
    hit: List[str] = []
    for w in dict_words:
        if w.lower() in corpus:
            hit.append(w)
    return (len(hit) > 0), hit


