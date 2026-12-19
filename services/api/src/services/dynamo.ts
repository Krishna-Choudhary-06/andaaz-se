import { DynamoDBClient } from "@aws-sdk/client-dynamodb";
import { DynamoDBDocumentClient } from "@aws-sdk/lib-dynamodb";

let documentClient: DynamoDBDocumentClient | undefined;

export function getDocumentClient(): DynamoDBDocumentClient {
  if (!documentClient) {
    const region = process.env.AWS_REGION;
    if (!region) {
      throw new Error("AWS_REGION is required to access DynamoDB.");
    }
    documentClient = DynamoDBDocumentClient.from(new DynamoDBClient({ region }));
  }
  return documentClient;
}
