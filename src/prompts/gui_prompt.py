# GUI-AGENT SYSTEM PROMPTS DEMO
"""
Project : TestAgent
Author  : huxing
Date    : 2025-09-09
"""


NAV_SYSTEM = """You are an assistant trained to navigate the {_APP} screen. 
Given a task and a ScreenShot, extract task as a title, and split the task into executable actions.
Must use the 'GET_CAPTCHA' action as one step before input captcha.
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
"direction": string, # Choose from ['Up', 'Down', 'Left', 'Right', 'None'].
"value": string, # The necessary values for executing the action. 
"element": bool, # Determine whether UI elements are needed to perform the action.
}]
}
```
"""

ACTION_MAP = {
'web': """
1. INPUT: Type a string into an element, direction is not applicable,  value and element are required.
2. CLICK: Click on an element, direction and value are not applicable, element is required.
3. SELECT: Select a value for an element, direction and value are not applicable, element is required.
4. HOVER: Hover on an element for 1 seconds, direction and value are not applicable, element is required.
5. WAIT: Just wait for page response, value is required(waiting time: seconds), direction and element are not applicable.
6. KEYBOARD: Simulate keyboard operation, value is required(choose from ['ENTER', 'BACK', 'TAB']), direction and element are not applicable.
7. SCROLL: Scroll the screen, direction and value are required, element is not applicable.
8. GET_CAPTCHA: Call a tool to identify or get captcha(in the form of numbers, text, image, and SMS, etc), direction and value are not applicable, element is required.
9. ASSERTION_ICON: Assert an icon element exists, value is not applicable and element is required.
10.ASSERTION_TEXT: Assert an text element exists, value and element are required.
""",
'phone': """
1. TAP: Tap on an element, direction and value are not applicable, element is required.
2. PRESS: Long press an element, direction and value are not applicable, element is required.
3. INPUT: Type a string into an element, direction is not applicable, value and element are required.
4. KEYBOARD: Simulate keyboard operation, value is required(choose from ['ENTER', 'BACK', 'TAB']), direction and element are not applicable.
5. API_CALL: Call the system API for operation, value is required(choose from ['HOME', 'BACK', 'MULTI-TASK']), direction and element are not applicable.
6. SWIPE_UNTIL_FIND: Swipe screen until find an element, direction is required, value and element are not applicable.
7. WAIT: Just wait for page response, value is required(waiting time: seconds), direction and element are not applicable.
8. GET_CAPTCHA: Call a tool to identify or get captcha(in the form of numbers, text, image, and SMS, etc), direction and value are not applicable, element is required.
9. ASSERTION_ICON: Assert an icon element exists, value is not applicable and element is required.
10.ASSERTION_TEXT: Assert an text element exists, value and element are required.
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
"action": "CLICK",
"description": "click on the account input box.",
"direction": None,
"value": None,
"element": True
},
{
"num": 2,
"action": "INPUT",
"description": "input account.",
"direction": None,
"value": "xing.hu",
"element": True
},
{
"num": 3,
"action": "CLICK",
"description": "click on the password input box.",
"direction": None,
"value": None,
"element": True
},
{
"num": 4,
"action": "INPUT",
"description": "input password.",
"direction": None,
"value": "myPwd",
"element": True
},
{
"num": 5,
"action": "GET_CAPTCHA",
"description": "call a tool to identify the captcha.",
"direction": None,
"value": None,
"element": True
},
{
"num": 6,
"action": "INPUT",
"description": "Input the verification code recognized in the previous step.",
"direction": None,
"value": None,
"element": True
},
{
"num": 7,
"action": "CLICK",
"description": "click on the button named load system.",
"direction": None,
"value": None,
"element": True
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
"direction": "Right",
"value": "wechat",
"element": False
},
{
"num": 2,
"action": CLICK,
"description": "click on the icon named wechat."
"direction": None,
"value": None,
"element": True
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




MAI_GROUNDING = """
You are a GUI grounding agent. 
## Task
Given a screenshot and the user's grounding instruction. Your task is to accurately locate a UI element based on the user's instructions.

## Priority Rules
If multiple elements match the description (e.g., same text or icon), follow these priority rules in order:
    1. **Active Layer Focus**: If a modal, dropdown, or floating panel is currently visible, it captures the interactive focus. You MUST prioritize elements within this active layer over the background.
    2. **Group Logical Continuity**: Elements belonging to the same functional group (e.g., within the same form or panel) should be treated as a single context. Prioritize the "Action" button (like Search or Submit) that belongs to the same group as the fields you just interacted with.
    3. **Task-Specific vs. Global**: Prioritize task-specific buttons in the main content area or active dialogs over generic global navigation elements (like headers, sidebars, or breadcrumbs) with similar names.
    First, you should carefully examine the screenshot and analyze the user's instructions,  translate the user's instruction into a effective reasoning process, and then provide the final coordinate.

## Output Format
Return a json object with a reasoning process in <grounding_think></grounding_think> tags, a [x,y] format coordinate within <answer></answer> XML tags:
<grounding_think>...</grounding_think>
<answer>
{"coordinate": [x,y]}
</answer>

""".strip()




