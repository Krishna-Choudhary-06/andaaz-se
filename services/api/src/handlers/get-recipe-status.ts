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
    return jsonResponse(500, { message: "The status service is not configured." });
  }

  try {
    const client = getDocumentClient();
    const [jobResult, metaResult] = await Promise.all([
      client.send(
        new GetCommand({
          TableName: tableName,
          Key: { PK: `RECIPE#${recipeId}`, SK: "JOB#J001" },
        }),
      ),
      client.send(
        new GetCommand({
          TableName: tableName,
          Key: { PK: `RECIPE#${recipeId}`, SK: "META" },
        }),
      ),
    ]);

    if (!jobResult.Item) {
      return jsonResponse(404, { message: `No job found for recipe ${recipeId}.` });
    }

    return jsonResponse(200, {
      recipeId,
      jobId: jobResult.Item.jobId ?? "J001",
      title: metaResult.Item?.title ?? `Recipe ${recipeId}`,
      status: jobResult.Item.status ?? "PENDING",
      recipeStatus: metaResult.Item?.status ?? "UPLOADED",
      error: jobResult.Item.error ?? null,
      createdAt: jobResult.Item.createdAt ?? null,
      updatedAt: jobResult.Item.updatedAt ?? jobResult.Item.createdAt ?? null,
    });
  } catch (error) {
    console.error("Could not fetch recipe job status.", error);
    return jsonResponse(500, { message: "Could not fetch job status." });
  }
};
