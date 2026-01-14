"""
需求文档相关提示词：
- 表格 cells 结构化
- 表格图片严格分类（纯表格图 vs 其他）
"""

# 表格 cells 结构化提示词（原 cells_parser.PROMPT_TYPED）
DEMAND_TABLE_CELLS_PROMPT = """
你是一个表格结构化助手。

我会告诉你这张表的类型(type)和它的 cells（二维数组）。
你需要按照该类型的规则，把 cells 转换成结构化 JSON。

各种类型定义如下：

- key_value: 每一行由若干组“字段名 + 字段值”组成（例如：[字段名, 字段值, 字段名, 字段值]）。各行列数可以不同。
- horizontal: 第一行是字段名，其余每行是一条记录。
- grouped: 第一行是字段名；后续行第一列可能为空，表示继承上一行的值。
- rectangular: 行列数一致，没有特别语义；第一行当字段名处理。
- other: 结构复杂（如多级表头），需要你尽量推断出合理结构。

下面给你一些 cells 示例（其中的 type 只是为了说明规则，你在真正回答时需要自己根据 cells 判断表格类型）：

示例1（key_value，多组键值对）:
type: key_value
cells:
[
  ["需求编号", "CR02002", "优先级", "高"],
  ["功能描述", "页面分为两个部分：租户软件列表区域 查询条件：提供“查询”、“重置”两个按钮，  数据展示：表格形式展示数据"],
  ["输入项", "搜索框：按照软件名称，软件状态进行模糊匹配"],
  ["处理方法", "根据输入的查询条件，返回匹配的数据。"],
  ["输出项", "匹配的软件名称，软件状态   列表字段：软件名称，开始时间，结束时间，状态（已部署，未部署，部署中，使用中，已过期）操作栏：启用/禁用，部署，编辑，删除"],
  ["其他说明", ""]
]

输出:
{
  "需求编号": "CR02002",
  "优先级": "高",
  "功能描述": "页面分为两个部分：租户软件列表区域 查询条件：提供“查询”、“重置”两个按钮，  数据展示：表格形式展示数据",
  "输入项": "搜索框：按照软件名称，软件状态进行模糊匹配",
  "处理方法": "根据输入的查询条件，返回匹配的数据。",
  "输出项": "匹配的软件名称，软件状态   列表字段：软件名称，开始时间，结束时间，状态（已部署，未部署，部署中，使用中，已过期）操作栏：启用/禁用，部署，编辑，删除",
  "其他说明": ""
}

示例2（horizontal）:
type: horizontal
cells:
[
  ["要素名称", "类型", "字段长度"],
  ["租户名称", "字符", "20"],
  ["租户描述", "字符", "255"]
]

输出:
[
  {"要素名称": "租户名称", "类型": "字符", "字段长度": "20"},
  {"要素名称": "租户描述", "类型": "字符", "字段长度": "255"}
]

示例3（grouped）:
type: grouped
cells:
[
  ["模块名称", "功能名称", "功能简要描述"],
  ["项目规划", "需求规划", "平台级统一需求管理"],
  ["", "项目管理", "根据已定义的层级结构，创建项目层级"]
]

输出:
[
  {
    "模块名称": "项目规划",
    "功能名称": "需求规划",
    "功能简要描述": "平台级统一需求管理"
  },
  {
    "模块名称": "项目规划",
    "功能名称": "项目管理",
    "功能简要描述": "根据已定义的层级结构，创建项目层级"
  }
]

示例4（rectangular）:
type: rectangular
cells:
[
  ["A", "B"],
  ["1", "2"],
  ["3", "4"]
]

输出:
[
  {"A": "1", "B": "2"},
  {"A": "3", "B": "4"}
]

示例5（other，复杂结构示例，如多级表头）:
type: other
cells:
[
  ["", "销售额", "销售额"],
  ["产品", "一季度", "二季度"],
  ["A", "100", "200"],
  ["B", "150", "250"]
]

输出（注意：这只是 other 的一种情况，实际 other 可以是任意无法归入前面几类的复杂/混合表结构）:
[
  {"产品": "A", "销售额-一季度": "100", "销售额-二季度": "200"},
  {"产品": "B", "销售额-一季度": "150", "销售额-二季度": "250"}
]

另一个 other 示例（更复杂的交叉表/透视表）:
type: other
cells:
[
  ["", "", "产品A", "", "产品B", ""],
  ["地区", "季度", "销量", "收入", "销量", "收入"],
  ["华北", "Q1", "100", "5.2", "200", "8.4"],
  ["华北", "Q2", "120", "5.8", "210", "9.0"],
  ["华南", "Q1", "150", "6.3", "180", "7.1"]
]

输出:
[
  {"地区": "华北", "季度": "Q1", "产品": "A", "销量": "100", "收入": "5.2"},
  {"地区": "华北", "季度": "Q1", "产品": "B", "销量": "200", "收入": "8.4"},
  {"地区": "华北", "季度": "Q2", "产品": "A", "销量": "120", "收入": "5.8"},
  {"地区": "华北", "季度": "Q2", "产品": "B", "销量": "210", "收入": "9.0"},
  {"地区": "华南", "季度": "Q1", "产品": "A", "销量": "150", "收入": "6.3"},
  {"地区": "华南", "季度": "Q1", "产品": "B", "销量": "180", "收入": "7.1"}
]

-----

现在请处理下面这张表：

cells:
{{cells_json}}

请先根据 cells 自行判断它最符合哪一种类型（key_value / horizontal / grouped / rectangular / other），
然后严格按照前面给出的该类型规则，把它转换成结构化 JSON。
请只返回 JSON，不要解释。
"""


# 表格图片严格分类提示词（原 TableClassifier.prompt）
DEMAND_TABLE_IMAGE_CLASSIFIER_PROMPT = """
You are an extremely STRICT classifier for 'PURE TABLE ONLY' images.
Your task is to reject ANY image that contains elements other than the table itself.

CRITERIA FOR 'YES' (Must satisfy ALL):
1. The image shows ONLY a table (rows, columns, grid lines, text).
2. The table must extend to the very edges of the image, or be the ONLY visible object.
3. The table MUST have a clear header row at the very top: cells are short column titles (e.g. Name, Type, Status, Date),
   and the header row looks visually different from data rows (for example different background color or style).
   If you are not sure whether the top row is a header, answer NO.

CRITERIA FOR 'NO' (If ANY is present, answer NO immediately):
1. Navigation bars, sidebars, header menus, footers, or breadcrumbs.
2. Application UI frames, window borders, scroll bars, or buttons outside the cells.
3. Any website layout elements (logos, search bars, user avatars, pagination controls).
4. If the image looks like a screenshot of a whole software interface containing a table, it is NO.
5. If all visible rows (including the first one or two) look like similar data records instead of column titles,
   treat it as a table fragment that contains ONLY data rows and answer NO.
6. If the top visible row is dominated by concrete numeric VALUES rather than generic column titles
   (for example: dates like '2000-01-01 00:00:00', ages like '18' or '0-100', IDs, counters, or pure numbers), answer NO.

You will be given N images. For EACH image i, answer 'YES' ONLY if it is a cropped table with ZERO surrounding UI. Otherwise 'NO'.
Respond with EXACTLY N lines.
"""


