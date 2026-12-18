"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import type { FormEvent } from "react";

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

export default function UploadPage() {
  const [userId, setUserId] = useState("U001");
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [status, setStatus] = useState("");
  const formRef = useRef<HTMLFormElement>(null);
  const [statusState, setStatusState] = useState<"info" | "error" | "success">(
    "info",
  );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setStatus("");
    setStatusState("info");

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

    const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/+$/, "");
    if (!apiBaseUrl) {
      setStatus("Set NEXT_PUBLIC_API_BASE_URL in apps/web/.env.local first.");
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

      const s3Response = await fetch(uploadPayload.uploadUrl, {
        method: "PUT",
        headers: { "content-type": "video/mp4" },
        body: file,
      });
      if (!s3Response.ok) {
        throw new Error(`S3 upload failed with status ${s3Response.status}.`);
      }
      videoUploaded = true;

      const recipeResponse = await fetch(`${apiBaseUrl}/recipes`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          userId: userId.trim(),
          recipeId,
          objectKey: uploadPayload.objectKey,
          title: title.trim(),
        }),
      });
      const recipePayload = await readSuccessfulResponse(recipeResponse);
      if (!isCreateRecipeResponse(recipePayload)) {
        throw new Error("The API returned an invalid recipe response.");
      }

      setStatus(`Video uploaded. Recipe ${recipePayload.recipeId} is ready for processing.`);
      setStatusState("success");
      setFile(null);
      setTitle("");
      formRef.current?.reset();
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
    <main className="shell">
      <section className="upload-card">
        <Link className="back-link" href="/">
          &larr; Andaaz Se
        </Link>
        <p className="eyebrow">YOUR KITCHEN, YOUR STORY</p>
        <h1>Upload a cooking video</h1>
        <p className="intro">
          Add an MP4 and we’ll save it privately so it can become a recipe.
        </p>

        <form onSubmit={handleSubmit} ref={formRef}>
          <label className="field">
            Recipe title
            <input
              autoComplete="off"
              maxLength={120}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="e.g. Sunday aloo paratha"
              required
              value={title}
            />
          </label>

          <label className="field">
            Demo user ID
            <input
              autoComplete="off"
              maxLength={64}
              onChange={(event) => setUserId(event.target.value)}
              pattern="[A-Za-z0-9_-]+"
              required
              value={userId}
            />
            <small>Authentication is not configured yet; this ID is for the demo only.</small>
          </label>

          <label className="field">
            Video file
            <input
              accept="video/mp4,.mp4"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              required
              type="file"
            />
            <small>MP4 only. Your browser uploads directly to private S3.</small>
          </label>

          <button className="button" disabled={isUploading} type="submit">
            {isUploading ? "Uploading video..." : "Upload video"}
          </button>
        </form>

        <p aria-live="polite" className="status" data-state={statusState} role="status">
          {status}
        </p>
        <p className="demo-note">
          This demo API has no sign-in yet. Do not expose it to public users until an
          authorizer is added.
        </p>
      </section>
    </main>
  );
}
