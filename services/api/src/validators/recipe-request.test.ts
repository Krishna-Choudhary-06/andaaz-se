import { describe, expect, it } from "vitest";
import {
  isCreateRecipeRequest,
  isReviewRecipeRequest,
  isUploadUrlRequest,
  objectKeyForRecipe,
  parseJsonBody,
} from "./recipe-request";

describe("recipe request validation", () => {
  it("parses regular and base64-encoded JSON bodies", () => {
    expect(
      parseJsonBody({ body: '{"userId":"U001"}', isBase64Encoded: false }),
    ).toEqual({ ok: true, value: { userId: "U001" } });
    expect(
      parseJsonBody({
        body: Buffer.from('{"userId":"U001"}').toString("base64"),
        isBase64Encoded: true,
      }),
    ).toEqual({ ok: true, value: { userId: "U001" } });
  });

  it("rejects missing, invalid JSON, and unsafe identifiers", () => {
    expect(parseJsonBody({ body: undefined, isBase64Encoded: false }).ok).toBe(false);
    expect(parseJsonBody({ body: "{", isBase64Encoded: false }).ok).toBe(false);
    expect(isUploadUrlRequest({ userId: "../other", recipeId: "R001" })).toBe(false);
  });

  it("accepts only recipe keys that match the validated user and recipe IDs", () => {
    const request = {
      userId: "U001",
      recipeId: "R001",
      objectKey: objectKeyForRecipe("U001", "R001"),
      title: "Aloo paratha",
    };

    expect(isCreateRecipeRequest(request)).toBe(true);
    expect(isCreateRecipeRequest({ ...request, objectKey: "uploads/U002/R001.mp4" })).toBe(
      false,
    );
    expect(isCreateRecipeRequest({ ...request, title: " " })).toBe(false);
  });

  it("validates human review payloads", () => {
    const validReview = {
      title: "Gajar Halwa",
      ingredients: [{ name: "carrots", quantity: "500g", confidence: "high" }],
      steps: [
        {
          step: 1,
          instruction: "Cook carrots in ghee.",
          timestamp: "00:05",
          visual_cue: "carrots softening",
          confidence: "medium",
        },
      ],
      uncertain_details: [],
      approved: true,
    };

    expect(isReviewRecipeRequest(validReview)).toBe(true);
    expect(isReviewRecipeRequest({ ...validReview, ingredients: [] })).toBe(false);
    expect(isReviewRecipeRequest({ ...validReview, approved: "yes" })).toBe(false);
  });
});
