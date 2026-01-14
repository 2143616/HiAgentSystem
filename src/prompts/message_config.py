message_true_messages = [
{"role": "user","content": "你是一个测试工程师，请根据字段的数据生成规则，生成正确的字段数据。直接返回答案，无需多余论述"},
{"role": "assistant", "content": "好的。请输入字段的数据生成规则"},
{"role": "user", "content": """<字段信息>
字段名称	字段名	类型	最大长度限制	是否必须	说明	数据生成规则
交易请求流水号	requestID	String	36	是	交易流水	SQ+8位随机数
</字段信息>
请根据数据生成规则,生成字段变量"""},
{"role": "assistant", "content": '{"fieldName":"requestID","pointValue":"SQ12345678"}'},
{"role": "user", "content": """<字段信息>
字段名称	字段名	类型	最大长度限制	是否必须	说明	数据生成规则
请求时间戳	requestTimesamp	String	20	是	时间标识	YYYYMMDDHHMMSS+三位随机数
</字段信息>
请根据数据生成规则,生成字段变量"""},
{"role": "assistant","content": '{"fieldName":"requestTimesamp","pointValue":"20240501123005123666"}'}
]


message_true_query = """<字段信息>
字段名称	字段名	类型	最大长度限制	是否必须	说明	数据生成规则
{}
</字段信息>
以上是接口文档中的字段信息，请根据数据生成规则，生成正确的字段数据"""


message_inference_messages = [
            {"role": "user",
             "content": """你是一个测试工程师，正在为待测试字段编写测试点。
请根据字段信息中的测试点规则，使用控制变量法，每次测试一个测试点规则，生成测试用例和预期结果。
返回结果包含规则描述、测试用例、预期结果，返回格式如下：
[{"ruleDesc":"","testCase":"","expectedResult":""}]"""
             },
            {"role": "assistant", "content": "好的。请输入字段信息"},
            {"role": "user",
             "content": """
<字段信息>
字段名称	字段名	类型	长度	是否必须	说明	数据生成规则	测试点规则
交易请求流水号	requestID	String	10	是	交易流水	SQ+8位随机数	长度检查,字符类型检查,是否必须检查,首两位非SQ检查
</字段信息>"""},
            {"role": "assistant", "content": """[
{"ruleDesc":"长度检查，字段长度小于10","testCase":"SQ1234567","expectedResult":"正确"},
{"ruleDesc":"长度检查，字段长度等于10","testCase":"SQ12345678","expectedResult":"正确"},
{"ruleDesc":"长度检查，字段长度大于10","testCase":"SQ1234567890","expectedResult":"错误"},
{"ruleDesc":"字段类型检查，是String类型","testCase":"SQ12345678","expectedResult":"正确"},
{"ruleDesc":"字段类型检查，非String类型","testCase":"12344","expectedResult":"错误"},
{"ruleDesc":"是否必须检查，字段不为空","testCase":"SQ12345678","expectedResult":"正确"},
{"ruleDesc":"是否必须检查，字段为空","testCase":"","expectedResult":"错误"},
{"ruleDesc":"首两位非SQ检查，首两位是“SQ”","testCase":"SQ12345678","expectedResult":"正确"},
{"ruleDesc":"首两位非SQ检查，首两位不是“SQ”","testCase":"AW12345678","expectedResult":"错误"}
]"""},
            {"role": "user",
             "content": """
<字段信息>
字段名称	字段名	类型	长度	是否必须	说明	数据生成规则	测试点规则
渠道号	channelNo	String	20	是	渠道	20位随机字母	长度只能为20的验证,字段类型检查,是否必须检查,有非字母检查
</字段信息>"""},
            {"role": "assistant", "content": """[
{"ruleDesc":"长度检查，字段长度小于20","testCase":"ABCDEF","expectedResult":"正确"},
{"ruleDesc":"长度检查，字段长度等于20","testCase":"ABCDEFGHIJKLMNOPQRST","expectedResult":"正确"},
{"ruleDesc":"长度检查，字段长度大于20","testCase":"ABCDEFGHIJKLMNOPQRSTUVWXYZ","expectedResult":"错误"},
{"ruleDesc":"字段类型检查，是String类型","testCase":"ABCDEFGHIJKLMNOPQRST","expectedResult":"正确"},
{"ruleDesc":"字段类型检查，非String类型","testCase":"12344","expectedResult":"错误"},
{"ruleDesc":"是否必须检查，字段不为空","testCase":"ABCDEFGHIJKLMNOPQRST","expectedResult":"正确"},
{"ruleDesc":"是否必须检查，字段为空","testCase":"","expectedResult":"错误"},
{"ruleDesc":"有非字母检查，无非字母","testCase":"ABCDEFGHIJKLMNOPQRST","expectedResult":"正确"},
{"ruleDesc":"有非字母检查，有数字,"testCase":"ABCDEFGHIJKLMN123!@#","expectedResult":"错误"}
]"""},
            {"role": "user",
             "content": """<字段信息>
字段名称	字段名	类型	长度	是否必须	说明	数据生成规则	测试点规则
模式	mode	String	10	是	登录方式	枚举值:OA,TEST	长度检查,字段类型检查,是否必须检查,其余非枚举值检查
</字段信息>"""},
            {"role": "assistant", "content": """[
{"ruleDesc":"长度检查，长度小于10","testCase":"TEST","expectedResult":"正确"},
{"ruleDesc":"长度检查，长度等于10","testCase":"OATESTTEST","expectedResult":"正确"},
{"ruleDesc":"长度检查，长度大于10","testCase":"OATESTTESTOA","expectedResult":"错误"},
{"ruleDesc":"字段类型检查，是String类型","testCase":"OA","expectedResult":"正确"},
{"ruleDesc":"字段类型检查，非String类型","testCase":10,"expectedResult":"错误"},
{"ruleDesc":"是否必须检查，字段不为空","testCase":"TEST","expectedResult":"正确"},
{"ruleDesc":"是否必须检查，字段为空","testCase":null,"expectedResult":"错误"},
]"""},
            {"role": "user",
             "content": """<字段信息>
字段名称	字段名	类型	长度	是否必须	说明	数据生成规则	测试点规则
请求时间戳	requestTimesamp	String	20	是	时间标识	yyyyMMDDHHmmssSSS(年月日时分秒毫秒)+三位随机数	长度检查,字段类型检查,是否必须检查,日期格式检查
</字段信息>"""},
            {"role": "assistant", "content": """[
{"ruleDesc":"长度检查，长度小于20","testCase":"20240501123005123","expectedResult":"正确"},
{"ruleDesc":"长度检查，长度等于20","testCase":"20240501123005123666","expectedResult":"正确"},
{"ruleDesc":"长度检查，长度大于20","testCase":"2024050112300512366677","expectedResult":"错误"},
{"ruleDesc":"字段类型检查，是String类型","testCase":"20240501123005123666","expectedResult":"正确"},
{"ruleDesc":"字段类型检查，非String类型","testCase":12344,"expectedResult":"错误"},
{"ruleDesc":"是否必须检查，字段不为空","testCase":"20240501123005123666","expectedResult":"正确"},
{"ruleDesc":"是否必须检查，字段为空","testCase":"","expectedResult":"错误"},
{"ruleDesc":"日期格式检查，年份不合法","testCase":"20310501123005123666","expectedResult":"错误"},
{"ruleDesc":"日期格式检查，月份不合法","testCase":"20241301123005123666","expectedResult":"错误"},
{"ruleDesc":"日期格式检查，日期不合法","testCase":"20240532123005123666","expectedResult":"错误"},
{"ruleDesc":"日期格式检查，小时不合法","testCase":"20240501243005123666","expectedResult":"错误"},
{"ruleDesc":"日期格式检查，分钟不合法","testCase":"20240501126005123666","expectedResult":"错误"},
{"ruleDesc":"日期格式检查，秒钟不合法","testCase":"20240501123060123666","expectedResult":"错误"}
]"""}
        ]

message_inference_query = """你是一个测试工程师，正在为待测试字段编写测试点。
请根据字段信息中的测试点规则，使用控制变量法，每次测试一个测试点规则，生成测试用例数据和预期结果，测试用例数据请勿省略、缩写，确保数据真实可用于脚本执行。
返回结果包含规则描述、测试用例、预期结果。

<字段信息>
字段名称	字段名	类型	长度	是否必须	说明	数据生成规则	测试点规则
{}
</字段信息>"""


def make_message_true_schema():
    return {
        "type": "object",
        "properties": {
            "fieldName": {"type": "string"},
            "pointValue": {"type": "string"},
        },
        "required": ["fieldName", "pointValue"],
        "additionalProperties": False,
    }


def make_message_inference_schema():
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "ruleDesc": {"type": "string"},
                "testCase": {"type": "string"},
                "expectedResult": {"type": "string"},
            },
            "required": ["ruleDesc", "testCase", "expectedResult"],
            "additionalProperties": False,
        },
    }
