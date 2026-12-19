import { StartExecutionCommand } from "@aws-sdk/client-sfn";
import { TransactWriteCommand, UpdateCommand } from "@aws-sdk/lib-dynamodb";
import type { APIGatewayProxyEventV2, Context } from "aws-lambda";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createCreateRecipeHandler } from "./create-recipe";

function makeEvent(body: Record<string, unknown>): APIGatewayProxyEventV2 {
  return {
    version: "2.0",
    routeKey: "POST /recipes",
    rawPath: "/recipes",
    rawQueryString: "",
    headers: { "content-type": "application/json" },
    requestContext: {} as APIGatewayProxyEventV2["requestContext"],
    body: JSON.stringify(body),
    isBase64Encoded: false,
  };
}

describe("create-recipe handler", () => {
  const originalEnv = { ...process.env };

  beforeEach(() => {
    process.env.TABLE_NAME = "AndaazSeTable";
    process.env.UPLOADS_BUCKET = "andaaz-se-uploads-123456789012";
    process.env.TRANSCRIBE_LANGUAGE_CODE = "hi-IN";
  });

  afterEach(() => {
    process.env = { ...originalEnv };
    vi.restoreAllMocks();
  });

  it("writes DynamoDB records and skips Step Functions when STATE_MACHINE_ARN is unset", async () => {
    delete process.env.STATE_MACHINE_ARN;
    const docSend = vi.fn().mockResolvedValue({});
    const sfnSend = vi.fn();

    const handler = createCreateRecipeHandler({
      docClient: { send: docSend } as never,
      sfnClient: { send: sfnSend } as never,
    });

    const res = await handler(
      makeEvent({
        userId: "U001",
        recipeId: "R001",
        objectKey: "uploads/U001/R001.mp4",
        title: "Gajar Halwa",
      }),
      {} as Context,
      () => {},
    );

    expect(docSend).toHaveBeenCalledTimes(1);
    expect(docSend.mock.calls[0][0]).toBeInstanceOf(TransactWriteCommand);
    expect(sfnSend).not.toHaveBeenCalled();
    expect(res).toMatchObject({ statusCode: 201 });
  });

  it("starts Step Functions execution with expected payload when STATE_MACHINE_ARN is set", async () => {
    process.env.STATE_MACHINE_ARN =
      "arn:aws:states:ap-southeast-2:123456789012:stateMachine:andaaz-se-recipe-pipeline";

    const docSend = vi.fn().mockResolvedValue({});
    const sfnSend = vi.fn().mockResolvedValue({
      executionArn:
        "arn:aws:states:ap-southeast-2:123456789012:execution:andaaz-se-recipe-pipeline:recipe-R001-1",
    });

    const handler = createCreateRecipeHandler({
      docClient: { send: docSend } as never,
      sfnClient: { send: sfnSend } as never,
    });

    const res = await handler(
      makeEvent({
        userId: "U001",
        recipeId: "R001",
        objectKey: "uploads/U001/R001.mp4",
        title: "Gajar Halwa",
      }),
      {} as Context,
      () => {},
    );

    expect(sfnSend).toHaveBeenCalledTimes(1);
    expect(docSend).toHaveBeenCalledTimes(2);
    expect(docSend.mock.calls[1][0]).toBeInstanceOf(UpdateCommand);
    const cmd = sfnSend.mock.calls[0][0];
    expect(cmd).toBeInstanceOf(StartExecutionCommand);
    expect(cmd.input.stateMachineArn).toBe(process.env.STATE_MACHINE_ARN);
    expect(cmd.input.name).toMatch(/^recipe-R001-/);
    expect(JSON.parse(cmd.input.input)).toEqual({
      recipeId: "R001",
      userId: "U001",
      s3Key: "uploads/U001/R001.mp4",
      objectKey: "uploads/U001/R001.mp4",
      language: "hi-IN",
      bucketName: "andaaz-se-uploads-123456789012",
      bucket: "andaaz-se-uploads-123456789012",
    });
    expect(res).toMatchObject({ statusCode: 201 });
  });

  it("marks JOB#J001 as FAILED and returns 500 if StartExecution fails", async () => {
    process.env.STATE_MACHINE_ARN =
      "arn:aws:states:ap-southeast-2:123456789012:stateMachine:andaaz-se-recipe-pipeline";

    const docSend = vi.fn().mockResolvedValue({});
    const sfnSend = vi.fn().mockRejectedValue(new Error("SFN unavailable"));
    vi.spyOn(console, "error").mockImplementation(() => {});

    const handler = createCreateRecipeHandler({
      docClient: { send: docSend } as never,
      sfnClient: { send: sfnSend } as never,
    });

    const res = await handler(
      makeEvent({
        userId: "U001",
        recipeId: "R001",
        objectKey: "uploads/U001/R001.mp4",
        title: "Gajar Halwa",
      }),
      {} as Context,
      () => {},
    );

    expect(docSend).toHaveBeenCalledTimes(2);
    expect(docSend.mock.calls[1][0]).toBeInstanceOf(UpdateCommand);
    expect(res).toMatchObject({ statusCode: 500 });
  });
});
