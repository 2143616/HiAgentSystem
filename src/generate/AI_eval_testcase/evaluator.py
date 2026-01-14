import json
from typing import Tuple

from .schemas import TestCaseInput, LLMReviewRaw, TestCaseFeedback
from .prompt import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
from .sensitive_words import detect_sensitive_words
from .llm_client import LLMClient


def _calc_sensitive_score(input_obj: TestCaseInput) -> Tuple[int, bool, list]:
    as_text = json.dumps(input_obj.dict(), ensure_ascii=False)
    has, hits = detect_sensitive_words(as_text)
    return (0 if has else 5), has, hits


def _safe_int(x, default=0):
    try:
        v = int(x)
        if v < 0:
            return 0
        if v > 5:
            return 5
        return v
    except Exception:
        return default


def _avg_round_int(a: int, b: int, c: int) -> int:
    return int(round((a + b + c) / 3.0))


def evaluate_test_case(input_obj: TestCaseInput) -> TestCaseFeedback:
    client = LLMClient()
    steps_json = json.dumps([s.dict() for s in input_obj.test_case_steps], ensure_ascii=False)
    user_prompt = USER_PROMPT_TEMPLATE.replace('{test_case_steps_json}', steps_json)
    resp = client.chat_json(SYSTEM_PROMPT, user_prompt)
    content = resp.get('content', '').strip()

    raw_obj = {}

    def _extract_json_candidates(text: str):
        candidates = []
        if not text:
            return candidates
        in_string = False
        escape = False
        depth = 0
        start_idx = -1
        for idx, ch in enumerate(text):
            if in_string:
                if escape:
                    escape = False
                elif ch == '\\':
                    escape = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
                continue
            if ch == '{':
                if depth == 0:
                    start_idx = idx
                depth += 1
                continue
            if ch == '}':
                if depth > 0:
                    depth -= 1
                    if depth == 0 and start_idx != -1:
                        candidates.append(text[start_idx:idx+1])
                        start_idx = -1
        return candidates

    # 解析顺序：
    # 1) 直接整体解析
    # 2) 扫描所有 JSON 子串，选取包含评分键的最后一个
    try:
        raw_obj = json.loads(content)
    except Exception:
        raw_obj = {}
        try:
            objs = _extract_json_candidates(content)
            parsed = []
            for o in objs:
                try:
                    parsed.append(json.loads(o))
                except Exception:
                    continue
            # 过滤包含关键键的对象，优先选择最后一个
            def _is_score_obj(d: dict) -> bool:
                if not isinstance(d, dict):
                    return False
                return ('completeness_score' in d and 'redundancy_score' in d)
            filtered = [d for d in parsed if _is_score_obj(d)]
            if filtered:
                raw_obj = filtered[-1]
            elif parsed:
                raw_obj = parsed[-1]
        except Exception:
            raw_obj = {}

    llm_review = LLMReviewRaw(
        completeness_score=_safe_int(raw_obj.get('completeness_score', 0), 0),
        completeness_reason=str(raw_obj.get('completeness_reason', '') or ''),
        redundancy_score=_safe_int(raw_obj.get('redundancy_score', 0), 0),
        redundancy_reason=str(raw_obj.get('redundancy_reason', '') or ''),
    )

    sensitive_score, has_sensitive, hits = _calc_sensitive_score(input_obj)
    total = _avg_round_int(llm_review.completeness_score, llm_review.redundancy_score, sensitive_score)

    return TestCaseFeedback(
        score=total,
        completeness_score=llm_review.completeness_score,
        completeness_reason=llm_review.completeness_reason,
        redundancy_score=llm_review.redundancy_score,
        redundancy_reason=llm_review.redundancy_reason,
        sensitive_word_score=sensitive_score,
        have_sensitive_word=bool(has_sensitive),
    )


