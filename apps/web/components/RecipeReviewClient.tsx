"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import TopNav from "./TopNav";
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
          : `Saved draft edits as ${updated.version} (${updated.status}).`,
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
      <>
        <TopNav />
        <main className="container">
          <Link className="btn btn-secondary btn-sm" href="/jobs" style={{ width: "fit-content" }}>
            &larr; Back to Live Jobs
          </Link>
          <p className="status-banner" data-state="error" role="status">
            {loadError}
          </p>
        </main>
      </>
    );
  }

  if (!detail || !draft) {
    return (
      <>
        <TopNav />
        <main className="container">
          <div className="glass-card">
            <p className="hero-sub">Loading Recipe Studio for {recipeId}...</p>
          </div>
        </main>
      </>
    );
  }

  const isMockMode = !getApiBaseUrl();

  return (
    <>
      <TopNav />
      <main className="container">
        <section className="glass-card" style={{ display: "grid", gap: "20px" }}>
          <div className="section-header">
            <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
              <Link className="btn btn-secondary btn-sm" href="/jobs">
                &larr; Live Jobs
              </Link>
              <span className="badge">{detail.version}</span>
              <span className={`badge badge-${detail.approved ? "approved" : "processing"}`}>
                {detail.approved ? "APPROVED" : detail.status}
              </span>
            </div>

            <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
              <button
                className="btn btn-secondary btn-sm"
                onClick={() => setIsEditing((prev) => !prev)}
                type="button"
              >
                {isEditing ? "Cancel Edit" : "Edit Recipe"}
              </button>
              {isEditing ? (
                <button
                  className="btn btn-secondary btn-sm"
                  disabled={isSaving}
                  onClick={() => handleSave(false)}
                  type="button"
                >
                  Save Draft (V02)
                </button>
              ) : null}
              <button
                className="btn btn-emerald btn-sm"
                disabled={isSaving}
                onClick={() => handleSave(true)}
                type="button"
              >
                {isSaving ? "Saving..." : "Approve & Save (V02)"}
              </button>
            </div>
          </div>

          {isMockMode ? (
            <p className="status-banner">
              Local mock mode active. Edits &amp; approvals simulate{" "}
              <code>POST /recipes/{recipeId}/review</code>.
            </p>
          ) : null}

          {saveMessage ? (
            <p className="status-banner" data-state={saveState} role="status">
              {saveMessage}
            </p>
          ) : null}

          <div>
            <span className="eyebrow-badge">Recipe Studio &middot; {recipeId}</span>
            {isEditing ? (
              <label className="field-label" style={{ marginTop: "12px" }}>
                Recipe Title
                <input
                  className="input"
                  onChange={(event) => setDraft({ ...draft, title: event.target.value })}
                  value={draft.title}
                />
              </label>
            ) : (
              <h1 className="hero-title" style={{ marginTop: "12px" }}>
                {draft.title}
              </h1>
            )}
          </div>

          {draft.uncertain_details.length > 0 ? (
            <aside className="uncertain-callout" aria-label="Uncertain details">
              <h2>Uncertain Details Preserved (Zero Hallucinations)</h2>
              <p>
                Spoken ambiguities are highlighted rather than replaced with guessed quantities or
                minutes:
              </p>
              <ul>
                {draft.uncertain_details.map((item, idx) => (
                  <li key={idx}>
                    {isEditing ? (
                      <input
                        className="input"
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

          <div className="two-col-grid">
            <section className="stage-card">
              <div className="section-header">
                <h2>Grounded Ingredients</h2>
                <span className="mono" style={{ fontSize: "0.78rem", color: "var(--outline)" }}>
                  {draft.ingredients.length} items
                </span>
              </div>
              <ul className="list-stack">
                {draft.ingredients.map((ing, idx) => (
                  <li className="row-item" key={`${ing.name}-${idx}`}>
                    <div style={{ flex: 1 }}>
                      <strong style={{ display: "block" }}>{ing.name}</strong>
                      {isEditing ? (
                        <input
                          className="input"
                          onChange={(event) => {
                            const next = [...draft.ingredients];
                            next[idx] = {
                              ...ing,
                              quantity: event.target.value || null,
                            };
                            setDraft({ ...draft, ingredients: next });
                          }}
                          placeholder="Add quantity"
                          style={{ marginTop: "6px" }}
                          value={ing.quantity ?? ""}
                        />
                      ) : (
                        <span style={{ color: "var(--on-surface-variant)", fontSize: "0.86rem" }}>
                          {ing.quantity ?? "unmeasured (visual only)"}
                        </span>
                      )}
                    </div>
                    <span className={`badge badge-conf-${ing.confidence}`}>{ing.confidence}</span>
                  </li>
                ))}
              </ul>
            </section>

            <section className="stage-card">
              <div className="section-header">
                <h2>Synced Hinglish Transcript</h2>
                {selectedTimestamp ? (
                  <span className="mono" style={{ fontSize: "0.78rem", color: "var(--saffron)" }}>
                    Selected: {selectedTimestamp}
                  </span>
                ) : null}
              </div>
              <ul className="list-stack">
                {detail.transcriptSegments.map((seg, idx) => (
                  <li
                    className={
                      selectedTimestamp === seg.start_time
                        ? "row-item row-item-active"
                        : "row-item"
                    }
                    key={`${seg.start_time}-${idx}`}
                    style={{ justifyContent: "flex-start", alignItems: "flex-start" }}
                  >
                    <button
                      className="timestamp-chip"
                      onClick={() => setSelectedTimestamp(seg.start_time)}
                      type="button"
                    >
                      {seg.start_time}
                    </button>
                    <span style={{ fontSize: "0.92rem", lineHeight: 1.5 }}>{seg.text}</span>
                  </li>
                ))}
              </ul>
            </section>
          </div>

          <section className="stage-card">
            <div className="section-header">
              <h2>Step-by-Step Cooking Timeline</h2>
              <span className="mono" style={{ fontSize: "0.78rem", color: "var(--outline)" }}>
                Click any timestamp to highlight
              </span>
            </div>
            <ol className="list-stack">
              {draft.steps.map((step, idx) => (
                <li
                  className={
                    selectedTimestamp && selectedTimestamp === step.timestamp
                      ? "row-item row-item-active"
                      : "row-item"
                  }
                  key={step.step}
                  style={{ flexDirection: "column", alignItems: "stretch", gap: "8px" }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
                    <span style={{ fontWeight: 700, color: "var(--saffron)" }}>
                      Step {step.step}
                    </span>
                    {step.timestamp ? (
                      <button
                        className="timestamp-chip"
                        onClick={() => setSelectedTimestamp(step.timestamp)}
                        type="button"
                      >
                        {step.timestamp}
                      </button>
                    ) : null}
                    <span className={`badge badge-conf-${step.confidence}`}>{step.confidence}</span>
                  </div>

                  {isEditing ? (
                    <textarea
                      className="textarea"
                      onChange={(event) => {
                        const next = [...draft.steps];
                        next[idx] = { ...step, instruction: event.target.value };
                        setDraft({ ...draft, steps: next });
                      }}
                      rows={2}
                      value={step.instruction}
                    />
                  ) : (
                    <p style={{ margin: 0, lineHeight: 1.55 }}>{step.instruction}</p>
                  )}

                  {step.visual_cue ? (
                    <p style={{ margin: 0, color: "var(--on-surface-variant)", fontSize: "0.86rem" }}>
                      <strong>Visual cue:</strong> {step.visual_cue}
                    </p>
                  ) : null}
                </li>
              ))}
            </ol>
          </section>
        </section>
      </main>
    </>
  );
}
