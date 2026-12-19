"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  fetchRecipeDetail,
  getApiBaseUrl,
  submitRecipeReview,
} from "../lib/recipes";
import type { RecipeData, RecipeDetailResponse } from "../lib/recipes";

interface RecipeReviewClientProps {
  recipeId: string;
}

export default function RecipeReviewClient({ recipeId }: RecipeReviewClientProps) {
  const [detail, setDetail] = useState<RecipeDetailResponse | null>(null);
  const [draft, setDraft] = useState<RecipeData | null>(null);
  const [isEditing, setIsEditing] = useState(false);
  const [selectedTimestamp, setSelectedTimestamp] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState("");
  const [saveState, setSaveState] = useState<"info" | "error" | "success">("info");
  const [isSaving, setIsSaving] = useState(false);
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let cancelled = false;
    fetchRecipeDetail(recipeId)
      .then((loaded) => {
        if (!cancelled) {
          setDetail(loaded);
          setDraft(loaded.recipe);
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setLoadError(error instanceof Error ? error.message : "Could not load recipe.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [recipeId]);

  async function handleSave(approved: boolean) {
    if (!draft) {
      return;
    }
    setIsSaving(true);
    setSaveMessage("");
    setSaveState("info");
    try {
      const updated = await submitRecipeReview(recipeId, draft, approved);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              version: updated.version,
              status: updated.status,
              approved: updated.approved,
              recipe: draft,
            }
          : prev,
      );
      setIsEditing(false);
      setSaveMessage(
        approved
          ? `Approved and saved as ${updated.version} (${updated.status}).`
          : `Saved edits as ${updated.version} (${updated.status}).`,
      );
      setSaveState("success");
    } catch (error) {
      setSaveMessage(error instanceof Error ? error.message : "Could not save review.");
      setSaveState("error");
    } finally {
      setIsSaving(false);
    }
  }

  if (loadError) {
    return (
      <main className="shell shell-wide">
        <section className="page-card">
          <Link className="back-link" href="/jobs">
            &larr; Back to jobs
          </Link>
          <p className="status" data-state="error" role="status">
            {loadError}
          </p>
        </section>
      </main>
    );
  }

  if (!detail || !draft) {
    return (
      <main className="shell shell-wide">
        <section className="page-card">
          <p className="intro">Loading recipe {recipeId}...</p>
        </section>
      </main>
    );
  }

  const isMockMode = !getApiBaseUrl();

  return (
    <main className="shell shell-wide">
      <section className="page-card">
        <div className="nav-row">
          <Link className="back-link" href="/jobs">
            &larr; All jobs
          </Link>
          <div className="pill-row">
            <span className="badge">{detail.version}</span>
            <span className={`badge badge-${detail.approved ? "completed" : "processing"}`}>
              {detail.approved ? "APPROVED" : detail.status}
            </span>
          </div>
        </div>

        {isMockMode ? (
          <p className="banner-note">
            Local mock mode active. Edits &amp; approvals simulate POST /recipes/{recipeId}/review.
          </p>
        ) : null}

        <p className="eyebrow">STRUCTURED RECIPE</p>
        {isEditing ? (
          <label className="field">
            Recipe title
            <input
              onChange={(event) => setDraft({ ...draft, title: event.target.value })}
              value={draft.title}
            />
          </label>
        ) : (
          <h1>{draft.title}</h1>
        )}

        <div className="toolbar">
          <button
            className="secondary-button"
            onClick={() => setIsEditing((prev) => !prev)}
            type="button"
          >
            {isEditing ? "Cancel edit" : "Edit recipe"}
          </button>
          <button
            className="button"
            disabled={isSaving}
            onClick={() => handleSave(true)}
            type="button"
          >
            {isSaving ? "Saving..." : "Approve & save (V02)"}
          </button>
          {isEditing ? (
            <button
              className="secondary-button"
              disabled={isSaving}
              onClick={() => handleSave(false)}
              type="button"
            >
              Save draft edits
            </button>
          ) : null}
        </div>

        {saveMessage ? (
          <p className="status" data-state={saveState} role="status">
            {saveMessage}
          </p>
        ) : null}

        {draft.uncertain_details.length > 0 ? (
          <aside className="uncertain-callout" aria-label="Uncertain details">
            <h2>Uncertain measurements &amp; timings</h2>
            <p>
              Andaaz Se preserves spoken ambiguities instead of guessing numbers. Review or clarify
              these items:
            </p>
            <ul>
              {draft.uncertain_details.map((item, idx) => (
                <li key={idx}>
                  {isEditing ? (
                    <input
                      className="inline-input"
                      onChange={(event) => {
                        const next = [...draft.uncertain_details];
                        next[idx] = event.target.value;
                        setDraft({ ...draft, uncertain_details: next });
                      }}
                      value={item}
                    />
                  ) : (
                    item
                  )}
                </li>
              ))}
            </ul>
          </aside>
        ) : null}

        <div className="recipe-grid">
          <section className="panel">
            <h2>Ingredients</h2>
            <ul className="ingredient-list">
              {draft.ingredients.map((ing, idx) => (
                <li className="ingredient-row" key={`${ing.name}-${idx}`}>
                  <div>
                    <strong>{ing.name}</strong>
                    {isEditing ? (
                      <input
                        className="inline-input"
                        onChange={(event) => {
                          const next = [...draft.ingredients];
                          next[idx] = {
                            ...ing,
                            quantity: event.target.value || null,
                          };
                          setDraft({ ...draft, ingredients: next });
                        }}
                        placeholder="Add quantity"
                        value={ing.quantity ?? ""}
                      />
                    ) : (
                      <span className="quantity-text">
                        {ing.quantity ?? "unmeasured"}
                      </span>
                    )}
                  </div>
                  <span className={`badge badge-conf-${ing.confidence}`}>
                    {ing.confidence}
                  </span>
                </li>
              ))}
            </ul>
          </section>

          <section className="panel">
            <h2>Original timestamped transcript</h2>
            <ul className="transcript-list">
              {detail.transcriptSegments.map((seg, idx) => (
                <li
                  className={
                    selectedTimestamp === seg.start_time
                      ? "transcript-row transcript-row-active"
                      : "transcript-row"
                  }
                  key={`${seg.start_time}-${idx}`}
                >
                  <button
                    className="timestamp-chip"
                    onClick={() => setSelectedTimestamp(seg.start_time)}
                    type="button"
                  >
                    {seg.start_time}
                  </button>
                  <span>{seg.text}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>

        <section className="panel">
          <div className="step-header">
            <h2>Step-by-step instructions</h2>
            {selectedTimestamp ? (
              <span className="selected-time">Focused timestamp: {selectedTimestamp}</span>
            ) : null}
          </div>
          <ol className="step-list">
            {draft.steps.map((step, idx) => (
              <li
                className={
                  selectedTimestamp && selectedTimestamp === step.timestamp
                    ? "step-card step-card-active"
                    : "step-card"
                }
                key={step.step}
              >
                <div className="step-meta">
                  <span className="step-num">Step {step.step}</span>
                  {step.timestamp ? (
                    <button
                      className="timestamp-chip"
                      onClick={() => setSelectedTimestamp(step.timestamp)}
                      type="button"
                    >
                      {step.timestamp}
                    </button>
                  ) : null}
                  <span className={`badge badge-conf-${step.confidence}`}>
                    {step.confidence}
                  </span>
                </div>

                {isEditing ? (
                  <textarea
                    className="step-textarea"
                    onChange={(event) => {
                      const next = [...draft.steps];
                      next[idx] = { ...step, instruction: event.target.value };
                      setDraft({ ...draft, steps: next });
                    }}
                    rows={2}
                    value={step.instruction}
                  />
                ) : (
                  <p className="step-instruction">{step.instruction}</p>
                )}

                {step.visual_cue ? (
                  <p className="visual-cue">
                    <strong>Visual cue:</strong> {step.visual_cue}
                  </p>
                ) : null}
              </li>
            ))}
          </ol>
        </section>
      </section>
    </main>
  );
}
