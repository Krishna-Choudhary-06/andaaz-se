"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import TopNav from "../../components/TopNav";

interface UploadUrlResponse {
  uploadUrl: string;
  objectKey: string;
}

interface CreateRecipeResponse {
  recipeId: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isUploadUrlResponse(value: unknown): value is UploadUrlResponse {
  return (
    isRecord(value) &&
    typeof value.uploadUrl === "string" &&
    typeof value.objectKey === "string"
  );
}

function isCreateRecipeResponse(value: unknown): value is CreateRecipeResponse {
  return isRecord(value) && typeof value.recipeId === "string";
}

async function readSuccessfulResponse(response: Response): Promise<unknown> {
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const message =
      isRecord(body) && typeof body.message === "string"
        ? body.message
        : `Request failed with status ${response.status}.`;
    throw new Error(message);
  }
  return body;
}

function uploadToS3WithProgress(
  uploadUrl: string,
  file: File,
  onProgress: (pct: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", uploadUrl);
    xhr.setRequestHeader("content-type", "video/mp4");

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(100);
        resolve();
      } else {
        reject(new Error(`S3 upload failed with status ${xhr.status}.`));
      }
    };

    xhr.onerror = () => reject(new Error("Network error while uploading to S3."));
    xhr.send(file);
  });
}

export default function UploadPage() {
  const router = useRouter();
  const [userId, setUserId] = useState("U001");
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState<"hi-IN" | "hinglish" | "auto">("hinglish");
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [progress, setProgress] = useState(0);
  const [isUploading, setIsUploading] = useState(false);
  const [status, setStatus] = useState("");
  const [statusState, setStatusState] = useState<"info" | "error" | "success">("info");
  const [uploadedRecipeId, setUploadedRecipeId] = useState<string | null>(null);
  const formRef = useRef<HTMLFormElement>(null);

  useEffect(() => {
    if (!file) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setStatus("");
    setStatusState("info");
    setUploadedRecipeId(null);
    setProgress(0);

    if (!file) {
      setStatus("Choose an MP4 video before continuing.");
      setStatusState("error");
      return;
    }
    if (!file.name.toLowerCase().endsWith(".mp4") || (file.type && file.type !== "video/mp4")) {
      setStatus("Please choose a valid MP4 video.");
      setStatusState("error");
      return;
    }

    const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL?.trim().replace(/\/+$/, "");
    if (!apiBaseUrl || apiBaseUrl.includes("replace-me")) {
      setStatus("Set NEXT_PUBLIC_API_BASE_URL in apps/web/.env.local to upload to AWS S3.");
      setStatusState("error");
      return;
    }

    setIsUploading(true);
    let videoUploaded = false;

    try {
      const recipeId = `R${crypto.randomUUID()}`;
      const uploadResponse = await fetch(`${apiBaseUrl}/recipes/upload-url`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ userId: userId.trim(), recipeId }),
      });
      const uploadPayload = await readSuccessfulResponse(uploadResponse);
      if (!isUploadUrlResponse(uploadPayload)) {
        throw new Error("The API returned an invalid upload URL response.");
      }

      await uploadToS3WithProgress(uploadPayload.uploadUrl, file, setProgress);
      videoUploaded = true;

      const recipeTitle = title.trim();
      const recipeResponse = await fetch(`${apiBaseUrl}/recipes`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          userId: userId.trim(),
          recipeId,
          objectKey: uploadPayload.objectKey,
          title: recipeTitle,
        }),
      });
      const recipePayload = await readSuccessfulResponse(recipeResponse);
      if (!isCreateRecipeResponse(recipePayload)) {
        throw new Error("The API returned an invalid recipe response.");
      }

      try {
        const existingRaw = localStorage.getItem("andaaz_se_jobs");
        const existing = existingRaw ? (JSON.parse(existingRaw) as unknown[]) : [];
        const nextJob = {
          recipeId: recipePayload.recipeId,
          jobId: "J001",
          title: recipeTitle,
          status: "PROCESSING",
          updatedAt: new Date().toISOString(),
        };
        localStorage.setItem(
          "andaaz_se_jobs",
          JSON.stringify([nextJob, ...(Array.isArray(existing) ? existing : [])].slice(0, 20)),
        );
      } catch {
        // Ignore storage errors in private browsing
      }

      setUploadedRecipeId(recipePayload.recipeId);
      setStatus(`Video uploaded directly to S3. Pipeline started for ${recipePayload.recipeId}.`);
      setStatusState("success");
      setFile(null);
      setTitle("");
      formRef.current?.reset();
      router.push(`/jobs?recipeId=${encodeURIComponent(recipePayload.recipeId)}`);
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "An unexpected upload error occurred.";
      setStatus(
        videoUploaded
          ? `The video reached S3, but its recipe record could not be saved: ${message}`
          : message,
      );
      setStatusState("error");
    } finally {
      setIsUploading(false);
    }
  }

  return (
    <>
      <TopNav />
      <main className="container">
        <section className="hero-center">
          <span className="eyebrow-badge">Direct-to-S3 Presigned Upload</span>
          <h1 className="hero-title">Upload a cooking video</h1>
          <p className="hero-sub">
            Your browser uploads <span className="mono">.mp4</span> directly to private S3—never
            through Lambda—and registers a processing job in DynamoDB.
          </p>
        </section>

        <form className="glass-card dropzone-card" onSubmit={handleSubmit} ref={formRef}>
          <div className="dropzone-grid">
            <div className="video-preview-box">
              {previewUrl ? (
                <video controls src={previewUrl} />
              ) : (
                <>
                  <span className="badge badge-uploaded">MP4 Ready</span>
                  <p style={{ margin: 0, color: "var(--on-surface-variant)", fontSize: "0.9rem" }}>
                    Select a cooking reel, WhatsApp clip, or kitchen video
                  </p>
                </>
              )}
              {file ? (
                <span className="mono" style={{ fontSize: "0.78rem", color: "var(--on-surface-variant)" }}>
                  {file.name} &middot; {(file.size / (1024 * 1024)).toFixed(1)} MB
                </span>
              ) : null}
            </div>

            <div style={{ display: "grid", gap: "14px" }}>
              <label className="field-label">
                Recipe title
                <input
                  autoComplete="off"
                  className="input"
                  maxLength={120}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="e.g. Dadi's Winter Gajar ka Halwa"
                  required
                  value={title}
                />
              </label>

              <div className="form-grid">
                <label className="field-label">
                  Demo user ID
                  <input
                    autoComplete="off"
                    className="input"
                    maxLength={64}
                    onChange={(event) => setUserId(event.target.value)}
                    pattern="[A-Za-z0-9_-]+"
                    required
                    value={userId}
                  />
                </label>

                <label className="field-label">
                  Video file (.mp4)
                  <input
                    accept="video/mp4,.mp4"
                    className="input"
                    onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                    required
                    type="file"
                  />
                </label>
              </div>

              <div className="s3-progress-box">
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.82rem" }}>
                  <span>Direct-to-S3 Presigned PUT</span>
                  <span className="mono" style={{ color: "var(--saffron)" }}>
                    {progress}%
                  </span>
                </div>
                <div className="progress-track">
                  <div className="progress-fill" style={{ width: `${progress}%` }} />
                </div>
              </div>
            </div>
          </div>

          <div
            style={{
              marginTop: "20px",
              paddingTop: "16px",
              borderTop: "1px solid var(--outline-variant)",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "12px",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
              <span style={{ fontSize: "0.82rem", color: "var(--on-surface-variant)", fontWeight: 600 }}>
                Audio Language
              </span>
              <div className="pill-tabs" role="tablist" aria-label="Language selection">
                {(
                  [
                    ["hi-IN", "Hindi (hi-IN)"],
                    ["hinglish", "Hinglish"],
                    ["auto", "Auto"],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    aria-selected={language === value}
                    className={language === value ? "pill-tab pill-tab-active" : "pill-tab"}
                    key={value}
                    onClick={() => setLanguage(value)}
                    role="tab"
                    type="button"
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <button className="btn btn-primary" disabled={isUploading} type="submit">
              {isUploading ? "Uploading to S3..." : "Generate Recipe →"}
            </button>
          </div>

          {status ? (
            <p
              aria-live="polite"
              className="status-banner"
              data-state={statusState}
              role="status"
              style={{ marginTop: "16px" }}
            >
              {status}{" "}
              {uploadedRecipeId ? (
                <Link href="/jobs" style={{ textDecoration: "underline", fontWeight: 600 }}>
                  Track job in Live Jobs &rarr;
                </Link>
              ) : null}
            </p>
          ) : null}
        </form>
      </main>
    </>
  );
}
