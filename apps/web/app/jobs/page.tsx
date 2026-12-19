"use client";

import Link from "next/link";
import { useState } from "react";
import type { FormEvent } from "react";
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
    <main className="shell shell-wide">
      <section className="page-card">
        <div className="nav-row">
          <Link className="back-link" href="/">
            &larr; Andaaz Se
          </Link>
          <Link className="back-link" href="/upload">
            + Upload new video
          </Link>
        </div>

        <p className="eyebrow">ASYNC PIPELINE</p>
        <h1>Recipe processing jobs</h1>
        <p className="intro">
          Track uploaded cooking videos from S3 upload through FFmpeg, Transcribe, batched
          vision analysis, and Strands recipe synthesis.
        </p>

        {isMockMode ? (
          <p className="banner-note">
            Local mock mode active (NEXT_PUBLIC_API_BASE_URL is not set). Showing sample jobs.
          </p>
        ) : null}

        <form className="inline-form" onSubmit={handleLookup}>
          <input
            aria-label="Recipe ID"
            maxLength={64}
            onChange={(event) => setLookupId(event.target.value)}
            placeholder="Check status by Recipe ID (e.g. R001)"
            value={lookupId}
          />
          <button className="button" disabled={isLoading} type="submit">
            {isLoading ? "Checking..." : "Check status"}
          </button>
        </form>
        {lookupMessage ? (
          <p className="status" data-state="error" role="status">
            {lookupMessage}
          </p>
        ) : null}

        <div className="job-list">
          {jobs.map((job) => (
            <article className="job-item" key={job.recipeId}>
              <div className="job-header">
                <div>
                  <h2>{job.title}</h2>
                  <p className="job-meta">
                    Recipe <code>{job.recipeId}</code> &middot; Job <code>{job.jobId}</code>
                  </p>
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
                    <span className={active ? "stage stage-active" : "stage"} key={stage}>
                      {stage}
                    </span>
                  );
                })}
              </div>

              {job.error ? <p className="error-text">Error: {job.error}</p> : null}

              <div className="job-actions">
                {job.status === "COMPLETED" ? (
                  <Link className="button" href={`/recipes/${job.recipeId}`}>
                    Open recipe &amp; review
                  </Link>
                ) : (
                  <Link className="secondary-link" href={`/recipes/${job.recipeId}`}>
                    Preview recipe view
                  </Link>
                )}
              </div>
            </article>
          ))}
        </div>
      </section>
    </main>
  );
}
