import { describe, expect, it } from "vitest";
import {
  isCreateRecipeRequest,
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
});
