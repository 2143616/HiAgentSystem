#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from typing import Any

from src.tools.transaction_extract_tools import extract_transactions


def extract_transactions_from_records(records: list[dict[str, Any]]) -> list[str]:
    return extract_transactions(records=records)
