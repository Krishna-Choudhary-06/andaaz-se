"""AWS Lambda handler entrypoint for the Strands Recipe Agent."""

from __future__ import annotations

import os
from typing import Any

from .agent import run_recipe_agent


def recipe_agent_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Invoke the Strands Recipe Agent, validate output, and persist RESULT#V01."""
    recipe_id = event["recipeId"]
    bucket = event.get("bucket") or os.environ["UPLOADS_BUCKET"]
    table_name = event.get("tableName") or os.environ["TABLE_NAME"]

    saved = run_recipe_agent(
        recipe_id,
        bucket=bucket,
        table_name=table_name,
    )
    return {
        "recipeId": saved["recipeId"],
        "s3Key": saved["s3Key"],
        "confidence": saved["confidence"],
    }
