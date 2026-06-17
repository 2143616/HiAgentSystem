#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from typing import Any

from langchain_core.tools import tool
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import result


# 解析 Excel
# 自动按工作表拆分、表头做 key、单元格做 value
# 统一封装成项目标准格式的结构化字典列表
# 是 Excel 导入→Milvus 入库链路的源头解析函数。
def parse_excel_workbook(workbook: Any, source_file: str = "") -> list[dict[str, Any]]:
    #遍历所有工作表
    records: list[dict[str, Any]] = []
    for sheet_name in workbook.sheetnames:
        worksheet = workbook[sheet_name]
        rows = list(worksheet.iter_rows(values_only=True))
        if not rows:
            continue
        #提取表头（第一行作为字段名）
        headers = [str(cell).strip() if cell is not None else f"column_{idx + 1}" for idx, cell in enumerate(rows[0])]
        #从第二行开始遍历数据行
        for row_index, row in enumerate(rows[1:], start=2):
            if all(cell is None or str(cell).strip() == "" for cell in row):
                continue
            row_data = {}
            #表头 + 行数据拼装 data 字典
            for col_index, header in enumerate(headers):
                value = row[col_index] if col_index < len(row) else None
                row_data[header] = value
            #包装成项目统一 record 结构
            records.append(
                {
                    "source_file": source_file,
                    "sheet_name": sheet_name,
                    "row_index": row_index,
                    "data": row_data,
                }
            )
    return records


def parse_xlsx_file(file_path: str) -> list[dict[str, Any]]:
    workbook = load_workbook(file_path)
    return parse_excel_workbook(workbook=workbook, source_file=file_path)


@tool("parse_xlsx_file")
def parse_xlsx_file_tool(file_path: str) -> list[dict[str, Any]]:
    """Parse xlsx file and return row records."""
    return parse_xlsx_file(file_path=file_path)

if __name__ == '__main__':

    result = parse_xlsx_file("/media/hyl/DataDisk/pycharm_workspace/TestAgentSystem/HiAgentSystem/files/xlsx/test.xlsx")
    print(result)
