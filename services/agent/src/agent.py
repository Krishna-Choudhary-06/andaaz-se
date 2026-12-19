"""Single Strands Recipe Agent entrypoint with Bedrock and local/mock modes."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from .prompts import RECIPE_AGENT_SYSTEM_PROMPT
from .tools import (
    align_timestamps,
    extract_ingredients,
    generate_recipe,
    get_transcript,
    get_visual_observations,
    validate_recipe,
    validate_recipe_id,
)
from .validators import save_validated_recipe

DEFAULT_BEDROCK_AGENT_MODEL = "us.amazon.nova-lite-v1:0"


def _synthesize_local_mock_recipe(recipe_id: str) -> dict[str, Any]:
    """Run the 6-tool pipeline deterministically for local/offline verification."""
    transcript = get_transcript(recipe_id)
    observations = get_visual_observations(recipe_id)
    aligned = align_timestamps(transcript, observations)
    ingredients = extract_ingredients(aligned)

    steps: list[dict[str, Any]] = []
    uncertain_details: list[str] = []

    for idx, entry in enumerate(aligned, start=1):
        speech = entry["speech"]
        visual_state = entry["visual_state"]
        visual_action = entry["visual_action"]
        visual_cue = "; ".join(part for part in (visual_action, visual_state) if part) or None

        lowered = speech.lower()
        is_vague = any(
            phrase in lowered
            for phrase in (
                "thoda sa",
                "swaad anusar",
                "swad anusar",
                "andaaz se",
                "jab color badal jaye",
                "mutthi bhar",
                "halka sa",
            )
        )
        if is_vague:
            uncertain_details.append(
                f"Step {idx} ({entry['timestamp']}): '{speech}' has an unmeasured quantity or visual-only timing."
            )

        steps.append(
            {
                "step": idx,
                "instruction": speech,
                "timestamp": entry["timestamp"],
                "visual_cue": visual_cue,
                "confidence": "low" if is_vague else "medium",
            }
        )

    for ing in ingredients:
        if ing.get("quantity") is None or ing.get("confidence") == "low":
            uncertain_details.append(
                f"Ingredient '{ing['name']}': exact quantity not specified (observed: {ing.get('quantity') or 'visual only'})."
            )

    title = str(transcript.get("title") or f"Recipe {recipe_id}")
    candidate = generate_recipe(title, ingredients, steps, uncertain_details)
    validation = validate_recipe(candidate)
    if not validation["valid"]:
        raise ValueError(f"Generated recipe failed validation: {validation['errors']}")
    return validation["recipe"]


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    loaded = json.loads(text)
    if not isinstance(loaded, dict):
        raise ValueError("Agent response must be a JSON object.")
    return loaded


def create_strands_agent(model_id: str | None = None) -> Any:
    """Create the single Strands Agent wired to Amazon Bedrock and the 6 recipe tools."""
    from strands import Agent
    from strands.models import BedrockModel

    resolved_model = (
        model_id or os.getenv("BEDROCK_AGENT_MODEL_ID", DEFAULT_BEDROCK_AGENT_MODEL)
    ).strip()
    model = BedrockModel(model_id=resolved_model)
    return Agent(
        model=model,
        system_prompt=RECIPE_AGENT_SYSTEM_PROMPT,
        tools=[
            get_transcript,
            get_visual_observations,
            align_timestamps,
            extract_ingredients,
            generate_recipe,
            validate_recipe,
        ],
    )


def run_recipe_agent(
    recipe_id: str,
    *,
    provider: str | None = None,
    bucket: str | None = None,
    table_name: str | None = None,
    local_output_dir: str | Path | None = None,
    s3_client: Any | None = None,
    dynamodb_resource: Any | None = None,
) -> dict[str, Any]:
    """Run the recipe agent, validate output against Recipe schema, and persist it."""
    safe_id = validate_recipe_id(recipe_id)
    selected_provider = (
        provider if provider is not None else os.getenv("AGENT_PROVIDER", "bedrock")
    ).strip().lower()

    if selected_provider in {"mock", "local", "dry-run", "dry_run"}:
        recipe_payload = _synthesize_local_mock_recipe(safe_id)
    elif selected_provider == "bedrock":
        agent = create_strands_agent()
        raw_response = agent(
            f"Generate and validate the structured JSON recipe for recipe_id='{safe_id}'. "
            "Return ONLY the final validated JSON object."
        )
        recipe_payload = _extract_json_object(str(raw_response))
    else:
        raise ValueError(f"Unsupported AGENT_PROVIDER: '{selected_provider}'.")

    return save_validated_recipe(
        safe_id,
        recipe_payload,
        bucket=bucket,
        table_name=table_name,
        local_output_dir=local_output_dir,
        s3_client=s3_client,
        dynamodb_resource=dynamodb_resource,
    )


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the Andaaz Se Strands Recipe Agent on a recipe ID."
    )
    parser.add_argument("recipe_id", help="Recipe ID (e.g. R001)")
    parser.add_argument(
        "--local",
        action="store_true",
        help="Use local sample files and mock/deterministic agent synthesis without AWS calls",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional local directory to write validated {recipe_id}.json",
    )
    args = parser.parse_args()

    if args.local:
        os.environ["ANDAAZ_SE_USE_LOCAL"] = "true"
        provider = "mock"
    else:
        provider = None

    saved = run_recipe_agent(
        args.recipe_id,
        provider=provider,
        bucket=None if args.local else os.getenv("UPLOADS_BUCKET"),
        table_name=None if args.local else os.getenv("TABLE_NAME"),
        local_output_dir=args.output_dir,
    )
    print(json.dumps(saved, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
