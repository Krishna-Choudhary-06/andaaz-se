"""Single Strands Recipe Agent entrypoint with Bedrock and local/mock modes."""

from __future__ import annotations

import argparse
import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)
DEFAULT_GEMINI_AGENT_MODEL = "gemini-3.5-flash-lite"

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

DEFAULT_BEDROCK_AGENT_MODEL = "global.anthropic.claude-haiku-4-5-20251001-v1:0"


def _synthesize_local_mock_recipe(recipe_id: str) -> dict[str, Any]:
    """Run the 6-tool pipeline deterministically for local/offline verification."""
    transcript = get_transcript(recipe_id)
    observations = get_visual_observations(recipe_id)
    aligned = align_timestamps(transcript, observations)
    ingredients = extract_ingredients(aligned)

    steps: list[dict[str, Any]] = []
    uncertain_details: list[str] = []
    if transcript.get("status") == "SKIPPED_SCP" or not (
        transcript.get("segments") or (transcript.get("results") or {}).get("audio_segments")
    ):
        uncertain_details.append(
            "Speech transcription unavailable; recipe steps were inferred from visual frames."
        )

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


def _post_gemini_generate(api_key: str, model_id: str, prompt: str) -> dict[str, Any]:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_id}:generateContent"
    )
    req = urllib.request.Request(
        url,
        data=json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "maxOutputTokens": 4096,
                    "responseMimeType": "application/json",
                },
            }
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _synthesize_with_gemini(recipe_id: str) -> dict[str, Any]:
    """Run the tool pipeline and synthesize a validated Recipe JSON via Google Gemini."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is required for Gemini agent synthesis.")
    raw_model = (os.getenv("GEMINI_MODEL_ID") or DEFAULT_GEMINI_AGENT_MODEL).strip()
    if raw_model.startswith("models/"):
        raw_model = raw_model[len("models/") :]
    model_id = raw_model or DEFAULT_GEMINI_AGENT_MODEL

    transcript = get_transcript(recipe_id)
    observations = get_visual_observations(recipe_id)
    aligned = align_timestamps(transcript, observations)
    candidate_ingredients = extract_ingredients(aligned)
    title_hint = str(transcript.get("title") or f"Recipe {recipe_id}")

    prompt = (
        f"{RECIPE_AGENT_SYSTEM_PROMPT}\n\n"
        "Return ONLY a valid JSON object matching this exact schema (no extra keys like visual_state):\n"
        '{"title": str, "ingredients": [{"name": str, "quantity": str|null, "confidence": "high"|"medium"|"low"}], '
        '"steps": [{"step": int, "instruction": str, "timestamp": str|null, "visual_cue": str|null, "confidence": "high"|"medium"|"low"}], '
        '"uncertain_details": [str]}\n\n'
        f"Recipe ID: {recipe_id}\n"
        f"Title hint: {title_hint}\n"
        f"Transcript metadata: {json.dumps({'status': transcript.get('status'), 'language': transcript.get('language')})}\n"
        f"Aligned timeline: {json.dumps(aligned, ensure_ascii=False)}\n"
        f"Candidate ingredients: {json.dumps(candidate_ingredients, ensure_ascii=False)}"
    )

    try:
        payload = _post_gemini_generate(api_key, model_id, prompt)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        logger.warning("Gemini agent HTTP %s for model '%s': %s", exc.code, model_id, body)
        if exc.code == 404 and model_id != DEFAULT_GEMINI_AGENT_MODEL:
            try:
                payload = _post_gemini_generate(api_key, DEFAULT_GEMINI_AGENT_MODEL, prompt)
            except (urllib.error.HTTPError, urllib.error.URLError) as fallback_exc:
                logger.warning(
                    "Gemini agent fallback model '%s' failed (%s); falling back to local mock synthesis.",
                    DEFAULT_GEMINI_AGENT_MODEL,
                    fallback_exc,
                )
                return _synthesize_local_mock_recipe(recipe_id)
        else:
            logger.warning(
                "Gemini agent unavailable (HTTP %s); falling back to local mock synthesis.",
                exc.code,
            )
            return _synthesize_local_mock_recipe(recipe_id)
    except urllib.error.URLError as exc:
        logger.warning(
            "Gemini agent network error (%s); falling back to local mock synthesis.",
            exc,
        )
        return _synthesize_local_mock_recipe(recipe_id)

    candidates = payload.get("candidates") or []
    raw_parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    raw_text = "".join(part.get("text", "") for part in raw_parts).strip()
    parsed = _extract_json_object(raw_text)
    return _normalize_recipe_dict(parsed)


def _normalize_confidence(value: Any) -> str:
    cleaned = str(value or "").strip().lower()
    return cleaned if cleaned in {"high", "medium", "low"} else "medium"


def _normalize_recipe_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Map common LLM field variations (e.g. step.visual_state) to strict Recipe schema keys."""
    ingredients: list[dict[str, Any]] = []
    for ing in raw.get("ingredients") or []:
        if not isinstance(ing, dict):
            continue
        name = str(ing.get("name") or "").strip()[:120]
        if not name:
            continue
        raw_qty = ing.get("quantity")
        qty = str(raw_qty).strip()[:120] if raw_qty is not None and str(raw_qty).strip() else None
        ingredients.append(
            {
                "name": name,
                "quantity": qty,
                "confidence": _normalize_confidence(ing.get("confidence")),
            }
        )
    if not ingredients:
        ingredients.append(
            {"name": "ingredients (see steps)", "quantity": None, "confidence": "low"}
        )

    steps: list[dict[str, Any]] = []
    for idx, step in enumerate(raw.get("steps") or [], start=1):
        if not isinstance(step, dict):
            continue
        cue = step.get("visual_cue") or step.get("visual_state")
        instruction = str(step.get("instruction") or "").strip()[:1000] or f"Step {idx}"
        raw_ts = step.get("timestamp")
        ts = str(raw_ts).strip()[:16] if raw_ts is not None and str(raw_ts).strip() else None
        steps.append(
            {
                "step": int(step.get("step") or idx),
                "instruction": instruction,
                "timestamp": ts,
                "visual_cue": str(cue).strip()[:300] if cue and str(cue).strip() else None,
                "confidence": _normalize_confidence(step.get("confidence")),
            }
        )
    if not steps:
        steps.append(
            {
                "step": 1,
                "instruction": "Review uploaded video frames.",
                "timestamp": "00:00",
                "visual_cue": None,
                "confidence": "low",
            }
        )

    uncertain = [str(item) for item in (raw.get("uncertain_details") or []) if str(item).strip()]
    title = str(raw.get("title") or "").strip()[:200] or "Untitled Recipe"
    return {
        "title": title,
        "ingredients": ingredients,
        "steps": steps,
        "uncertain_details": uncertain,
    }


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
    ).strip().lower() or "bedrock"

    if selected_provider in {"mock", "local", "dry-run", "dry_run"}:
        recipe_payload = _synthesize_local_mock_recipe(safe_id)
    elif selected_provider == "gemini":
        recipe_payload = _synthesize_with_gemini(safe_id)
    elif selected_provider == "bedrock":
        try:
            agent = create_strands_agent()
            raw_response = agent(
                f"Generate and validate the structured JSON recipe for recipe_id='{safe_id}'. "
                "Return ONLY the final validated JSON object."
            )
            recipe_payload = _extract_json_object(str(raw_response))
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code not in {"ValidationException", "AccessDeniedException", "AccessDenied"}:
                raise
            logger.warning(
                "Bedrock agent invocation unavailable for %s (%s); falling back.",
                safe_id,
                code,
            )
            if os.getenv("GEMINI_API_KEY", "").strip():
                recipe_payload = _synthesize_with_gemini(safe_id)
            else:
                recipe_payload = _synthesize_local_mock_recipe(safe_id)
                recipe_payload.setdefault("uncertain_details", []).append(
                    "Bedrock LLM unavailable in this AWS account; recipe assembled via deterministic fallback."
                )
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
