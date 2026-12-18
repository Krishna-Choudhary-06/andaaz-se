import { PutObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import type { APIGatewayProxyHandlerV2 } from "aws-lambda";
import { jsonResponse } from "./http";
import {
  isUploadUrlRequest,
  objectKeyForRecipe,
  parseJsonBody,
} from "../validators/recipe-request";

let s3Client: S3Client | undefined;

function getS3Client(): S3Client {
  if (!s3Client) {
    const region = process.env.AWS_REGION;
    if (!region) {
      throw new Error("AWS_REGION is required to sign S3 upload URLs.");
    }
    s3Client = new S3Client({ region });
  }
  return s3Client;
}

export const handler: APIGatewayProxyHandlerV2 = async (event) => {
  const parsedBody = parseJsonBody(event);
  if (!parsedBody.ok) {
    return jsonResponse(400, { message: parsedBody.message });
  }
  if (!isUploadUrlRequest(parsedBody.value)) {
    return jsonResponse(400, {
      message: "userId and recipeId must be 1-64 letters, numbers, underscores, or hyphens.",
    });
  }

  const bucketName = process.env.UPLOADS_BUCKET;
  if (!bucketName) {
    console.error("UPLOADS_BUCKET is not configured.");
    return jsonResponse(500, { message: "The upload service is not configured." });
  }

  const objectKey = objectKeyForRecipe(
    parsedBody.value.userId,
    parsedBody.value.recipeId,
  );

  try {
    const uploadUrl = await getSignedUrl(
      getS3Client(),
      new PutObjectCommand({
        Bucket: bucketName,
        Key: objectKey,
        ContentType: "video/mp4",
      }),
      { expiresIn: 300 },
    );

    return jsonResponse(200, { uploadUrl, objectKey, expiresIn: 300 });
  } catch (error) {
    console.error("Could not create a presigned video upload URL.", error);
    return jsonResponse(500, { message: "Could not create an upload URL." });
  }
};
