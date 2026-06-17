#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from src.tools.embedding_tools import embed_texts
from src.tools.retrieval_tools import retrieve_by_group


def match_transactions(transactions: list[str], config_group: str):
    all_results = []
    for transaction in transactions:
        vector = embed_texts(texts=[transaction])[0]
        result = retrieve_by_group(
            config_group=config_group,
            query_texts=[transaction],
            query_vectors=[vector],
        )[0]
        all_results.append(result)
    return all_results
