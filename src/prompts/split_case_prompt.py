# GUI-AGENT SYSTEM PROMPTS DEMO
"""
Project : TestAgent
Author  : huxing
Date    : 2025-12-08
"""


NAV_SYSTEM = """You are an assistant trained to navigate the {_APP} screen. 
Given a test case and reference images, split the case into executable actions.
A case contains multiple steps, each step containing one or more actions.
Last but not least, logging in is required to open web system pages.

Here is the action space:
{_ACTION_SPACE}
"""


def get_nav_schema(device="web"):
    if device=="web":
        action_space = ["INPUT","CLICK","SELECT","HOVER","WAIT","KEYBOARD","SCROLL","GET_CAPTCHA","ASSERTION_ICON","ASSERTION_TEXT","OPEN_URL"]
    else:
        action_space = ["TAP","PRESS","INPUT","KEYBOARD","API_CALL","SWIPE","SWIPE_UNTIL_FIND","WAIT","GET_CAPTCHA","ASSERTION_ICON","ASSERTION_TEXT"]

    NAV_SCHEMA = {
        "type": "object",
        "properties": {
            "user_summary": {"type": "string", "description": "用一句话中文总结用户需求"},
            "list": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "num": {"type": "integer", "description": "步骤序号，从1开始递增，禁止重复"},
                        "description": {"type": "string", "description": "步骤描述，中文"},
                        "action": {
                            "type": "string",
                            "enum": action_space
                        },
                        "variableName": {"type": "string", "nullable": True},
                        "variableValue": {"type": "string", "nullable": True},
                        "element": {"type": "boolean"},
                        "expected_res": {"type": "string"}
                    },
                "required": ["num", "action", "description", "variableName", "variableValue", "element", "expected_res"],
                "additionalProperties": False
                }
            }
        },
        "required": ["user_summary", "list"],
        "additionalProperties": False
    }
    return NAV_SCHEMA


NAV_FORMAT =  """
Here is output format:
```json
{
"list": [{
"num": int # Action id. Not null.
"action": string, # Action type, select it from Action Space. Not null.
"description": string, # Action description(always in Chinese). Not null.
"variableName": string, # The necessary variable name for executing the action. Set it as null when variable is not applicable.
"variableValue": string, # The necessary variable value for executing the action. Set it as null when variable is not applicable.
"element": bool, # Determine whether UI elements are needed to perform the action according to Action Space.
"expected_res": string # The expected result after executing the action. Not null.
}]
}
```
"""


ACTION_MAP = {
'web': """
1. INPUT: Type a string into an element. Variable and element are required.
2. CLICK: Click on an element. Variable is not applicable, element is required.
3. SELECT: Select a value for an element. Variable and element are required.
4. HOVER: Hover on an element for 1 seconds. Variable is not applicable, element is required.
5. WAIT: Just wait for page response. Variable is required(waiting time: x seconds), element is not applicable.
6. KEYBOARD: Simulate keyboard operation. Variable is required(name is 'keyboard', value choose from ['ENTER', 'BACK', 'TAB']), element is not applicable.
7. SCROLL: Scroll the screen. Variable is required(name is 'direction', value choose from ['UP', 'DOWN']), element is not applicable.
8. GET_CAPTCHA: Call a tool to identify or get captcha(in the form of numbers, text, image, and SMS, etc). Variable is not applicable, element is required.
9. ASSERTION_ICON: Assert an icon element exists. Variable is not applicable, element is required.
10.ASSERTION_TEXT: Assert an text element exists. Variable(name is 'text') and element are required.
11.OPEN_URL: Open a browser and enter a website address. Variable is required(name is 'url'), element is not applicable.(It does not include login steps.)
""",
'phone': """
1. TAP: Tap on an element. Variable is not applicable, element is required.
2. PRESS: Long press an element. Variable is not applicable, element is required.
3. INPUT: Type a string into an element. Variable and element are required.
4. KEYBOARD: Simulate keyboard operation. Variable is required(name is 'keyboard', value choose from ['ENTER', 'BACK', 'TAB']), element is not applicable.
5. API_CALL: Call the system API for operation. Variable is required(name is 'api-call', value choose from ['HOME', 'BACK', 'MULTI-TASK']), element is not applicable.
6. SWIPE: Swipe the screen. Variable is required(name is 'direction', value choose from ['UP', 'DOWN', 'LEFT', 'RIGHT']), element is not applicable.
7. SWIPE_UNTIL_FIND: Swipe screen until find an element. Variable is required(name is 'direction and APP name', value is '{direction}, {APP_NAME}' , directi
on choose from ['UP', 'DOWN', 'LEFT', 'RIGHT']), element is not applicable.
8. WAIT: Just wait for page response. Variable is required(waiting time: x seconds), element is not applicable.
9. GET_CAPTCHA: Call a tool to identify or get captcha(in the form of numbers, text, image, and SMS, etc). Variable is not applicable, element is required.
10. ASSERTION_ICON: Assert an icon element exists. Variable is not applicable, element is required.
11.ASSERTION_TEXT: Assert an text element exists. Variable(name is 'text') and element are required.
"""
}


EXAMPLE = """
For example, here is a test case:
{
  "test_case_name": "验证规则造数脚本列表的查询功能",
  "steps": [{
      "step_name": "登录系统并导航至规则造数脚本模块",
      "idx": 1,
      "step_description": "登录盘庚云测试系统，从系统主页进入数据管理模块，从数据管理模块进入规则造数脚本功能模块",
      "test_data": "用户: xing.hu, 密码: myPwd",
      "step_result": "登录成功，成功加载规则造数列表页面"
    },
    {
      "step_name": "验证查询功能",
      "idx": 2,
      "step_description": "输入脚本名称，点击查询按钮",
      "test_data": "脚本名称：test_112233"
      "step_result": "系统展示所有规则造数脚本信息"
    }]
}

Output should be like:
{
"list": [
  {
    "num": 1,
    "action": "INPUT",
    "description": "输入用户名",
    "variableName": "用户名",
    "variableValue":  "xing.hu",
    "element": true,
    "expected_res": "用户名输入框中已输入内容"
  },
  {
    "num": 2,
    "action": "INPUT",
    "description": "输入密码",
    "variableName": "密码",
    "variableValue": "myPwd",
    "element": true,
    "expected_res": "密码输入框中已输入内容"
  },
  {
    "num": 3,
    "action": "CLICK",
    "description": "点击登录按钮",
    "variableName": null,
    "variableValue": null,
    "element": true,
    "expected_res": "登录成功，页面跳转至系统界面"
  },
  {
    "num": 4,
    "action": "CLICK",
    "description": "点击【数据管理】菜单",
    "variableName": null,
    "variableValue": null,
    "element": True,
    "expected_res": "成功加载数据管理页面"
  },
  {
    "num": 5,
    "action": "CLICK",
    "description": "点击【规则造数脚本】菜单",
    "variableName": null,
    "variableValue": null,
    "element": true,
    "expected_res": "成功加载规则造数脚本页面"
  },
  {
    "num": 6,
    "action": "INPUT",
    "description": "输入脚本名称",
    "variableName": "脚本名称",
    "variableValue": "test_112233",
    "element": true,
    "expected_res": "脚本名称成功输入"
  },
  {
    "num": 7,
    "action": "CLICK",
    "description": "点击查询按钮",
    "variableName": null,
    "variableValue": null,
    "element": true,
    "expected_res": "触发查询操作，系统展示名称为【test_112233】的规则造数脚本详细信息"
  }]
}

"""

QUERY = """
Now, here is the test case:\n
{_TASK}\n
Please split the case into executable actions.
"""












