CreativeSpark Identity Verification Hub

A serverless biometric identity verification pipeline on AWS. The system accepts an ID image and a selfie, compares faces with Amazon Rekognition, and stores verification state in DynamoDB.

Architecture Overview

- Upload Subservice (API Lambda):
	- Exposes POST /upload.
	- Accepts base64 image payloads.
	- Stores images in S3.
	- Triggers the verification worker asynchronously after selfie upload.
- Verification Worker (Background Lambda):
	- Calls Rekognition CompareFaces.
	- Writes verification status and similarity score to DynamoDB.

Key Technologies

- Compute: AWS Lambda (Python 3.13)
- Storage: Amazon S3 and Amazon DynamoDB
- AI/ML: Amazon Rekognition
- Secrets: AWS Secrets Manager
- Infrastructure as Code: AWS SAM

AWS Resources (SAM)

The SAM template provisions:

- One encrypted S3 bucket for uploaded images.
- One DynamoDB table (creativespark-onboarding-users).
- One Secrets Manager secret for API auth token.
- API Gateway with route POST /upload.
- API Gateway stage throttling (burst/rate limits).
- AWS WAF v2 Web ACL (managed common protections, known bad input protections, and IP rate limiting).
	- Note: The managed SizeRestrictions_BODY sub-rule is set to Count because /upload accepts large base64 image payloads.
- Two Lambda functions:
	- cs-upload-subservice
	- cs-verify-worker

Environment Variables Used by Lambda

These are configured by template.yaml under Globals and do not need to be manually added when deploying with SAM:

- S3_BUCKET_NAME
- DYNAMODB_TABLE_NAME
- VERIFY_WORKER_FUNCTION
- AUTH_TOKEN_SECRET_ARN

Authentication Model

- Clients first request INIT_SESSION with user_id.
- The backend issues a short-lived signed session_token (5 minute TTL).
- UPLOAD_ID, UPLOAD, and STATUS require session_token in request bodies.
- Tokens are validated server-side with an HMAC signature derived from the Secrets Manager secret.
- Temporary rollout compatibility: static token fallback can be enabled only with ALLOW_LEGACY_STATIC_TOKEN=true. Secure default is disabled.

API Contract

Endpoint

- POST /upload

Supported actions

- INIT_SESSION
	- Required fields: user_id
	- Returns: session_token, expires_in

- UPLOAD_ID
	- Required fields: session_token, user_id, id_image_base64
- UPLOAD
	- Required fields: session_token, user_id, selfie_image_base64
	- Triggers async verify worker
- STATUS
	- Required fields: session_token, user_id
	- Returns status and similarity

Notes

- user_id must match regex ^[a-zA-Z0-9_\-]{3,64}$.
- CORS is currently restricted to https://app.joesparkman.com.
- If Rekognition processing fails, the worker writes a terminal ERROR status to DynamoDB to avoid indefinite PENDING states.

Frontend Configuration

Current frontend settings are split across two files:

- frontend/config.js
	- Set APP_CONFIG.API_URL to your deployed SAM API base URL (for example: https://<api-id>.execute-api.<region>.amazonaws.com/Prod)
- frontend/index.html
	- The app automatically requests a short-lived session token from the backend before upload.

Important security note: short-lived tokens reduce exposure, but browser-visible tokens are still bearer credentials. For production, add user authentication and issue scoped server-side sessions.

Deployment

Prerequisites:

- AWS CLI installed and configured (aws configure)
- AWS SAM CLI installed

Deploy:

```bash
sam build
sam deploy --guided
```

After deployment:

- Copy the output ApiEndpoint value.
- Update frontend/config.js API_URL.
- Ensure the Secrets Manager secret contains the signing secret used by the session token system.

Security tuning knobs (template parameters):

- ApiThrottleBurstLimit (default: 40)
- ApiThrottleRateLimit (default: 20)
- WafRateLimitPerIp (default: 1200 requests per 5 minutes)

Local/Integration Test Script

upload_subservice/test_api.py reads these local environment variables:

- API_URL

Security and Repository Hygiene

- .env is ignored in .gitignore.
- Do not commit secrets or real tokens.