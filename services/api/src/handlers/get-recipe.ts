import { GetCommand } from "@aws-sdk/lib-dynamodb";
import type { APIGatewayProxyHandlerV2 } from "aws-lambda";
import { getDocumentClient } from "../services/dynamo";
import { isIdentifier } from "../validators/recipe-request";
import { jsonResponse } from "./http";

export const handler: APIGatewayProxyHandlerV2 = async (event) => {
  const recipeId = event.pathParameters?.id;
  if (!isIdentifier(recipeId)) {
    return jsonResponse(400, { message: "Provide a valid recipe ID." });
  }

  const tableName = process.env.TABLE_NAME;
  if (!tableName) {
    console.error("TABLE_NAME is not configured.");
    return jsonResponse(500, { message: "The recipe service is not configured." });
  }

  try {
    const client = getDocumentClient();
    const pk = `RECIPE#${recipeId}`;
    const [v2Result, v1Result, transcriptResult, metaResult] = await Promise.all([
      client.send(new GetCommand({ TableName: tableName, Key: { PK: pk, SK: "RESULT#V02" } })),
      client.send(new GetCommand({ TableName: tableName, Key: { PK: pk, SK: "RESULT#V01" } })),
      client.send(new GetCommand({ TableName: tableName, Key: { PK: pk, SK: "TRANSCRIPT#V01" } })),
      client.send(new GetCommand({ TableName: tableName, Key: { PK: pk, SK: "META" } })),
    ]);

    const activeResult = v2Result.Item ?? v1Result.Item;
    if (!activeResult) {
      return jsonResponse(404, {
        message: `No validated recipe result found yet for ${recipeId}.`,
      });
    }

    const parsedRecipe =
      typeof activeResult.recipeJson === "string"
        ? (JSON.parse(activeResult.recipeJson) as Record<string, unknown>)
        : activeResult.recipeJson;

    return jsonResponse(200, {
      recipeId,
      version: v2Result.Item ? "V02" : "V01",
      status: metaResult.Item?.status ?? "COMPLETED",
      approved: Boolean(activeResult.approved),
      confidence: activeResult.confidence ?? "medium",
      s3Key: activeResult.s3Key ?? null,
      recipe: parsedRecipe,
      transcript: transcriptResult.Item
        ? {
            s3Key: transcriptResult.Item.s3Key,
            language: transcriptResult.Item.language,
            status: transcriptResult.Item.status,
          }
        : null,
      updatedAt: activeResult.updatedAt ?? activeResult.reviewedAt ?? null,
    });
  } catch (error) {
    console.error("Could not fetch recipe details.", error);
    return jsonResponse(500, { message: "Could not load recipe." });
  }
};
