import { TransactionCanceledException } from "@aws-sdk/client-dynamodb";
import { TransactWriteCommand } from "@aws-sdk/lib-dynamodb";
import type { APIGatewayProxyHandlerV2 } from "aws-lambda";
import { getDocumentClient } from "../services/dynamo";
import {
  isIdentifier,
  isReviewRecipeRequest,
  parseJsonBody,
} from "../validators/recipe-request";
import { jsonResponse } from "./http";

export const handler: APIGatewayProxyHandlerV2 = async (event) => {
  const recipeId = event.pathParameters?.id;
  if (!isIdentifier(recipeId)) {
    return jsonResponse(400, { message: "Provide a valid recipe ID." });
  }

  const parsedBody = parseJsonBody(event);
  if (!parsedBody.ok) {
    return jsonResponse(400, { message: parsedBody.message });
  }
  if (!isReviewRecipeRequest(parsedBody.value)) {
    return jsonResponse(400, {
      message: "Provide valid title, ingredients, steps, and uncertain_details.",
    });
  }

  const tableName = process.env.TABLE_NAME;
  if (!tableName) {
    console.error("TABLE_NAME is not configured.");
    return jsonResponse(500, { message: "The review service is not configured." });
  }

  const approved = Boolean(parsedBody.value.approved);
  const nextStatus = approved ? "APPROVED" : "REVIEWED";
  const now = new Date().toISOString();
  const recipePK = `RECIPE#${recipeId}`;
  const serializedRecipe = JSON.stringify({
    title: parsedBody.value.title.trim(),
    ingredients: parsedBody.value.ingredients,
    steps: parsedBody.value.steps,
    uncertain_details: parsedBody.value.uncertain_details,
  });

  try {
    await getDocumentClient().send(
      new TransactWriteCommand({
        TransactItems: [
          {
            Put: {
              TableName: tableName,
              Item: {
                PK: recipePK,
                SK: "RESULT#V02",
                entityType: "RECIPE_RESULT",
                recipeId,
                recipeJson: serializedRecipe,
                approved,
                confidence: approved ? "high" : "medium",
                reviewedAt: now,
                updatedAt: now,
              },
            },
          },
          {
            Update: {
              TableName: tableName,
              Key: { PK: recipePK, SK: "META" },
              ConditionExpression: "attribute_exists(PK) AND attribute_exists(SK)",
              UpdateExpression: "SET #status = :status, title = :title, updatedAt = :updatedAt",
              ExpressionAttributeNames: { "#status": "status" },
              ExpressionAttributeValues: {
                ":status": nextStatus,
                ":title": parsedBody.value.title.trim(),
                ":updatedAt": now,
              },
            },
          },
        ],
      }),
    );

    return jsonResponse(200, {
      recipeId,
      version: "V02",
      status: nextStatus,
      approved,
      updatedAt: now,
    });
  } catch (error) {
    if (error instanceof TransactionCanceledException) {
      return jsonResponse(404, {
        message: `Recipe ${recipeId} does not exist.`,
      });
    }
    console.error("Could not save recipe review.", error);
    return jsonResponse(500, { message: "Could not save recipe review." });
  }
};
