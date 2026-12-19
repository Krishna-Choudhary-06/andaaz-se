"""Recipe validation gate and S3 / DynamoDB persistence helpers."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3

from ..tools.recipe_tools import resolve_safe_local_file, validate_recipe, validate_recipe_id


def recipe_s3_key(recipe_id: str) -> str:
    """Return the canonical S3 key recipes/{recipe_id}.json."""
    return f"recipes/{validate_recipe_id(recipe_id)}.json"


def summarize_confidence(recipe: dict[str, Any]) -> str:
    """Derive overall recipe confidence ('high' | 'medium' | 'low') from steps and uncertainties."""
    confidences = [
        item.get("confidence", "low")
        for item in (*recipe.get("ingredients", []), *recipe.get("steps", []))
    ]
    if "low" in confidences or recipe.get("uncertain_details"):
        return "low" if confidences.count("low") >= max(1, len(confidences) // 2) else "medium"
    if "medium" in confidences:
        return "medium"
    return "high"


def save_validated_recipe(
    recipe_id: str,
    recipe_json: dict[str, Any] | str,
    *,
    bucket: str | None = None,
    table_name: str | None = None,
    local_output_dir: str | Path | None = None,
    s3_client: Any | None = None,
    dynamodb_resource: Any | None = None,
) -> dict[str, Any]:
    """Validate ``recipe_json`` first; only then write to S3 + DynamoDB or local disk."""
    safe_id = validate_recipe_id(recipe_id)
    validation = validate_recipe(recipe_json)
    if not validation["valid"]:
        raise ValueError(f"Recipe failed schema validation: {validation['errors']}")

    validated_recipe: dict[str, Any] = validation["recipe"]
    serialized = json.dumps(validated_recipe, indent=2, ensure_ascii=False)
    overall_confidence = summarize_confidence(validated_recipe)
    target_key = recipe_s3_key(safe_id)

    result: dict[str, Any] = {
        "recipeId": safe_id,
        "s3Key": target_key,
        "confidence": overall_confidence,
        "recipe": validated_recipe,
    }

    if local_output_dir is not None:
        out_dir = Path(local_output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = resolve_safe_local_file(out_dir, f"{safe_id}.json")
        out_file.write_text(serialized + "\n", encoding="utf-8")
        result["localPath"] = str(out_file)

    if bucket:
        client = s3_client or boto3.client("s3")
        client.put_object(
            Bucket=bucket,
            Key=target_key,
            Body=serialized.encode("utf-8"),
            ContentType="application/json; charset=utf-8",
        )

    if table_name:
        resource = dynamodb_resource or boto3.resource("dynamodb")
        table = resource.Table(table_name)
        item = {
            "PK": f"RECIPE#{safe_id}",
            "SK": "RESULT#V01",
            "entityType": "RECIPE_RESULT",
            "recipeId": safe_id,
            "s3Key": target_key,
            "recipeJson": serialized,
            "confidence": overall_confidence,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }
        table.put_item(Item=item)
        result["ddbItem"] = item

    return result
