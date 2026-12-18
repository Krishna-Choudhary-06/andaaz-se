import {
  DynamoDBClient,
  TransactionCanceledException,
} from "@aws-sdk/client-dynamodb";
import {
  DynamoDBDocumentClient,
  TransactWriteCommand,
} from "@aws-sdk/lib-dynamodb";
import type { APIGatewayProxyHandlerV2 } from "aws-lambda";
import { jsonResponse } from "./http";
import {
  isCreateRecipeRequest,
  parseJsonBody,
} from "../validators/recipe-request";

let documentClient: DynamoDBDocumentClient | undefined;

function getDocumentClient(): DynamoDBDocumentClient {
  if (!documentClient) {
    const region = process.env.AWS_REGION;
    if (!region) {
      throw new Error("AWS_REGION is required to write recipe records.");
    }
    documentClient = DynamoDBDocumentClient.from(new DynamoDBClient({ region }));
  }
  return documentClient;
}

export const handler: APIGatewayProxyHandlerV2 = async (event) => {
  const parsedBody = parseJsonBody(event);
  if (!parsedBody.ok) {
    return jsonResponse(400, { message: parsedBody.message });
  }
  if (!isCreateRecipeRequest(parsedBody.value)) {
    return jsonResponse(400, {
      message:
        "Provide valid userId, recipeId, title, and the matching uploads/{userId}/{recipeId}.mp4 objectKey.",
    });
  }

  const tableName = process.env.TABLE_NAME;
  if (!tableName) {
    console.error("TABLE_NAME is not configured.");
    return jsonResponse(500, { message: "The recipe service is not configured." });
  }

  const { userId, recipeId, objectKey } = parsedBody.value;
  const title = parsedBody.value.title.trim();
  const recipePK = `RECIPE#${recipeId}`;
  const createdAt = new Date().toISOString();

  try {
    await getDocumentClient().send(
      new TransactWriteCommand({
        TransactItems: [
          {
            Put: {
              TableName: tableName,
              Item: {
                PK: `USER#${userId}`,
                SK: `RECIPE#${recipeId}`,
                entityType: "USER_RECIPE",
                recipeId,
                title,
                objectKey,
                createdAt,
              },
              ConditionExpression: "attribute_not_exists(PK) AND attribute_not_exists(SK)",
            },
          },
          {
            Put: {
              TableName: tableName,
              Item: {
                PK: recipePK,
                SK: "META",
                entityType: "RECIPE",
                userId,
                recipeId,
                title,
                objectKey,
                status: "UPLOADED",
                createdAt,
              },
              ConditionExpression: "attribute_not_exists(PK) AND attribute_not_exists(SK)",
            },
          },
          {
            Put: {
              TableName: tableName,
              Item: {
                PK: recipePK,
                SK: "JOB#J001",
                entityType: "JOB",
                jobId: "J001",
                status: "PENDING",
                createdAt,
              },
              ConditionExpression: "attribute_not_exists(PK) AND attribute_not_exists(SK)",
            },
          },
        ],
      }),
    );

    return jsonResponse(201, { recipeId, status: "UPLOADED" });
  } catch (error) {
    if (error instanceof TransactionCanceledException) {
      return jsonResponse(409, {
        message: "The recipe could not be created because its identifiers already exist.",
      });
    }
    console.error("Could not write recipe records to DynamoDB.", error);
    return jsonResponse(500, { message: "Could not save the recipe record." });
  }
};
