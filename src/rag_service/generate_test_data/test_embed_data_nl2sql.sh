#!/bin/bash
# python generate_nl2sql_testEmbedData.py --collection TestNL2SQL_1217 --limit 0 --output test_embed_data_nl2sql_TestNL2SQL_1217.json --table-type 基础信息表
python test_embed_data_nl2sql.py --input test_embed_data_nl2sql_TestNL2SQL_1217.json --output test_embed_data_nl2sql_similarity_TestNL2SQL_1217.json

# python generate_nl2sql_testEmbedData.py --collection TestNL2SQL_1218_split_by_metadata --limit 0 --output test_embed_data_nl2sql_TestNL2SQL_1218_split_by_metadata.json --table-type 基础信息表
python test_embed_data_nl2sql.py --input test_embed_data_nl2sql_TestNL2SQL_1218_split_by_metadata.json --output test_embed_data_nl2sql_similarity_TestNL2SQL_1218_split_by_metadata.json

