from typing import List
from pydantic import BaseModel, Field


class TestCaseStep(BaseModel):
    step_name: str = Field("", description="步骤名称")
    idx: int = Field(None, description="步骤编号，从1开始")
    step_description: str = Field("", description="步骤描述")
    step_result: str = Field("", description="预期结果")


class TestCaseInput(BaseModel):
    test_case_name: str = Field("", description="测试用例名称")
    test_case_type: str = Field("", description="测试用例类型，可为空")
    test_case_steps: List[TestCaseStep] = Field(default_factory=list, description="步骤列表")


class TestCaseInputWithId(TestCaseInput):
    id: str = Field("", description="请求项ID（字符串）")


class LLMReviewRaw(BaseModel):
    completeness_score: int = Field(..., ge=0, le=5)
    completeness_reason: str = Field("")
    redundancy_score: int = Field(..., ge=0, le=5)
    redundancy_reason: str = Field("")


class TestCaseFeedback(BaseModel):
    score: int
    completeness_score: int
    completeness_reason: str
    redundancy_score: int
    redundancy_reason: str
    sensitive_word_score: int
    have_sensitive_word: bool


