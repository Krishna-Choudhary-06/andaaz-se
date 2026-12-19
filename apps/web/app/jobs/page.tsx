"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import TopNav from "../../components/TopNav";
import { MOCK_JOBS, fetchRecipeStatus, getApiBaseUrl } from "../../lib/recipes";
import type { JobSummary } from "../../lib/recipes";

const PIPELINE_STEPS = ["UPLOADED", "PROCESSING", "COMPLETED"];

function isActiveJob(status: string): boolean {
  return status === "PENDING" || status === "UPLOADED" || status === "PROCESSING";
}

function summarizeJobError(rawError: string): { summary: string; details: string } {
  try {
    const parsed = JSON.parse(rawError) as { errorType?: string; errorMessage?: string };
    if (parsed && typeof parsed.errorMessage === "string") {
      const prefix = parsed.errorType ? `${parsed.errorType}: ` : "";
      return {
        summary: `${prefix}${parsed.errorMessage}`,
        details: JSON.stringify(parsed, null, 2),
      };
    }
  } catch {
    // Not JSON; fall through to plain text truncation
  }
  const firstLine = rawError.split(/\r?\n/)[0] ?? rawError;
  return {
    summary: firstLine.length > 140 ? `${firstLine.slice(0, 140)}...` : firstLine,
    details: rawError,
  };
}

export default function JobsPage() {
  const isMockMode = !getApiBaseUrl();
  const [jobs, setJobs] = useState<JobSummary[]>(isMockMode ? MOCK_JOBS : []);
  const [lookupId, setLookupId] = useState("");
  const [lookupMessage, setLookupMessage] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [lastPolledAt, setLastPolledAt] = useState<string | null>(null);

  // Load saved live jobs from localStorage and ?recipeId=... query param
  useEffect(() => {
    if (isMockMode) {
      return;
    }

    const params = new URLSearchParams(window.location.search);
    const queryRecipeId = params.get("recipeId")?.trim();

    let storedJobs: JobSummary[] = [];
    try {
      const raw = localStorage.getItem("andaaz_se_jobs");
      if (raw) {
        const parsed = JSON.parse(raw) as JobSummary[];
        if (Array.isArray(parsed)) {
          storedJobs = parsed;
        }
      }
    } catch {
      // Ignore storage errors
    }

    if (queryRecipeId && !storedJobs.some((item) => item.recipeId === queryRecipeId)) {
      storedJobs = [
        {
          recipeId: queryRecipeId,
          jobId: "J001",
          title: `Recipe ${queryRecipeId}`,
          status: "PROCESSING",
          updatedAt: new Date().toISOString(),
        },
        ...storedJobs,
      ];
    }

    setJobs(storedJobs);
  }, [isMockMode]);

  // Auto-poll active jobs every 4 seconds in live AWS mode
  useEffect(() => {
    if (isMockMode) {
      return;
    }
    const activeIds = jobs.filter((job) => isActiveJob(job.status)).map((job) => job.recipeId);
    if (activeIds.length === 0) {
      return;
    }

    let cancelled = false;
    const poll = async () => {
      const updates = await Promise.all(
        activeIds.map(async (id) => {
          try {
            return await fetchRecipeStatus(id);
          } catch {
            return null;
          }
        }),
      );
      if (cancelled) {
        return;
      }

      setJobs((prev) => {
        const next = prev.map((job) => {
          const match = updates.find((item) => item && item.recipeId === job.recipeId);
          return match ?? job;
        });
        try {
          localStorage.setItem("andaaz_se_jobs", JSON.stringify(next));
        } catch {
          // Ignore storage errors
        }
        return next;
      });
      setLastPolledAt(new Date().toLocaleTimeString());
    };

    void poll();
    const timer = window.setInterval(() => {
      void poll();
    }, 4000);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [isMockMode, jobs.map((j) => `${j.recipeId}:${j.status}`).join(",")]);

  function handleRemoveJob(recipeId: string) {
    setJobs((prev) => {
      const next = prev.filter((item) => item.recipeId !== recipeId);
      if (!isMockMode) {
        try {
          localStorage.setItem("andaaz_se_jobs", JSON.stringify(next));
        } catch {
          // Ignore storage errors
        }
      }
      return next;
    });
  }

  function handleClearAllJobs() {
    setJobs([]);
    if (!isMockMode) {
      try {
        localStorage.removeItem("andaaz_se_jobs");
      } catch {
        // Ignore storage errors
      }
    }
  }

  async function handleLookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleaned = lookupId.trim();
    if (!cleaned) {
      return;
    }

    setIsLoading(true);
    setLookupMessage("");
    try {
      const latest = await fetchRecipeStatus(cleaned);
      setJobs((prev) => {
        const filtered = prev.filter((item) => item.recipeId !== latest.recipeId);
        const next = [latest, ...filtered];
        if (!isMockMode) {
          try {
            localStorage.setItem("andaaz_se_jobs", JSON.stringify(next));
          } catch {
            // Ignore storage errors
          }
        }
        return next;
      });
      setLookupId("");
    } catch (error) {
      setLookupMessage(error instanceof Error ? error.message : "Could not check job status.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <>
      <TopNav />
      <main className="container">
        <section className="section-header">
          <div>
            <span className="eyebrow-badge">AWS Step Functions · Async Pipeline</span>
            <h1 className="hero-title" style={{ marginTop: "10px", fontSize: "clamp(1.8rem, 3.5vw, 2.4rem)" }}>
              Live Pipeline &amp; Jobs Dashboard
            </h1>
            <p className="hero-sub">
              Track uploaded cooking videos from S3 upload through FFmpeg, Amazon Transcribe,
              batched Bedrock vision, and Strands recipe synthesis.
            </p>
          </div>
          <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
            {!isMockMode && jobs.length > 0 ? (
              <button
                className="btn btn-secondary"
                onClick={handleClearAllJobs}
                type="button"
              >
                Clear All ({jobs.length})
              </button>
            ) : null}
            <Link className="btn btn-primary" href="/upload">
              + Upload New Video
            </Link>
          </div>
        </section>

        {isMockMode ? (
          <p className="status-banner">
            Local mock mode active (<code>NEXT_PUBLIC_API_BASE_URL</code> is not set). Showing
            sample jobs.
          </p>
        ) : null}

        <form
          className="glass-card"
          onSubmit={handleLookup}
          style={{ display: "flex", flexWrap: "wrap", gap: "12px", alignItems: "center" }}
        >
          <input
            aria-label="Recipe ID"
            className="input"
            maxLength={64}
            onChange={(event) => setLookupId(event.target.value)}
            placeholder="Lookup live status by Recipe ID (e.g. R001)"
            style={{ flex: "1 1 260px" }}
            value={lookupId}
          />
          <button className="btn btn-primary" disabled={isLoading} type="submit">
            {isLoading ? "Checking..." : "Check Job Status"}
          </button>
        </form>

        {lookupMessage ? (
          <p className="status-banner" data-state="error" role="status">
            {lookupMessage}
          </p>
        ) : null}

        {!isMockMode && jobs.some((job) => isActiveJob(job.status)) ? (
          <p className="status-banner">
            Auto-checking live AWS status every 4s
            {lastPolledAt ? ` · Last checked at ${lastPolledAt}` : "..."} (Step Functions updates{" "}
            <code>JOB#J001</code> to <code>COMPLETED</code> or <code>FAILED</code> once finished).
          </p>
        ) : null}

        {!isMockMode && jobs.length === 0 ? (
          <div className="glass-card">
            <p className="hero-sub">
              No uploaded jobs tracked in this browser yet. Upload a video on{" "}
              <Link href="/upload" style={{ color: "var(--saffron)", textDecoration: "underline" }}>
                /upload
              </Link>{" "}
              or look up a Recipe ID above.
            </p>
          </div>
        ) : null}

        <section className="two-col-grid">
          {jobs.map((job) => (
            <article className="stage-card" key={job.recipeId}>
              <div className="section-header">
                <div>
                  <h3>{job.title}</h3>
                  <span className="mono" style={{ fontSize: "0.78rem", color: "var(--outline)" }}>
                    {job.recipeId} &middot; {job.jobId}
                  </span>
                </div>
                <span className={`badge badge-${job.status.toLowerCase()}`}>{job.status}</span>
              </div>

              <div className="pipeline-track" aria-label="Pipeline progress">
                {PIPELINE_STEPS.map((stage) => {
                  const active =
                    job.status === stage ||
                    (job.status === "COMPLETED" && stage !== "FAILED") ||
                    ((job.status === "PROCESSING" || job.status === "PENDING") &&
                      stage === "UPLOADED");
                  return (
                    <span
                      className={active ? "pipeline-stage pipeline-stage-active" : "pipeline-stage"}
                      key={stage}
                    >
                      {stage}
                    </span>
                  );
                })}
              </div>

              {job.error ? (
                (() => {
                  const { summary, details } = summarizeJobError(job.error);
                  return (
                    <div className="status-banner" data-state="error" style={{ fontSize: "0.84rem" }}>
                      <div style={{ fontWeight: 600 }}>{summary}</div>
                      <details style={{ marginTop: "6px" }}>
                        <summary style={{ cursor: "pointer", opacity: 0.9 }}>
                          View full error details
                        </summary>
                        <pre
                          className="mono"
                          style={{
                            marginTop: "8px",
                            whiteSpace: "pre-wrap",
                            wordBreak: "break-word",
                            fontSize: "0.75rem",
                            maxHeight: "180px",
                            overflowY: "auto",
                          }}
                        >
                          {details}
                        </pre>
                      </details>
                    </div>
                  );
                })()
              ) : null}

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", marginTop: "auto" }}>
                {!isMockMode ? (
                  <button
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleRemoveJob(job.recipeId)}
                    type="button"
                  >
                    Remove
                  </button>
                ) : (
                  <span />
                )}
                {job.status === "COMPLETED" ? (
                  <Link className="btn btn-primary btn-sm" href={`/recipes/${job.recipeId}`}>
                    Open Recipe Studio &rarr;
                  </Link>
                ) : (
                  <Link className="btn btn-secondary btn-sm" href={`/recipes/${job.recipeId}`}>
                    Preview Studio
                  </Link>
                )}
              </div>
            </article>
          ))}
        </section>
      </main>
    </>
  );
}
