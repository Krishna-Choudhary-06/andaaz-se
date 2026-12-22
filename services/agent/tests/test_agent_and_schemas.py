"""Tests for Pydantic recipe schemas, 6 Strands tools, gated persistence, and agent execution."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

AGENT_ROOT = Path(__file__).resolve().parents[1]
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from src.agent import run_recipe_agent  # noqa: E402
from src.schemas import Ingredient, Recipe, RecipeStep  # noqa: E402
from src.tools import (  # noqa: E402
    align_timestamps,
    extract_ingredients,
    generate_recipe,
    get_transcript,
    get_visual_observations,
    resolve_safe_local_file,
    validate_recipe,
)
from src.validators import save_validated_recipe  # noqa: E402


def test_pydantic_recipe_schema_valid_and_invalid() -> None:
    valid = Recipe(
        title="Jeera Aloo",
        ingredients=[Ingredient(name="jeera", quantity="thoda sa", confidence="low")],
        steps=[
            RecipeStep(
                step=1,
                instruction="Kadhai mein thoda sa jeera daalein.",
                timestamp="00:05",
                visual_cue="jeera crackling in oil",
                confidence="low",
            )
        ],
        uncertain_details=["Exact quantity of jeera ('thoda sa') not stated."],
    )
    assert valid.title == "Jeera Aloo"

    invalid_result = validate_recipe({"title": "", "ingredients": [], "steps": []})
    assert invalid_result["valid"] is False
    assert len(invalid_result["errors"]) >= 1


def test_path_traversal_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="escapes allowed directory"):
        resolve_safe_local_file(tmp_path, "../outside.json")


def test_local_tools_end_to_end_with_sample_data(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANDAAZ_SE_USE_LOCAL", "true")
    transcript = get_transcript("R001")
    observations = get_visual_observations("R001")
    aligned = align_timestamps(transcript, observations)
    assert len(aligned) == 4
    assert aligned[2]["timestamp"] == "00:10"
    assert "carrots" in aligned[2]["visual_objects"]

    ingredients = extract_ingredients(aligned)
    names = {item["name"] for item in ingredients}
    assert {"ghee", "carrots", "milk", "sugar"}.issubset(names)

    draft = generate_recipe(
        title=transcript["title"],
        ingredients=ingredients,
        steps=[
            {
                "step": 1,
                "instruction": aligned[0]["speech"],
                "timestamp": aligned[0]["timestamp"],
                "visual_cue": aligned[0]["visual_state"],
                "confidence": "low",
            }
        ],
        uncertain_details=["Exact quantity of ghee ('thoda sa') not specified."],
    )
    assert validate_recipe(draft)["valid"] is True


def test_save_validated_recipe_gates_invalid_and_writes_aws(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Recipe failed schema validation"):
        save_validated_recipe("R001", {"title": "Broken"})

    mock_s3 = MagicMock()
    mock_table = MagicMock()
    mock_ddb = MagicMock()
    mock_ddb.Table.return_value = mock_table

    valid_recipe = {
        "title": "Gajar Halwa",
        "ingredients": [{"name": "carrots", "quantity": None, "confidence": "medium"}],
        "steps": [
            {
                "step": 1,
                "instruction": "Bhunein jab tak color badal jaye.",
                "timestamp": "00:05",
                "visual_cue": "carrots softening",
                "confidence": "low",
            }
        ],
        "uncertain_details": ["Exact weight of carrots not specified."],
    }

    saved = save_validated_recipe(
        "R001",
        valid_recipe,
        bucket="andaaz-se-uploads-123456789012",
        table_name="AndaazSeTable",
        local_output_dir=tmp_path,
        s3_client=mock_s3,
        dynamodb_resource=mock_ddb,
    )

    assert saved["s3Key"] == "recipes/R001.json"
    assert Path(saved["localPath"]).is_file()
    mock_s3.put_object.assert_called_once()
    assert mock_s3.put_object.call_args.kwargs["Key"] == "recipes/R001.json"

    mock_ddb.Table.assert_called_once_with("AndaazSeTable")
    ddb_item = mock_table.put_item.call_args.kwargs["Item"]
    assert ddb_item["PK"] == "RECIPE#R001"
    assert ddb_item["SK"] == "RESULT#V01"
    assert json.loads(ddb_item["recipeJson"])["title"] == "Gajar Halwa"


def test_run_recipe_agent_local_end_to_end(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ANDAAZ_SE_USE_LOCAL", "true")
    result = run_recipe_agent("R001", provider="mock", local_output_dir=tmp_path)
    assert result["recipeId"] == "R001"
    assert result["recipe"]["title"] == "Gajar Halwa (Homestyle)"
    assert len(result["recipe"]["steps"]) == 4
    assert len(result["recipe"]["uncertain_details"]) >= 1
    assert (tmp_path / "R001.json").is_file()


def test_run_recipe_agent_bedrock_falls_back_on_validation_exception(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import src.agent as agent_mod

    monkeypatch.setenv("ANDAAZ_SE_USE_LOCAL", "true")
    monkeypatch.setattr(
        agent_mod,
        "create_strands_agent",
        lambda: MagicMock(
            side_effect=ClientError(
                {"Error": {"Code": "ValidationException", "Message": "Operation not allowed"}},
                "Converse",
            )
        ),
    )

    result = run_recipe_agent("R001", provider="bedrock", local_output_dir=tmp_path)
    assert result["recipeId"] == "R001"
    assert any(
        "Bedrock LLM unavailable" in detail
        for detail in result["recipe"]["uncertain_details"]
    )


def test_normalize_recipe_dict_maps_visual_state_to_visual_cue() -> None:
    from src.agent import _normalize_recipe_dict

    normalized = _normalize_recipe_dict(
        {
            "title": "Paneer Chilli",
            "ingredients": [
                {"name": "paneer", "quantity": None, "confidence": "medium", "extra": "drop"}
            ],
            "steps": [
                {
                    "step": 1,
                    "instruction": "Fry paneer cubes.",
                    "timestamp": "00:05",
                    "visual_state": "paneer cubes frying in hot oil",
                    "confidence": "medium",
                }
            ],
            "uncertain_details": [],
            "extra_top": True,
        }
    )
    assert validate_recipe(normalized)["valid"] is True
    assert normalized["steps"][0]["visual_cue"] == "paneer cubes frying in hot oil"
    assert "visual_state" not in normalized["steps"][0]
