import { TransactionCanceledException } from "@aws-sdk/client-dynamodb";
import { SFNClient, StartExecutionCommand } from "@aws-sdk/client-sfn";
import {
  type DynamoDBDocumentClient,
  TransactWriteCommand,
  UpdateCommand,
} from "@aws-sdk/lib-dynamodb";
import type { APIGatewayProxyEventV2, APIGatewayProxyHandlerV2 } from "aws-lambda";
import { getDocumentClient } from "../services/dynamo";
import {
  isCreateRecipeRequest,
  parseJsonBody,
} from "../validators/recipe-request";
import { jsonResponse } from "./http";

let sfnClient: SFNClient | undefined;

function getSfnClient(): SFNClient {
  if (!sfnClient) {
    const region = process.env.AWS_REGION;
    sfnClient = region ? new SFNClient({ region }) : new SFNClient({});
  }
  return sfnClient;
}

export interface CreateRecipeDeps {
  docClient?: DynamoDBDocumentClient;
  sfnClient?: SFNClient;
}

export function createCreateRecipeHandler(
  deps: CreateRecipeDeps = {},
): APIGatewayProxyHandlerV2 {
  return async (event: APIGatewayProxyEventV2) => {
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

    const docClient = deps.docClient ?? getDocumentClient();
    const { userId, recipeId, objectKey } = parsedBody.value;
    const title = parsedBody.value.title.trim();
    const recipePK = `RECIPE#${recipeId}`;
    const createdAt = new Date().toISOString();

    try {
      await docClient.send(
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
    } catch (error) {
      if (error instanceof TransactionCanceledException) {
        return jsonResponse(409, {
          message: "The recipe could not be created because its identifiers already exist.",
        });
      }
      console.error("Could not write recipe records to DynamoDB.", error);
      return jsonResponse(500, { message: "Could not save the recipe record." });
    }

    const stateMachineArn = process.env.STATE_MACHINE_ARN?.trim();
    if (stateMachineArn) {
      const executionName = `recipe-${recipeId}-${Date.now()}`.slice(0, 80);
      const stepClient = deps.sfnClient ?? getSfnClient();
      const language = process.env.TRANSCRIBE_LANGUAGE_CODE ?? "hi-IN";
      const bucketName = process.env.UPLOADS_BUCKET ?? "";

      try {
        const sfnResult = await stepClient.send(
          new StartExecutionCommand({
            stateMachineArn,
            name: executionName,
            input: JSON.stringify({
              recipeId,
              userId,
              s3Key: objectKey,
              objectKey,
              language,
              bucketName,
              bucket: bucketName,
            }),
          }),
        );

        await docClient.send(
          new UpdateCommand({
            TableName: tableName,
            Key: { PK: recipePK, SK: "JOB#J001" },
            UpdateExpression:
              "SET #status = :status, executionArn = :executionArn, updatedAt = :updatedAt",
            ExpressionAttributeNames: { "#status": "status" },
            ExpressionAttributeValues: {
              ":status": "PROCESSING",
              ":executionArn": sfnResult.executionArn ?? "",
              ":updatedAt": new Date().toISOString(),
            },
          }),
        );

        return jsonResponse(201, {
          recipeId,
          status: "PROCESSING",
          executionArn: sfnResult.executionArn ?? null,
        });
      } catch (error) {
        console.error(
          JSON.stringify({
            level: "error",
            message: "Failed to start Step Functions execution.",
            recipeId,
            stateMachineArn,
            error: error instanceof Error ? error.message : String(error),
          }),
        );

        try {
          await docClient.send(
            new UpdateCommand({
              TableName: tableName,
              Key: { PK: recipePK, SK: "JOB#J001" },
              UpdateExpression:
                "SET #status = :status, #error = :error, updatedAt = :updatedAt",
              ExpressionAttributeNames: { "#status": "status", "#error": "error" },
              ExpressionAttributeValues: {
                ":status": "FAILED",
                ":error":
                  error instanceof Error
                    ? error.message
                    : "Failed to start pipeline execution.",
                ":updatedAt": new Date().toISOString(),
              },
            }),
          );
        } catch (updateError) {
          console.error("Failed to mark JOB#J001 as FAILED.", updateError);
        }

        return jsonResponse(500, {
          message: "Recipe was saved, but the processing pipeline could not be started.",
        });
      }
    }

    return jsonResponse(201, { recipeId, status: "UPLOADED" });
  };
}

export const handler: APIGatewayProxyHandlerV2 = createCreateRecipeHandler();
