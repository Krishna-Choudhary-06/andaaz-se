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
const confidenceLevels = new Set(["high", "medium", "low"]);

export interface ReviewIngredientInput {
  name: string;
  quantity: string | null;
  confidence: "high" | "medium" | "low";
}

export interface ReviewStepInput {
  step: number;
  instruction: string;
  timestamp: string | null;
  visual_cue: string | null;
  confidence: "high" | "medium" | "low";
}

export interface ReviewRecipeRequest {
  title: string;
  ingredients: ReviewIngredientInput[];
  steps: ReviewStepInput[];
  uncertain_details: string[];
  approved?: boolean;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function isIdentifier(value: unknown): value is string {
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

function isReviewIngredient(value: unknown): value is ReviewIngredientInput {
  return (
    isRecord(value) &&
    typeof value.name === "string" &&
    value.name.trim().length > 0 &&
    (value.quantity === null || value.quantity === undefined || typeof value.quantity === "string") &&
    typeof value.confidence === "string" &&
    confidenceLevels.has(value.confidence)
  );
}

function isReviewStep(value: unknown): value is ReviewStepInput {
  return (
    isRecord(value) &&
    typeof value.step === "number" &&
    Number.isInteger(value.step) &&
    value.step >= 1 &&
    typeof value.instruction === "string" &&
    value.instruction.trim().length > 0 &&
    (value.timestamp === null || value.timestamp === undefined || typeof value.timestamp === "string") &&
    (value.visual_cue === null || value.visual_cue === undefined || typeof value.visual_cue === "string") &&
    typeof value.confidence === "string" &&
    confidenceLevels.has(value.confidence)
  );
}

export function isReviewRecipeRequest(value: unknown): value is ReviewRecipeRequest {
  if (!isRecord(value)) {
    return false;
  }
  const { title, ingredients, steps, uncertain_details, approved } = value;
  return (
    typeof title === "string" &&
    title.trim().length > 0 &&
    title.trim().length <= 200 &&
    Array.isArray(ingredients) &&
    ingredients.length > 0 &&
    ingredients.every(isReviewIngredient) &&
    Array.isArray(steps) &&
    steps.length > 0 &&
    steps.every(isReviewStep) &&
    Array.isArray(uncertain_details) &&
    uncertain_details.every((item) => typeof item === "string") &&
    (approved === undefined || typeof approved === "boolean")
  );
}
