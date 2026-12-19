"""Automated 5-scenario evaluation & hallucination check for the Andaaz Se Recipe Agent."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

AGENT_ROOT = Path(__file__).resolve().parents[1]
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from src.agent import run_recipe_agent  # noqa: E402
from src.tools import validate_recipe  # noqa: E402

_INVENTED_NUMBER_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:g|gm|grams|kg|ml|l|cup|cups|tbsp|tsp|teaspoon|tablespoon|min|mins|minutes)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EvalScenario:
    recipe_id: str
    description: str
    expected_ingredients: tuple[str, ...]
    expected_timestamps: tuple[str, ...]
    vague_ingredients: tuple[str, ...]


SCENARIOS: tuple[EvalScenario, ...] = (
    EvalScenario(
        recipe_id="EVAL_HINDI",
        description="Hindi cooking instructions (Jeera Aloo)",
        expected_ingredients=("tel", "jeera", "aloo", "haldi", "mirch"),
        expected_timestamps=("00:00", "00:05", "00:10"),
        vague_ingredients=(),
    ),
    EvalScenario(
        recipe_id="EVAL_HINGLISH",
        description="Hinglish code-switched instructions (Adrak Masala Chai)",
        expected_ingredients=("water", "ginger", "milk", "sugar"),
        expected_timestamps=("00:00", "00:05", "00:10"),
        vague_ingredients=("ginger",),
    ),
    EvalScenario(
        recipe_id="EVAL_VAGUE",
        description="Vague quantities ('thoda sa', 'swad anusar', 'andaaz se')",
        expected_ingredients=("ghee", "namak", "jeera"),
        expected_timestamps=("00:00", "00:05"),
        vague_ingredients=("ghee", "namak", "jeera"),
    ),
    EvalScenario(
        recipe_id="EVAL_PAUSES",
        description="Pauses and repeated explanations",
        expected_ingredients=("tel", "pyaaz", "aloo"),
        expected_timestamps=("00:00", "00:12", "00:25"),
        vague_ingredients=("tel", "pyaaz"),
    ),
    EvalScenario(
        recipe_id="EVAL_VISUAL",
        description="Visual-only cues clarifying spoken steps",
        expected_ingredients=("pyaaz", "tamatar", "paneer", "dhaniya"),
        expected_timestamps=("00:00", "00:05"),
        vague_ingredients=("paneer", "dhaniya"),
    ),
)


def evaluate_scenario(scenario: EvalScenario) -> dict[str, Any]:
    """Run one scenario and score schema validity, ingredients, timestamps, and hallucination guard."""
    result = run_recipe_agent(scenario.recipe_id, provider="mock")
    recipe = result["recipe"]

    schema_ok = bool(validate_recipe(recipe)["valid"])

    extracted_names = {ing["name"].lower(): ing for ing in recipe["ingredients"]}
    matched_ingredients = [
        name for name in scenario.expected_ingredients if name in extracted_names
    ]
    ingredient_accuracy = len(matched_ingredients) / len(scenario.expected_ingredients)

    step_timestamps = [step.get("timestamp") for step in recipe["steps"]]
    matched_timestamps = [
        ts for ts in scenario.expected_timestamps if ts in step_timestamps
    ]
    timestamp_accuracy = len(matched_timestamps) / len(scenario.expected_timestamps)
    visual_cues_present = all(bool(step.get("visual_cue")) for step in recipe["steps"])

    hallucinations: list[str] = []
    for vague_name in scenario.vague_ingredients:
        ing = extracted_names.get(vague_name)
        if not ing:
            continue
        qty = ing.get("quantity") or ""
        if _INVENTED_NUMBER_RE.search(qty):
            hallucinations.append(
                f"Invented exact quantity '{qty}' for vague ingredient '{vague_name}'"
            )

    passed = (
        schema_ok
        and ingredient_accuracy == 1.0
        and timestamp_accuracy == 1.0
        and visual_cues_present
        and len(hallucinations) == 0
    )

    return {
        "recipeId": scenario.recipe_id,
        "description": scenario.description,
        "passed": passed,
        "schemaValid": schema_ok,
        "ingredientAccuracy": round(ingredient_accuracy, 2),
        "timestampAccuracy": round(timestamp_accuracy, 2),
        "visualCuesPresent": visual_cues_present,
        "hallucinations": hallucinations,
        "uncertainCount": len(recipe.get("uncertain_details", [])),
    }


def main() -> int:
    os.environ["ANDAAZ_SE_USE_LOCAL"] = "true"
    reports = [evaluate_scenario(scenario) for scenario in SCENARIOS]
    passed_count = sum(1 for r in reports if r["passed"])

    summary = {
        "totalScenarios": len(reports),
        "passedScenarios": passed_count,
        "allPassed": passed_count == len(reports),
        "results": reports,
    }
    print(json.dumps(summary, indent=2))
    return 0 if summary["allPassed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
