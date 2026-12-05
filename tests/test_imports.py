import importlib

import pytest


CRITICAL_MODULES = [
    "ecommerce_intelligence.azure.validation",
    "ecommerce_intelligence.azure.ingestion",
    "ecommerce_intelligence.azure.storage",
    "ecommerce_intelligence.azure.connection",
    "ecommerce_intelligence.azure.datafactory",
    "ecommerce_intelligence.databricks.ingestion",
    "ecommerce_intelligence.databricks.merge_raw",
    "ecommerce_intelligence.databricks.upload",
    "ecommerce_intelligence.databricks.load_raw",
    "ecommerce_intelligence.load.load_raw",
    "ecommerce_intelligence.load.load_upsert",
    "ecommerce_intelligence.ai.business_brief",
    "ecommerce_intelligence.ai.business_context",
    "ecommerce_intelligence.ai.schemas",
    "ecommerce_intelligence.ai.llm.factory",
    "ecommerce_intelligence.ai.llm.ollama",
]


@pytest.mark.parametrize("module_name", CRITICAL_MODULES)
def test_critical_module_import(module_name):
    importlib.import_module(module_name)
