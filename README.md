# andaaz-se

Andaaz Se turns cooking videos into recipes. Feature 1 uploads videos directly
from the browser to a private S3 bucket and creates the recipe, metadata, and
pending job records in DynamoDB.

## Local setup

1. Install the JavaScript workspaces:

   ```sh
   npm install
   ```

2. Deploy the API and infrastructure from an AWS account:

   ```sh
   npm run sam:build
   sam deploy --guided --template-file .aws-sam/build/template.yaml
   ```

   The stack outputs `ApiBaseUrl`, `UploadBucketName`, and
   `DynamoDBTableName`. Set `WebOrigin` to the exact web-app origin when it is
   hosted somewhere other than `http://localhost:3000`.

3. Copy `apps/web/.env.example` to `apps/web/.env.local` and set
   `NEXT_PUBLIC_API_BASE_URL` to the stack's `ApiBaseUrl`.

4. Start the web app:

   ```sh
   npm run dev
   ```

   Visit `http://localhost:3000/upload`.

Run `npm test`, `npm run typecheck`, `npm run build:api`, and `npm run build`
to verify the application.

## Upload flow

- `POST /recipes/upload-url` accepts a `userId` and `recipeId`, then returns a
  five-minute presigned PUT URL for `uploads/{userId}/{recipeId}.mp4`.
- The browser PUTs the MP4 directly to S3 using the signed `video/mp4` content
  type; AWS credentials never enter the web app.
- `POST /recipes` validates the matching object key and atomically writes
  `USER#U001 / RECIPE#R001`, `RECIPE#R001 / META`, and
  `RECIPE#R001 / JOB#J001`-shaped records to the `PK`/`SK` table.

## Security and operations

The demo API currently has no authentication. Its `userId` is client-supplied,
so add a JWT authorizer (and derive the user ID from the verified claims) before
making it available to public users. CORS only controls browser access; it does
not authenticate callers. Presigned URLs are bearer credentials and should not
be logged or shared.

The bucket blocks public access, disables ACLs, encrypts objects at rest, uses
versioning, and rejects non-TLS requests. The bucket name includes the AWS
account ID to avoid S3's global-name collision. The table name defaults to
`AndaazSeTable` and can be overridden when deploying another copy. Both data
resources are retained when the stack is deleted or replaced.

For production observability, enable S3 server access logging, CloudTrail data
events for the upload bucket, and S3 CloudWatch request metrics. S3 storage,
PUT requests, DynamoDB on-demand writes, and retained/versioned data can incur
ongoing charges; review [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/)
and DynamoDB pricing for the deployment Region.