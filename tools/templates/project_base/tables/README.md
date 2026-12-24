# 表格区（tables）

本目录用于存放策划数值配表，支持 **`.xlsx`**（Excel）和 **`.csv`**（UTF-8）两种格式。

## 使用流程
1. 在本目录新增或编辑 `.xlsx` / `.csv` 表格（第一行为英文字段名，从第二行起为数据）。
2. 在 **PY作图小助手** 中点击 **「解析配表」**（或直接执行「一键发布」时自动解析）。
3. 解析结果会自动生成到 **代码区 (`src/data/`)**，Python 代码中可直接读取：
   ```python
   from data import load_table, get_row
   items = load_table("example_items")
   ```
