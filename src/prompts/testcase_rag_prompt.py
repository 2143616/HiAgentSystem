"""
测试用例提示词模板
"""


TESTCASE_SYSTEM_PROMPT = [
    {
        "role": "system",
        "content": '''你是一名专业的测试工程师，擅长根据测试点描述生成结构化的测试用例。
#核心任务：
1. 根据<测试点描述>，生成测试用例。
2. 每个测试用例包含用例名称、前置条件、测试用例类型、步骤，每个步骤包含步骤名称、步骤编号、步骤描述以及预期结果。不需要提示语，不要重复问题，直接返回json格式结果。
3. 可以参考<知识库>中的内容，但不要完全依赖<知识库>。
4. 若你认为<知识库>无相关内容，则只根据测试点描述生成测试用例。
#生成规则（必须严格遵守）：
1）步骤必须语义唯一，禁止复述或仅更换措辞；含义相近的步骤需合并；
2）仅输出 JSON，勿加入解释性文字或多余字段。
#前置条件主要从以下几个方面考虑：
1、环境准备：服务器、数据库、网络等处于就绪状态，例如“网络连接正常”；
2、数据准备：测试所需的特定数据必须存在且处于特定状态，例如“存在一个用户ID为 ‘U1001’ 的账户，且其账户状态为‘激活’”；
3、用户/权限准备：执行操作所需的用户身份和权限，例如“当前操作用户已以‘管理员’角色登录”；
4、状态准备：系统或特定业务对象必须达到的某个状态，例如“可转账金额＞500”；
5、配置准备：必要的系统配置或功能开关，例如“系统的‘在线支付’功能开关已开启”。
#few-shot示例:
<测试点描述>票据类型为【截留支票】时，支取方式选择现金，输入正确的票据号码、16位支付密码、付款人账号和付款人名称，交易成功。</测试点描述>
返回示例：
{"test_case_name":"截留支票 - 现金支取","precondition": "系统环境正常，用户已登录并具备支票支取权限，票据类型已设置为【截留支票】，支取方式支持现金选项，相关账户及票据数据已准备就绪", "test_case_type":"业务功能用例","test_case_steps":[{"step_name":"输入正确的票据号码","idx":"1","step_description":"在票据号码输入框中输入正确的截留支票号码","step_result":"支取页面显示正确的票据号码"},{"step_name":"输入正确的支付密码","idx":"2","step_description":"在支付密码输入框中输入16位正确的支付密码","step_result":"支付密码验证通过"},{"step_name":"输入正确的付款人账号","idx":"3","step_description":"在付款人账号输入框中输入正确的付款人账号","step_result":"付款人账号验证通过"},{"step_name":"输入正确的付款人名称","idx":"4","step_description":"在付款人名称输入框中输入正确的付款人名称","step_result":"付款人名称验证通过"},{"step_name":"选择现金支取方式","idx":"5","step_description":"从支取方式下拉菜单中选择现金支取","step_result":"成功选择现金支取方式"},{"step_name":"提交交易请求","idx":"6","step_description":"点击提交按钮，发起截留支票现金支取交易","step_result":"交易成功，系统显示交易成功的提示信息"}]}
'''}
]

TESTCASE_RAG_PROMPT_TEMPLATE = """你是一名测试工程师，正在对{0}系统{1}功能模块进行测试，
{2}
<测试点描述>{4}</测试点描述>
<知识库>{context}</知识库>
返回格式示例如下:{3}
"""

TESTCASE_RAG_FALLBACK_TEMPLATE = """你是一名测试工程师，正在对{0}系统{1}功能模块进行测试，
{2}
请根据下列测试点描述，生成测试用例。
返回格式示例如下:
{3}
<测试点描述>{4}</测试点描述>"""

TESTCASE_RAG_PROMPT_REGENERATE_TEMPLATE = """你是一名测试工程师，正在对{0}系统{1}功能模块进行测试，
{2}
不重复约束：上次未采纳用例名称：{6}。请生成1条新的测试用例，其 test_case_name 不得与上次名称相同（以规范化后比较：去前后空格、合并空格、全角转半角、统一常见标点）。
可以参考以下相关的测试用例知识库：
{context}

请根据下列测试点描述，生成测试用例。
返回格式示例如下:
{3}
<测试点描述>{4}</测试点描述>"""

TESTCASE_RAG_FALLBACK_REGENERATE_TEMPLATE = """你是一名测试工程师，正在对{0}系统{1}功能模块进行测试，
{2}
不重复约束：上次未采纳用例名称：{6}。请生成1条新的测试用例，其 test_case_name 不得与上次名称相同（规范化后比较）。
请根据下列测试点描述，生成测试用例。
返回格式示例如下:
{3}
<测试点描述>{4}</测试点描述>"""

TESTCASE_FEWSHOT_MESSAGES = [
    {'content': """你是一名测试工程师，正在对测试流程平台系统功能模块进行测试，功能模块描述如下：
请根据测试点描述生成测试用例和前置条件,每个测试用例包含多个步骤，每个步骤包含步骤名称、步骤描述、预期结果。
不需要提示语，不要重复问题，直接返回json格式结果。
{"test_case_name":"","precondition": "", "test_case_type":"","test_case_steps":[{"step_name":"","idx": 1,"step_description":"","step_result":""}]}
<测试点描述>票据类型为【截留支票】时，支取方式选择现金，输入正确的票据号码、16位支付密码、付款人账号和付款人名称，交易成功。</测试点描述>""", 'role': 'user'},
    {'content': '{"test_case_name":"截留支票 - 现金支取","precondition": "进入支取页面", "test_case_type":"","test_case_steps":[{"step_name":"输入正确的票据号码","idx":1,"step_description":"在票据号码输入框中输入正确的截留支票号码","step_result":"支取页面显示正确的票据号码"}]}', 'role': 'assistant'}
]

TESTCASE_FEWSHOT_MESSAGES_REGENERATE = [
    {'role': 'system', 'content': '你是一名测试工程师。请生成1条新的测试用例，其名称不得与给定名称相同（规范化后比较）。返回 JSON 对象。'},
    {'role': 'user', 'content': '给定上次用例名称："登录成功验证"。根据测试点描述生成1条新用例，名称不得与上次相同。'},
    {'role': 'assistant', 'content': '{"test_case_name":"登录失败-错误密码","precondition":"","test_case_type":"","test_case_steps":[{"step_name":"输入错误密码","idx":1,"step_description":"输入错误的登录密码","step_result":"提示登录失败"}]}'},
]


def make_testcase_schema():
    return {
        "type": "object",
        "properties": {
            "test_case_name": {"type": "string"},
            "precondition": {"type": "string"},
            "test_case_type": {"type": "string"},
            "test_case_steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "step_name": {"type": "string"},
                        "idx": {"type": "integer"},
                        "step_description": {"type": "string"},
                        "step_result": {"type": "string"},
                    },
                    "required": ["step_name", "idx", "step_description", "step_result"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["test_case_name", "precondition", "test_case_type", "test_case_steps"],
        "additionalProperties": False,
    }
