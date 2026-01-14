def tsv_content_to_cells(content: str):
    """
    把类似
    '需求编号\tCR01001\t优先级\t高\n功能描述\t...\n输入项\t...'
    转成 cells: List[List[str]]
    """
    cells = []
    for line in content.splitlines():
        # 去掉前后空白，空行跳过
        line = line.rstrip("\n")
        if not line.strip():
            continue
        cols = line.split("\t")
        # 也可以做一下 strip
        cols = [c.strip() for c in cols]
        cells.append(cols)
    return cells

from bs4 import BeautifulSoup

def html_table_to_cells(html: str):
    """
    把 <table><tr><td>...</td>...</tr>...</table>
    转成 cells: List[List[str]]
    """
    soup = BeautifulSoup(html, "html.parser")
    cells = []
    for tr in soup.find_all("tr"):
        row = []
        for td in tr.find_all(["td", "th"]):
            # 把单元格里的换行合并成一个空格
            text = td.get_text(separator=" ", strip=True)
            row.append(text)
        if row:
            cells.append(row)
    return cells

def record_to_cells(record: dict):
    content = (record.get("content") or "").strip()

    # 1. HTML 表格（minerU、部分解析器）
    if content.startswith("<table"):
        return html_table_to_cells(content)

    # 2. TSV / 纯文本表格（python-docx 提取出来的）
    if "\t" in content:
        return tsv_content_to_cells(content)

    # 3. 其它情况：暂时不处理，留给后续逻辑或 LLM
    return None
