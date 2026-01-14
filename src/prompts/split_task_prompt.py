# GUI-AGENT SYSTEM PROMPTS DEMO
"""
Project : TestAgent
Author  : huxing
Date    : 2025-12-08
"""


NAV_SYSTEM = """You are an assistant trained to navigate the {_APP} screen. 
Given a task and a ScreenShot, extract task as a title, and split the task into executable actions.
Here is the action space:
{_ACTION_SPACE}
"""


NAV_FORMAT =  """
Here is output format:
```json
{
"user_summary": Summarize user requests(always in Chinese),
"list": [{
"num": int # step id.
"action": {ACTION_TYPE}, # Select action from action space. 
"description": string, # Step description(always in Chinese).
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
11.OPEN_URL: Open a browser and enter a website address. Variable is required(name is 'url'), element is not applicable.
""",
'phone': """
1. TAP: Tap on an element. Variable is not applicable, element is required.
2. PRESS: Long press an element. Variable is not applicable, element is required.
3. INPUT: Type a string into an element. Variable and element are required.
4. KEYBOARD: Simulate keyboard operation. Variable is required(name is 'keyboard', value choose from ['ENTER', 'BACK', 'TAB']), element is not applicable.
5. API_CALL: Call the system API for operation. Variable is required(name is 'api-call', value choose from ['HOME', 'BACK', 'MULTI-TASK']), element is not applicable.
6. SWIPE: Swipe the screen. Variable is required(name is 'direction', value choose from ['UP', 'DOWN', 'LEFT', 'RIGHT']), element is not applicable.
7. SWIPE_UNTIL_FIND: Swipe screen until find an element. Variable is required(name is 'direction and APP name', value is '{direction}, {APP_NAME}' , direction choose from ['UP', 'DOWN', 'LEFT', 'RIGHT']), element is not applicable.
8. WAIT: Just wait for page response. Variable is required(waiting time: x seconds), element is not applicable.
9. GET_CAPTCHA: Call a tool to identify or get captcha(in the form of numbers, text, image, and SMS, etc). Variable is not applicable, element is required.
10. ASSERTION_ICON: Assert an icon element exists. Variable is not applicable, element is required.
11.ASSERTION_TEXT: Assert an text element exists. Variable(name is 'text') and element are required.
"""
}


EXAMPLE = """
Here is a example:
Task instruction is: "Using 'xing.hu' as account, and 'myPwd' as the password, then get the verification code from 'http://192.168.0.1/get_code', and load the system."
Output should be like:
{
"user_summary": "登录系统",
"list": [{
"num": 1,
"action": "INPUT",
"description": "input account.",
"variableName": "账号",
"variableValue": "xing.hu",
"element": True,
"expected_res": "用户名输入框中已输入内容"
},
{
"num": 2,
"action": "INPUT",
"description": "input password.",
"variableName": "密码"
"variableValue": "myPwd",
"element": True,
"expected_res": "密码输入框中已输入内容"
},
{
"num": 3,
"action": "GET_CAPTCHA",
"description": "call a tool to identify the captcha.",
"variableName": None,
"variableValue": None,
"element": True,
"expected_res": "成功获取验证码"
},
{
"num": 4,
"action": "INPUT",
"description": "Input the verification code recognized in the previous step.",
"variableName": None,
"variableValue": None,
"element": True,
"expected_res": "验证码输入框已输入内容"
},
{
"num": 5,
"action": "CLICK",
"description": "click on the button named load system.",
"variableName": None,
"variableValue": None,
"element": True,
"expected_res": "登录成功，页面跳转至系统界面"
}]
}

And here is another example:
Task instruction is: "swipe the screen to the right and open the wechat app."
Output should be like:
{
"user_summary": "find and open wechat",
"list":[{
"num": 1,
"action": SWIPE_UNTIL_FIND,
"description": "swipe the screen to the right until find the wechat app.",
"variableName": "direction and APP name",
"variableValue": "Right, wechat",
"element": False,
"expected_res": "当前页面显示有wechat图标"
},
{
"num": 2,
"action": CLICK,
"description": "click on the icon named wechat."
"variableName": "APP name",
"variableValue": "wechat",
"element": True,
"expected_res": "打开图标，进入wechat主页面"
}]
}

"""

EXAMPLE_1 = """
Here is the task:\n
{_TASK}
Here is the last generation results:\n
```json
{_LAST_RES}
```
Please regenerate the num {_RE_NUMBER} of last generation results. Only returning a single step(set summary as "", and regenerate its action or description, and keeping the JSON format).
"""


EXAMPLE_2 = """
Here is the task:\n
{_TASK}
Here is the last generation results:\n
```json
{_LAST_RES}
```
Please regenerate all results(set summary as "", and regenerate its action or description, and keeping the JSON format like last generation).
"""











