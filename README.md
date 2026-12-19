# andaaz-se

Andaaz Se turns cooking videos into structured, human-verified recipes while
preserving spoken cultural expressions (`thoda sa`, `swad anusar`, `jab color badal jaye`)
instead of inventing measurements.

## Architecture Flow

1. **Direct S3 Upload & Job Registration (`apps/web/app/upload`, `services/api`)**
   - `POST /recipes/upload-url` returns a 5-minute presigned S3 `PUT` URL for `uploads/{userId}/{recipeId}.mp4`.
   - The browser `PUT`s the `.mp4` directly to the private S3 bucket (`andaaz-se-uploads-${AWS::AccountId}`).
   - `POST /recipes` atomically writes `USER#{userId}` / `RECIPE#{recipeId}`, `RECIPE#{recipeId}` / `META`, and `RECIPE#{recipeId}` / `JOB#J001` (`PENDING`) to `AndaazSeTable`.
2. **Async Step Functions Pipeline (`infrastructure/template.yaml`)**
   - **Audio Branch (`services/media-worker/src/audio`)**: FFmpeg extracts 16kHz mono `.wav` (`audio/{recipe_id}.wav`), starts an async Amazon Transcribe job (`hi-IN` or Hinglish toggle), and polls until `COMPLETED`, writing `TRANSCRIPT#V01`.
   - **Vision Branch (`services/media-worker/src/frames`)**: FFmpeg extracts 1 JPEG every 5 seconds (`frames/{recipe_id}/{seconds:06d}.jpg`), runs batched multimodal vision analysis (Bedrock `converse` or local `mock` provider), caches output at `visual-analysis/{recipe_id}.json`, and writes `FRAME#F001+` references.
   - **Recipe Agent (`services/agent/src`)**: A single Strands `Agent` with 6 `@tool` functions aligns speech + visual cues, validates strictly against the `Recipe` Pydantic v2 schema, saves `recipes/{recipe_id}.json` in S3, and writes `RESULT#V01` to `AndaazSeTable`.
   - **Completion**: Step Functions updates `JOB#J001` to `COMPLETED` (or `FAILED` with error details on failure).
3. **Jobs & Human-Review UI (`apps/web/app/jobs`, `apps/web/app/recipes/[id]`)**
   - `GET /recipes/{id}/status` powers `/jobs` pipeline tracking (`UPLOADED` → `PROCESSING` → `COMPLETED` / `FAILED`).
   - `GET /recipes/{id}` and `POST /recipes/{id}/review` power `/recipes/[id]`, displaying ingredients with confidence badges, clickable timestamps + visual cues, highlighted `uncertain_details`, original transcript, and Edit & Approve (`RESULT#V02`).

## Local Setup & Verification

1. **Install JavaScript workspaces**:
   ```powershell
   npm install
   ```
2. **Run API & Web checks**:
   ```powershell
   npm test
   npm run typecheck
   npm run build:api
   npm run build
   ```
3. **Run Python unit & FFmpeg tests**:
   ```powershell
   python -m pytest services/media-worker/tests -v
   python -m pytest services/agent/tests -v
   ```
4. **Run the 5-scenario evaluation & hallucination suite**:
   ```powershell
   python services/agent/tests/eval_pipeline.py
   ```
5. **Run the Next.js UI locally (mock mode when `NEXT_PUBLIC_API_BASE_URL` is unset)**:
   ```powershell
   npm run dev
   ```
   Visit `http://localhost:3000/upload`, `http://localhost:3000/jobs`, and `http://localhost:3000/recipes/R001`.

## Evaluation Summary

[eval_pipeline.py](services/agent/tests/eval_pipeline.py) evaluates 5 mock/sample scenarios in `data/sample-transcripts/`:
- `EVAL_HINDI`: Hindi cooking instructions (Jeera Aloo)
- `EVAL_HINGLISH`: Hinglish code-switched instructions (Adrak Masala Chai)
- `EVAL_VAGUE`: Vague quantities (`thoda sa`, `swad anusar`, `andaaz se`)
- `EVAL_PAUSES`: Pauses and repeated explanations
- `EVAL_VISUAL`: Visual-only cues clarifying spoken steps

Each scenario is scored on Pydantic `Recipe` schema validity, expected ingredient extraction, timestamp + visual-cue alignment, and zero fabricated numeric measurements for vague phrases.

## SAM Build & Deploy (Windows + Docker)

On Windows, build with `--use-container` (Docker Desktop running) so Python dependencies resolve for Linux `x86_64`:

```powershell
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:SAM_CLI_TELEMETRY = "0"
sam build --template-file infrastructure/template.yaml --use-container
```

Deploy to your allowed AWS region (e.g., `ap-southeast-2`) using a deployment bucket you own:

```powershell
sam deploy --template-file .aws-sam/build/template.yaml --stack-name andaaz-se --region ap-southeast-2 --s3-bucket andaaz-se-sam-deploy-950904228838 --capabilities CAPABILITY_IAM
```

## Security & Cost Hardening

- **S3 Lifecycle & Encryption**: `VideoBucket` blocks all public access, enforces TLS, logs access to `AccessLogsBucket` (90-day expiry), and expires temporary `tmp/`, `audio/`, and `frames/` prefixes after 7 days.
- **Log Retention**: All 9 Lambda CloudWatch log groups use `RetentionInDays: 7`.
- **Least-Privilege IAM**: Every role scopes S3 prefixes, DynamoDB table ARNs, Transcribe job prefixes, Bedrock model ARNs, and Step Functions Lambda ARNs with zero `Resource: "*"` wildcards.
- **Auth Note**: The demo HTTP API has no Cognito/JWT authorizer yet; add `Auth.DefaultAuthorizer` before exposing to public users.
