# 								知识库管理 API 文档

## 1. 业务响应状态码说明

##### JsonResult

通用返回包装类。

| 字段      | 类型    | 说明                           |
| :-------- | :------ | :----------------------------- |
| `success` | Boolean | 是否成功                       |
| `code`    | Integer | HTTP 状态码或业务状态码        |
| `message` | String  | 提示信息                       |
| `result`  | Object  | 业务数据对象 (`JSONObject`)    |
| `e`       | Object  | 错误详情对象（仅在失败时非空） |

| Code    | 含义               | 取值逻辑 / 场景                                              |
| :------ | :----------------- | :----------------------------------------------------------- |
| **200** | **成功**           | 接口正常执行完毕，数据返回正确。                             |
| **400** | **请求参数错误**   | 1. 前端传入的参数格式错误、必填项缺失等。 2. 业务规则校验不通过（如：库存不足、状态非法）。 3. 显式调用 `validationError()` 时返回。 |
| **500** | **服务器内部错误** | 1. 代码中显式抛出 `errorMessage`。 2. 发生未捕获的异常（Exception）。 3. 默认的业务错误码。 |



## 2. 接口列表

### 2.1 资产库-批量-新增接口

**描述**: 知识库-批量创建【多个】资产库
**路径**: `/kb/openApi/testAsse/createAssets`
**方法**: `POST`
**Content-Type**: `application/json`

#### 2.1.1 接口说明

对外开放接口，无需token。用于批量创建新的资产库节点。

#### 2.1.2 接口并发限制

单次请求，50个资产以内，10QPS

#### 2.1.3 请求参数

| 参数名   | 类型          | 必填 | 说明                                       | 示例值             |
| :------- | :------------ | :--- | :----------------------------------------- | :----------------- |
| `assets` | Array[Object] | 是   | 资产列表。每个对象代表一个待创建的资产库。 | `[ {...}, {...} ]` |

**`assets` 数组内部对象结构：**

| 字段名     | 类型          | 必填 | 说明                                                         | 示例值                 |
| :--------- | :------------ | :--- | :----------------------------------------------------------- | :--------------------- |
| `kbId`     | String        | 是   | **唯一标识**。前端生成的UUID或业务ID，用于后续关联文件上传。 | `"asset_001"`          |
| kbName`    | String        | 是   | 资产库名称                                                   | `"2023年财务审计报告"` |
| `parentId` | String        | 否   | 父级目录ID。若为空或null，则默认创建在根目录下。             | `"root_parent_id"`     |
| `tags`     | Array[String] | 否   | 资产标签列表。用于分类检索。                                 | `["finance", "audit"]` |

> **💡 前端对接最佳实践 (JSON 构造)**
>
> 后端接收标准的 JSON Body，请确保 Content-Type 为 `application/json`。
>
> ```
> const payload = {
>   assets: [
>     {
>       kbId: "uuid_1",
>       kbName: "项目A文档库",
>       parentId: "parent_dir_1",
>       tags: ["project_a", "internal"]
>     },
>     {
>       kbId: "uuid_2",
>       kbName: "项目B文档库",
>       parentId: null, // 表示放在根目录
>       tags: ["project_b"]
>     }
>   ]
> };
> 
> fetch('/kb/openApi/testAsse/createAssets', {
>   method: 'POST',
>   headers: {
>     'Content-Type': 'application/json'
>   },
>   body: JSON.stringify(payload)
> });
> ```

#### 2.1.4 业务逻辑说明

1. **幂等性检查**：如果传入的 `kbId` 已存在，该条记录将被跳过（视为成功，不报错），并返回现有信息。
2. **层级校验**：如果指定的 `parentId` 不存在，该条创建请求将失败，并在结果中单独标记错误原因。
3. **事务控制**：整个批次作为一个事务处理。若发生严重系统异常（如DB宕机），可能全部回滚；若仅个别数据冲突，则部分成功。

#### 2.1.5 请求示例 (CURL)

```
curl -X POST "http://localhost:8080/kb/openApi/testAsse/createAssets" \
-H "Content-Type: application/json" \
-d '{
  "assets": [
    {
      "kbId": "asset_001",
      "kbName": "研发部技术文档",
      "parentId": "dept_root_01",
      "tags": ["tech", "R&D"]
    },
    {
      "kbId": "asset_002",
      "kbName": "市场部宣传素材",
      "parentId": "",
      "tags": ["marketing"]
    }
  ]
}'
```

#### 2.1.6 响应结果

###### **成功响应 (200 OK)**

即使部分资产创建失败（如父ID不存在），只要未抛出全局异常，接口仍返回 200，并通过 `result` 中的 `successList` 和 `failList` 区分状态。

场景 A：全部成功

```
{
  "success": true,
  "code": 200,
  "message": "本次提交创建2个资产，成功2个，失败0个",
  "result": {
    "successList": [
      {
        "kbId": "asset_001",
        "kbName": "研发部技术文档",
        "parentId": "dept_root_01",
        "status": "CREATED",
        "createTime": "2023-10-27T10:00:00Z"
      },
      {
        "kbId": "asset_002",
        "kbName": "市场部宣传素材",
        "parentId": null,
        "status": "CREATED",
        "createTime": "2023-10-27T10:00:00Z"
      }
    ],
    "failList": []
  },
  "e": null
}
```

场景 B：部分失败

```
{
  "success": true,
  "code": 200,
  "message": "本次提交创建2个资产，成功1个，失败1个",
  "result": {
    "successList": [
      {
        "kbId": "asset_001",
        "kbName": "研发部技术文档",
        "parentId": "dept_root_01",
        "status": "CREATED",
        "createTime": "2023-10-27T10:00:00Z"
      }
    ],
    "failList": [
      {
        "kbId": "asset_002",
        "kbName": "市场部宣传素材",
        "errorReason": "Parent directory 'invalid_id' not found."
      }
    ]
  },
  "e": null
}
```

###### **错误响应 (500)**

当发生未捕获的系统异常（如数据库连接失败、参数格式严重错误等）时返回。

```
{
  "success": false,
  "code": 500,
  "message": "Internal Server Error: Database connection timeout",
  "result": null,
  "e": {
    "type": "DatabaseException",
    "detail": "Connection refused"
  }
}
```

### 2.2. 上传-资产-接口

**描述**: 知识库-上传【多个】文件
**路径**: `/kb/openApi/testAsse/uploadFiles`
**方法**: `POST`
**Content-Type**: `multipart/form-data`

#### 2.2.1 接口说明

对外开放接口，无需token。

#### 2.2.2 接口并发限制

 单次请求，20个文件以内，30QPS

#### 2.2.3 请求参数

| 参数名      | 类型         | 必填 | 说明                                                         | 示例值                                               |
| :---------- | :----------- | :--- | :----------------------------------------------------------- | :--------------------------------------------------- |
| `kbId`      | String       | 是   | 资产库 ID                                                    | `"1234567890"`                                       |
| `files`     | File Array   | 是   | 上传的文件列表。 **关键**: 前端的 `FormData.append` 第一个参数即为后端解析的 `key`。建议格式：`file_0`, `file_1`… | `[file1.pdf, file2.docx]`                            |
| `configs`   | String Array | 是   | 对应文件的解析配置 JSON 字符串。 **关键: 必须与文件名或 Key 一一对应。 格式: `"[{\"fileName\":\"test.pdf\",\"config\":{...}}, ...]"` 或者更推荐的方式： 对于每个文件 Key (如 `file_0`)，额外发送一个名为 `file_0_config` 的参数，值为 JSON 字符串。 | `"{\"build_method\":\"smart\", \"chunk_size\":500}"` |
| needDowload | Boolean      | 是   | 文件是否需要下载                                             | `true`                                               |

> **💡 前端对接最佳实践 (FormData 构造)**
>
> 为了配合后端 `getKbFileInfoBos` 方法中的 `request.getParameter(key + "_config")`，前端应按以下方式构建 FormData：
>
> ```
> const formData = new FormData();
> 
> // 1. 基础参数
> formData.append('kbId', 'your_kb_id');
> formData.append('deepdoc', true);
> formData.append('needDowload', true);
> 
> // 2. 文件与配置
> const file1 = document.getElementById('file1').files[0];
> const file2 = document.getElementById('file2').files[0];
> 
> // 假设我们使用 'file_0' 和 'file_1' 作为 Key
> 
> // 添加文件
> formData.append('file_0', file1);
> formData.append('file_1', file2);
> 
> // 添加对应的配置 (Key + "_config")
> // 注意：这里直接传 JSON 对象，浏览器会自动转为字符串，或者手动 JSON.stringify
> const config1 = { build_method: "smart", chunk_size: 500 };
> const config2 = { build_method: "regular", chunk_size: 300 };
> 
> formData.append('file_0_config', JSON.stringify(config1));
> formData.append('file_1_config', JSON.stringify(config2));
> ```

#### 2.2.4 解析配置参数详解 (`parseConfigSnapshot`)

每个文件可以通过 `key_config` 传递以下 JSON 配置对象。这些配置将影响 Python 侧的文件解析行为。

| 字段名                       | 类型      | 必填 | 默认值/建议值     | 说明                                                                                         |
|:--------------------------|:--------|:---|:------------|:-------------------------------------------------------------------------------------------|
| `really_file_name`        | String  | 是  | `null`      | 真实文件名 带文件类型后缀 如 ：xxxx.docx                                                                 |
| `file_size`               | long    | 是  | `0`         | 真实文件大小 单位（字节） 代码示例：file.getSize()                                                          |
| `parser_type`             | String  | 否  | `null`      | 暂未直接驱动。建议传 `deepdoc` 或 `plain_text`，作为 Java 文件策略记录。当前 Python 实际解析器选择主要看顶层 `deepdoc` 和文件类型。 |
| `build_method`            | String  | 否  | `smart`     | **构建方式**。 - `smart`: 智能构建 - `regular`: 普通构建 - `parent_context`: 父子上下文构建                    |
| `pdf_parser`              | String  | 否  | `null`      | 暂未直接驱动。建议 PDF DeepDoc 时传 `deepdoc`。当前实际 PDF DeepDoc 选择主要看顶层 `deepdoc`。                     |
| `chunk_method`            | String  | 否  | `current`   | **切分方法**。当前建议固定传 `current`。                                                                |
| `chunk_size`              | Integer | 否  | -           | **Chunk 大小**。普通/智能切分的 token 数量或字符数限制。                                                      |
| `chunk_overlap`           | Integer | 否  | -           | **重叠大小**。普通/智能切分时，相邻 Chunk 之间的重叠 token 数。                                                  |
| `delimiter`               | String  | 否  | `[。？！.?!]`  | **切分分隔符**。自定义切分使用的正则表达式或字符集。                                                               |
| `child_chunk_size`        | Integer | 否  | -           | **子块大小**。父子上下文检索模式下，子块的长度限制。                                                               |
| `child_chunk_overlap`     | Integer | 否  | -           | **子块重叠**。父子上下文检索模式下，子块之间的重叠量。                                                              |
| `parent_context_size`     | Integer | 否  | -           | **父上下文长度**。命中子块后，动态补全的父上下文长度。                                                              |
| `parent_context_scope`    | String  | 否  | `same_file` | **父上下文范围**。当前建议固定 `same_file`（仅在当前文件内查找上下文）。                                               |
| `page_index_enabled`      | Boolean | 否  | `false`     | **目录增强**。是否为该文件启用 PageIndex/目录结构增强构建。                                                      |
| `page_index_context_size` | Integer | 否  | -           | **预留字段**。当前暂未实际使用，第一版父上下文长度仍看 `parent_context_size`。                                       |

#### 2.2.5 请求示例 (CURL)

```
curl -X POST "http://localhost:8080/uploadFiles" \
-H "Content-Type: multipart/form-data" \
-F "kbId=12345" \
-F "deepdoc=true" \
-F "fieldDep=1" \
-F "kbsCategory=2" \
-F "file_0=@/path/to/report.pdf" \
-F "file_0_config={\"build_method\":\"smart\", \"chunk_size\":500, \"chunk_overlap\":50}" \
-F "file_1=@/path/to/manual.docx" \
-F "file_1_config={\"build_method\":\"regular\", \"chunk_size\":300}"
```

#### 2.2.6 响应结果

###### **成功响应 (200 OK)**

即使部分文件上传失败，只要未抛出全局异常，接口仍返回 200，并通过 `message` 和 `result` 区分成功与失败的文件。

场景 A：全部成功

```
{
  "success": true,
  "code": 200,
  "message": "本次提交上传2个文件，失败0个文件",
  "result": {
    "message": "本次提交上传2个文件，失败0个文件",
    "files": [
      {
        "id": "uuid_1",
        "fullDisName": "unique_name_report.pdf",
        "fileSize": 1.5,
        "ext": "pdf",
        "status": "0"
      },
      {
        "id": "uuid_2",
        "fullDisName": "unique_name_manual.docx",
        "fileSize": 2.3,
        "ext": "docx",
        "status": "0"
      }
    ]
  },
  "e": null
}
```

场景 B：部分失败

```
{
  "success": true,
  "code": 200,
  "message": "本次提交上传2个文件，失败1个文件：report.pdf",
  "result": {
    "message": "本次提交上传2个文件，失败1个文件：report.pdf",
    "files": [
      {
        "id": "uuid_2",
        "fullDisName": "unique_name_manual.docx",
        "fileSize": 2.3,
        "ext": "docx",
        "status": "0"
      }
    ]
  },
  "e": null
}
```

###### **错误响应 (500)**

当发生未捕获的系统异常（如数据库连接失败、权限校验严重错误等）时返回。

```
{
  "success": false,
  "code": 500,
  "message": "系统内部错误",
  "result": null,
  "e": {
    "e": "BusinessException",
    "msg": "具体错误信息",
    "cause": null
  }
}
```

### 2.3. 查询-资产-状态接口

**描述**: 知识库-根据文件ID批量查询文件当前处理状态
**路径**: `/kb/openApi/testAsse/status`
**方法**: `POST`
**Content-Type**: `application/json`

#### 2.3.1 接口说明

该接口用于根据上传接口返回的文件 ID 列表，批量查询每个文件的最新处理状态。

- 若文件存在且能获取到状态，返回对应的业务状态码。
- 若文件不存在或查询出现异常，该文件的状态码返回 `-1`，并在 `errorMsg` 中记录具体原因。

**注意**：

- 状态码定义严格遵循下方表格，不包含中文名称或进度百分比等冗余字段。
- 即使部分文件查询失败（返回 -1），只要整体服务正常，接口仍返回 `200`。

#### 2.3.2 接口并发限制

 单次请求，fileIds控制在30个以内，10QPS。

#### 2.3.3 请求参数

| 参数名    | 类型 | 必填 | 说明                       | 示例值                 |
| :-------- | :--- | :--- | :------------------------- | :--------------------- |
| `fileIds` | List | 是   | 需要查询状态的文件 ID 列表 | `["uuid_1", "uuid_2"]` |

```
{
  "fileIds": ["uuid_1", "uuid_2", "invalid_id"]
}
```

#### 2.3.4 状态值定义

后端返回的 `status` 字段为整数代码，对应以下业务含义：

| 状态值 (Code) | 说明                 |
| :------------ | :------------------- |
| **1**         | 上传失败             |
| **3**         | 待转换               |
| **6**         | 转换中               |
| **9**         | 转换失败             |
| **12**        | 待解析               |
| **15**        | 解析中               |
| **18**        | 解析失败             |
| **22**        | 处理成功             |
| **-1**        | 文件不存在或查询异常 |

#### 2.3.5 请求示例 (CURL)

```
curl -X POST "http://localhost:8080/kb/file/status" \
-H "Content-Type: application/json" \
-d '{
  "fileIds": ["uuid_1", "uuid_2"]
}'
```

#### 2.3.6 响应结果

###### **成功响应 (200 OK)**

返回包含每个文件 ID、状态码及可选错误信息的列表。

```
{
  "success": true,
  "code": 200,
  "message": "查询成功",
  "result": {
    "files": [
      {
        "fileId": "uuid_1",
        "status": 22,
        "errorMsg": null
      },
      {
        "id": "uuid_2",
        "status": 15,
        "errorMsg": null
      },
      {
        "fileId": "invalid_id",
        "status": -1,
        "errorMsg": "File not found in database"
      }
    ]
  },
  "e": null
}
```

###### **错误响应 (500)**

当发生未捕获的系统异常时返回。

```
{
  "success": false,
  "code": 500,
  "message": "系统内部错误",
  "result": null,
  "e": {
    "e": "BusinessException",
    "msg": "数据库连接超时",
    "cause": null,
    "stackTrace": "com.xxx.service.KbFileService.getStatus(KbFileService.java:xx)"
  }
}
```

### 2.4. 更新-资产-接口

**描述**: 知识库-通过【单个】文件ID替换并更新文件内容
**路径**: `/kb/openApi/testAsse/updateFileByFileId`
**方法**: `POST`
**Content-Type**: `application/json`

#### 2.4.1 接口说明

该接口用于根据指定的文件 ID，上传新文件以替换原有的资产文件。执行流程如下：

1. **校验权限**：检查当前用户是否有权操作原文件所在的知识库。
2. **逻辑删除旧文件**：将原文件状态标记为删除，释放资源引用。
3. **上传新文件**：将新上传的文件存入存储系统，并生成新的文件记录。
4. **触发解析**：调用后端解析服务（Py-RAG）对新文件进行深度文档解析或常规处理。

**注意**：

- 此接口为**单文件**更新操作，不支持批量更新。
- 若上传或解析过程中发生异常，接口仍会返回成功状态码，但会在 `result` 中详细记录失败原因。
- 更新成功后，原文件的 ID 保持不变，但底层存储和解析数据已更新为新文件。

#### 2.4.2 接口并发限制

- 单次请求仅支持 **1个** 文件。
- 限流策略：**5 QPS** (因涉及文件IO及解析任务提交)。

#### 2.4.3 请求参数

| 参数名   | 类型   | 必填 | 说明                | 示例值     |
| :------- | :----- | :--- | :------------------ | :--------- |
| `fileId` | String | 是   | 待更新的原始文件 ID | `"uuid_1"` |

#### 2.4.5 请求示例 (CURL)

```
curl -X POST "http://localhost:8080/kb/openApi/testAsse/updateFile" \
-H "Authorization: Bearer <your_token>" \
-F "file=@/path/to/new_version.pdf" \
-F "fileId=uuid_old_file_id" \
-F "deepdoc=true"
```

#### 2.4.6 响应结果

###### **成功响应 (200 OK)**

无论内部解析是否成功，只要 HTTP 请求正常处理完毕，均返回 200。`result` 字段包含格式化后的字符串，告知用户具体文件名、操作结果及可能的原因。

```
{
  "success": true,
  "code": 200,
  "message": null,
  "result": "文件：new_version.pdf，保存文件 成功，原因：",
  "e": null
}
```

**若解析失败，返回示例：**

```
{
  "success": true,
  "code": 200,
  "message": null,
  "result": "文件：new_version.pdf，保存文件 失败，原因：解析引擎连接超时",
  "e": null
}
```

###### **错误响应 (500 / BusinessException)**

当发生严重的前置校验错误或未捕获的系统异常时返回。

```
{
  "success": false,
  "code": 500,
  "message": "文件不在当前知识库中",
  "result": null,
  "e": {
    "e": "BusinessException",
    "msg": "文件不在当前知识库中",
    "cause": null,
    "stackTrace": "com.xxx.service.KbFileService.updateFileByFileId(KbFileService.java:xx)"
  }
}
```

### 2.4 检索-向量接口

**描述**: 基于知识库ID和查询提示词，执行向量检索并返回相关文本块内容。支持稠密、稀疏及混合检索模式，并可启用重排序优化结果相关性。
**路径**: `/kb/openApi/testAsse/`search
**方法**: `POST`
**Content-Type**: `application/json`

#### 2.4.1 接口说明

- 根据提供的 `kbIds`（知识库ID列表）和 `prompt`（查询语句），在指定知识库中检索最相关的文档片段。
- 支持三种检索模式：`dense`（稠密向量检索）、`sparse`（稀疏关键词检索）、`hybrid`（混合检索）。
- 支持通过 `rerank` 参数启用 BGE-Reranker 对初步检索结果进行重排序，以提高最终结果的准确性。
- 返回结果包含匹配内容的 HTML 格式文本、文件元数据、坐标信息（box）以及相似度分数（score）。

#### 2.4.2 接口并发限制

单次请求，`kbIds` 建议控制在合理范围内（参考类似接口通常限制为5个以内），整体 QPS 限制为 5QPS。

#### 2.4.3 请求参数

| 参数名         | 类型         | 必填 | 说明                                                         | 示例值                                 |
| :------------- | :----------- | :--- | :----------------------------------------------------------- | :------------------------------------- |
| `kbIds`        | List<String> | 是   | 需要检索的知识库 ID 列表                                     | `["c4eb1c15b8544043bd8c8913de5e1910"]` |
| `prompt`       | String       | 是   | 用户输入的查询提示词/问题                                    | `"对于自定义指令v-loading"`            |
| `mode`         | String       | 否   | 检索模式：`dense`（稠密）、`sparse`（稀疏）、`hybrid`（混合）。默认为 `dense` |                                        |
| `dense_weight` | Number       | 否   | 稠密检索权重（0.0~1.0）。若使用 hybrid 模式，稀疏权重 = 1 - dense_weight。默认值通常为 0.7 或 0.5 | `0.7`                                  |
| `top_k`        | Integer      | 否   | 最终返回的文本块条数                                         | `5`                                    |
| `distance`     | Number       | 否   | 稠密检索距离阈值（仅 dense/hybrid 生效）。低于此分数的结果将被过滤 | `0.5`                                  |
| `rerank`       | Boolean      | 否   | 是否启用 BGE-Reranker 重排序。开启后会对 top_k 范围内的结果进行二次排序 | `true`                                 |

```
{
  "kbIds": [
    "c4eb1c15b8544043bd8c8913de5e1910"
  ],
  "prompt": "对于自定义指令v-loading",
  "mode": "hybrid",
  "dense_weight": 0.7,
  "top_k": 5,
  "distance": 0.5,
  "rerank": true
}
```

#### 2.4.4 响应结果结构定义

返回的 `result` 是一个对象数组，每个对象代表一个检索到的文本块（Chunk）。

| 字段名                   | 类型      | 说明                                     |
| :----------------------- | :-------- | :--------------------------------------- |
| `id`                     | String    | 文本块的唯一标识符（可能为空）           |
| `title`                  | String    | 所属文件的标题或名称                     |
| `content`                | String    | 检索到的核心内容，通常为 HTML 格式字符串 |
| `score`                  | Number    | 相关性得分，越高越相关                   |
| `fileId`                 | String    | 所属文件的 ID                            |
| `memorylist`             | String    | 关联的知识库 ID                          |
| `box`                    | Object    | 内容在原文件中的位置坐标信息             |
| `box.pageNum`            | Number    | 页码                                     |
| `box.x`, `box.y`         | Number    | 左上角坐标                               |
| `box.w`, `box.h`         | Number    | 宽高                                     |
| `createdAt`, `updatedAt` | Timestamp | 创建/更新时间（可能为空）                |

#### 2.4.5 请求示例 (CURL)

```
curl -X POST "http://localhost:8080/kb/retrieve" \
-H "Content-Type: application/json" \
-d '{
  "kbIds": ["c4eb1c15b8544043bd8c8913de5e1910"],
  "prompt": "对于自定义指令v-loading",
  "mode": "hybrid",
  "dense_weight": 0.7,
  "top_k": 5,
  "distance": 0.5,
  "rerank": true
}'
```

#### 2.4.6 响应结果

###### **成功响应 (200 OK)**

返回检索到的文本块列表，按相关性得分排序。

```
{
  "success": true,
  "message": null,
  "code": 200,
  "timestamp": 1780290713240,
  "result": [
    {
      "createdAt": null,
      "updatedAt": null,
      "id": null,
      "token": null,
      "apiUsageId": null,
      "requestId": null,
      "role": null,
      "type": null,
      "title": "loading.md",
      "value": null,
      "box": {
        "pageNum": 5,
        "x": 56.8,
        "y": 703.68,
        "w": 480.05,
        "h": 79.62
      },
      "sortIdx": null,
      "score": 0.7057626743808385,
      "fileId": "dbfe5d18e2274560add998c5fc2fe376",
      "content": "<table>\n<thead>\n<tr>\n<th>参数</th>\n<th>说明</th>\n<th>类型</th>\n<th>可选值</th>\n<th>默认值</th>\n</tr>\n</thead>\n<tbody>\n<tr>\n<td>target</td>\n<td>Loading 需要覆盖的 DOM 节点。可传入一个 DOM 对象或字符串；若传入字符串，则会将其作为参数传入 <code>document.querySelector</code>以获取到对应 DOM 节点</td>\n<td>object/string</td>\n<td>—</td>\n<td>document.body</td>\n</tr>\n<tr>\n<td>body</td>\n<td>同 <code>v-loading</code> 指令中的 <code>body</code> 修饰符</td>\n<td>boolean</td>\n<td>—</td>\n<td>false</td>\n</tr>\n<tr>\n<td>fullscreen</td>\n<td>同 <code>v-loading</code> 指令中的 <code>fullscreen</code> 修饰符</td>\n<td>boolean</td>\n<td>—</td>\n<td>true</td>\n</tr>\n<tr>\n<td>lock</td>\n<td>同 <code>v-loading</code> 指令中的 <code>lock</code> 修饰符</td>\n<td>boolean</td>\n<td>—</td>\n<td>false</td>\n</tr>\n<tr>\n<td>text</td>\n<td>显示在加载图标下方的加载文案</td>\n<td>string</td>\n<td>—</td>\n<td>—</td>\n</tr>\n<tr>\n<td>gifImg</td>\n<td>自定义loading样式(gif文件路径设置，用于IE9浏览器)，使用方式增加 bfe-loading-gifImg(参考bfe-loading-text使用方式)</td>\n<td>string</td>\n<td>—</td>\n<td>—</td>\n</tr>\n<tr>\n<td>svgName</td>\n<td>自定义loading样式(svg文件路径设置) ，使用方式增加 bfe-loading-svgName(参考bfe-loading-text使用方式)</td>\n<td>string</td>\n<td>—</td>\n<td>—</td>\n</tr>\n<tr>\n<td>customClass</td>\n<td>Loading 的自定义类名</td>\n<td>string</td>\n<td>—</td>\n<td>—</td>\n</tr>\n<tr>\n<td>style-config</td>\n<td>自定义样式的属性内容</td>\n<td>Object</td><td>—</td>\n<td>null</td>\n</tr>\n</tbody>\n</table><table>\n<thead>\n<tr>\n<th>参数名</th>\n<th>数据类型</th>\n<th>默认值</th>\n<th>是否必传</th>\n<th>说明</th>\n</tr>\n</thead>\n<tbody>\n<tr>\n<td>circularHeight</td>\n<td>String</td>\n<td>'42px'</td>\n<td>否</td>\n<td>加载图标的高度</td>\n</tr>\n<tr>\n<td>circularWidth</td>\n<td>String</td>\n<td>'42px'</td>\n<td>否</td>\n<td>加载图标的宽度</td>\n</tr>\n<tr>\n<td>textFontSize</td>\n<td>String</td>\n<td>'14px'</td>\n<td>否</td>\n<td>加载图标下方文字的大小</td>\n</tr>\n<tr>\n<td>textColor</td>\n<td>String</td>\n<td>'#d21f3e'</td>\n<td>否</td>\n<td>加载图标下方文字的颜色</td>\n</tr>\n</tbody>\n</table>",
      "memorylist": "c4eb1c15b8544043bd8c8913de5e1910",
      "fileList": null,
      "pageNum": null,
      "xbox": 0.0,
      "hbox": 0.0
    }
  ],
  "e": null
}
```

###### **错误响应 (4xx/5xx)**

当发生未捕获的系统异常或参数校验失败时返回。

```
{
  "success": false,
  "message": "Invalid kbId format",
  "code": 400,
  "timestamp": 1780290713240,
  "result": null,
  "e": {
    "errorCode": "INVALID_PARAM",
    "errorMsg": "The provided kbId does not exist."
  }
}
```

### 2.5 资产-批量-删除接口

- **接口路径**：/kb/openApi/testAsse/deleteFiles

- **请求方式**：`POST`
- **Content-Type**：`application/json`

------

#### 2.5.1. 接口说明 

#### 2.5.2 接口并发限制

单次请求，20个资产以内，10QPS

#### 2.5.1 请求参数

| 参数名         | 类型         | 必填 | 描述                            | 示例值                     |
| :------------- | :----------- | :--- | :------------------------------ | :------------------------- |
| `kbId`         | String       | 是   | 知识库ID (继承自父类 `KbsFile`) | `"kb_123456"`              |
| `kbfileIdList` | List<String> | 是   | 待删除的文件ID列表              | `["file_001", "file_002"]` |

> **注意**：虽然 DTO 中定义了 `ids` 和 `attachments`，但在 `deleteFiles` 方法的具体实现中，仅使用了 `kbId` 和 `kbfileIdList`。建议前端传递时主要关注这两个字段。

#### 2.5.2 请求示例

```
{
  "kbId": "kb_8a7f9d2e1c3b4a5d",
  "kbfileIdList": [
    "file_a1b2c3d4e5f6",
    "file_g7h8i9j0k1l2"
  ]
}
```

#### 2.5.3. 响应结果 (Response)

返回类型为 `JsonResult<String>`，通用结构如下：

| 参数名    | 类型    | 描述                                        |
| :-------- | :------ | :------------------------------------------ |
| `success` | Boolean | 操作是否成功                                |
| `code`    | Integer | 状态码 (200: 成功, 其他: 失败)              |
| `message` | String  | 提示信息                                    |
| `result`  | String  | 具体业务结果字符串                          |
| `e`       | Object  | 错误详情对象 (仅在失败且包含异常堆栈时返回) |

场景 A：全部删除成功

当所有传入的 `kbfileIdList` 中的文件都成功被标记为删除时。

```
{
  "success": true,
  "code": 200,
  "message": null,
  "result": "全部删除成功"
}
```

场景 B：部分删除成功

如果列表中有些文件存在但删除失败（或不在库中），则返回成功状态，但 message 提示失败数量。

```
{
  "success": true,
  "code": 200,
  "message": null,
  "result": "1个文件删除失败，请刷新文件列表重试"
}
```

场景 C：全部删除失败 / 未选择文件

如果 `kbfileIdList` 为空，或者所有文件都无法删除。

```
{
  "success": false,
  "code": 500,
  "message": "全部删除失败，请刷新文件列表重试",
  "result": null,
  "e": {
    "e": "BusinessException",
    "msg": "全部删除失败，请刷新文件列表重试",
    "stackTrace": "com.bocsoft.imcs.core.web... at ..."
  }
}
```

场景 D：业务校验失败 (如权限不足、文件不存在)

抛出 `BusinessException` 时，通常由全局异常处理器捕获并返回标准错误格式。

```
{
  "success": false,
  "code": 500,
  "message": "文件不在当前知识库中",
  "result": null,
  "e": {
    "e": "BusinessException",
    "msg": "文件不在当前知识库中"
  }
}
```
