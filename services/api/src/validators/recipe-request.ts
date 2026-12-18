import type { APIGatewayProxyEventV2 } from "aws-lambda";

export interface UploadUrlRequest {
  userId: string;
  recipeId: string;
}

export interface CreateRecipeRequest extends UploadUrlRequest {
  objectKey: string;
  title: string;
}

export type JsonBodyResult =
  | { ok: true; value: unknown }
  | { ok: false; message: string };

const identifierPattern = /^[A-Za-z0-9_-]{1,64}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isIdentifier(value: unknown): value is string {
  return typeof value === "string" && identifierPattern.test(value);
}

export function parseJsonBody(
  event: Pick<APIGatewayProxyEventV2, "body" | "isBase64Encoded">,
): JsonBodyResult {
  if (!event.body?.trim()) {
    return { ok: false, message: "A JSON request body is required." };
  }

  const body = event.isBase64Encoded
    ? Buffer.from(event.body, "base64").toString("utf8")
    : event.body;

  try {
    return { ok: true, value: JSON.parse(body) };
  } catch {
    return { ok: false, message: "The request body must be valid JSON." };
  }
}

export function isUploadUrlRequest(value: unknown): value is UploadUrlRequest {
  return (
    isRecord(value) &&
    isIdentifier(value.userId) &&
    isIdentifier(value.recipeId)
  );
}

export function objectKeyForRecipe(userId: string, recipeId: string): string {
  return `uploads/${userId}/${recipeId}.mp4`;
}

export function isCreateRecipeRequest(value: unknown): value is CreateRecipeRequest {
  if (!isRecord(value)) {
    return false;
  }

  const { userId, recipeId, objectKey, title } = value;
  return (
    isIdentifier(userId) &&
    isIdentifier(recipeId) &&
    typeof objectKey === "string" &&
    objectKey === objectKeyForRecipe(userId, recipeId) &&
    typeof title === "string" &&
    title.trim().length > 0 &&
    title.trim().length <= 120
  );
}
