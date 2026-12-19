"use client";

import Link from "next/link";
import { useState } from "react";
import type { FormEvent } from "react";
import TopNav from "../../components/TopNav";
import { MOCK_JOBS, fetchRecipeStatus, getApiBaseUrl } from "../../lib/recipes";
import type { JobSummary } from "../../lib/recipes";

const PIPELINE_STEPS = ["UPLOADED", "PROCESSING", "COMPLETED"];

export default function JobsPage() {
  const [jobs, setJobs] = useState<JobSummary[]>(MOCK_JOBS);
  const [lookupId, setLookupId] = useState("");
  const [lookupMessage, setLookupMessage] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  const isMockMode = !getApiBaseUrl();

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
        return [latest, ...filtered];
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
          <Link className="btn btn-primary" href="/upload">
            + Upload New Video
          </Link>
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
                    (job.status === "PROCESSING" && stage === "UPLOADED");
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
                <p className="status-banner" data-state="error">
                  {job.error}
                </p>
              ) : null}

              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "auto" }}>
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
