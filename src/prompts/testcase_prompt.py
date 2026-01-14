testcase_messages = [
    {'content': """你是一名测试工程师，正在对测试流程平台系统功能模块进行测试，功能模块描述如下：
请根据测试点描述生成测试用例,每个测试用例包含多个步骤，每个步骤包含步骤名称、步骤描述、预期结果。
不需要提示语，不要重复问题，直接返回json格式结果。
返回格式示例是如下：
{"testCaseName":"","precondition": "", "testCaseType":"","steps":[{"stepName":"","stepDescription":"","expectedResult":""},{"stepName":"","stepDescription":"","expectedResult":""},{"stepName":"","stepDescription":"","expectedResult":""}]}
<测试点描述>票据类型为【截留支票】时，支取方式选择现金，输入正确的票据号码、16位支付密码、付款人账号和付款人名称，交易成功。</测试点描述>""", 'role': 'user'},
    {'content': '{"testCaseName":"截留支票 - 现金支取","precondition": "进入支取页面", "testCaseType":"","steps":[{"stepName":"输入正确的票据号码","stepDescription":"在票据号码输入框中输入正确的截留支票号码","expectedResult":"支取页面显示正确的票据号码"},{"stepName":"输入正确的支付密码","stepDescription":"在支付密码输入框中输入16位正确的支付密码","expectedResult":"支付密码验证通过"},{"stepName":"输入正确的付款人账号","stepDescription":"在付款人账号输入框中输入正确的付款人账号","expectedResult":"付款人账号验证通过"},{"stepName":"输入正确的付款人名称","stepDescription":"在付款人名称输入框中输入正确的付款人名称","expectedResult":"付款人名称验证通过"},{"stepName":"选择现金支取方式","stepDescription":"从支取方式下拉菜单中选择现金支取","expectedResult":"成功选择现金支取方式"},{"stepName":"提交交易请求","stepDescription":"点击提交按钮，发起截留支票现金支取交易","expectedResult":"交易成功，系统显示交易成功的提示信息"}]}', 'role': 'assistant'}
]

testcase_query = """你是一名测试工程师，正在对系统功能模块进行测试，
请根据下列需求描述，生成不重复的测试点。返回格式示例如下:["","",""]
<需求描述>{}</需求描述>"""


prompts_case_beg0 = """你是一名测试工程师，正在对{0}系统{1}功能模块进行测试，\n{2}\n请根据下列测试点描述，生成测试用例。
返回格式示例如下:\n[{4}]\n<测试点描述>{5}</测试点描述>"""

testcase_messages_regenerate = [
    {'content': '你是一名测试工程师。用户提供了上次未采纳的测试用例名称，请生成全新的测试用例，且 testCaseName 必须不同于上次。返回格式示例如下：{"testCaseName":"","precondition":"","testCaseType":"","steps":[{"stepName":"","idx":"","stepDescription":"","expectedResult":""}]}', 'role': 'user'},
    {'content': '{"testCaseName":"新增字段校验用例","precondition":"","testCaseType":"","steps":[{"stepName":"进入页面","idx":"1","stepDescription":"进入目标页面","expectedResult":"页面打开"}]}', 'role': 'assistant'}
]

prompts_case_regenerate_beg0 = """你是一名测试工程师，正在对{0}系统{1}功能模块进行测试，\n{2}\n上次未采纳的测试用例名称：{6}\n请生成全新的测试用例，且 testCaseName 必须不同于上述名称。\n返回格式示例如下:\n[{4}]\n<测试点描述>{5}</测试点描述>"""


def make_testcase_schema():
    """
    JSON Schema for non-RAG testcase generation.
    Keep it aligned with this file's examples:
    {"testCaseName":"","steps":[{"stepName":"","stepDescription":"","expectedResult":""}, ...]}
    """
    return {
        "type": "object",
        "properties": {
            "testCaseName": {"type": "string"},
            "precondition": {"type": "string"},
            "testCaseType": {"type": "string"},
            "steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "stepName": {"type": "string"},
                        "stepIndex": {"type": ["integer", "string"]},
                        "stepDescription": {"type": "string"},
                        "expectedResult": {"type": "string"},
                    },
                    "required": ["stepName", "stepDescription", "expectedResult"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["testCaseName", "precondition", "testCaseType", "steps"],
        "additionalProperties": False,
    }
