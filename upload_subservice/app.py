import json
import boto3
import os
import base64
import logging
import re
import time
import hmac
import hashlib

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3_client = boto3.client('s3')
lambda_client = boto3.client('lambda')
dynamodb = boto3.resource('dynamodb')
secrets_client = boto3.client('secretsmanager')

S3_BUCKET_NAME = os.environ['S3_BUCKET_NAME']
DYNAMODB_TABLE_NAME = os.environ['DYNAMODB_TABLE_NAME']
VERIFY_WORKER_FUNCTION = os.environ['VERIFY_WORKER_FUNCTION']
AUTH_TOKEN_SECRET_ARN = os.environ['AUTH_TOKEN_SECRET_ARN']
ALLOW_LEGACY_STATIC_TOKEN = os.environ.get('ALLOW_LEGACY_STATIC_TOKEN', 'false').lower() == 'true'

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "https://app.joesparkman.com",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization"
}

VALID_ACTIONS = {"INIT_SESSION", "UPLOAD_ID", "UPLOAD", "STATUS"}


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode('utf-8').rstrip('=')


def _b64url_decode(value: str) -> bytes:
    padding = '=' * ((4 - len(value) % 4) % 4)
    return base64.urlsafe_b64decode(value + padding)

def get_auth_token():
    """Fetch auth token from Secrets Manager (cached per warm container)."""
    secret = secrets_client.get_secret_value(SecretId=AUTH_TOKEN_SECRET_ARN)
    return secret['SecretString']


def issue_session_token(user_id: str, signing_secret: str, ttl_seconds: int = 300) -> str:
    payload = {
        "uid": user_id,
        "exp": int(time.time()) + ttl_seconds,
        "v": 1
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(signing_secret.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(signature)}"


def validate_session_token(token: str, user_id: str, signing_secret: str) -> bool:
    try:
        token_parts = token.split('.')
        if len(token_parts) != 2:
            return False

        payload_b64, provided_sig_b64 = token_parts
        expected_sig = hmac.new(
            signing_secret.encode("utf-8"),
            payload_b64.encode("utf-8"),
            hashlib.sha256
        ).digest()
        expected_sig_b64 = _b64url_encode(expected_sig)

        if not hmac.compare_digest(provided_sig_b64, expected_sig_b64):
            return False

        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if payload.get("uid") != user_id:
            return False

        expiry = int(payload.get("exp", 0))
        return expiry >= int(time.time())
    except Exception:
        return False

def is_valid_user_id(user_id: str) -> bool:
    """Only allow alphanumeric, hyphens, underscores — prevents path traversal."""
    return bool(re.match(r'^[a-zA-Z0-9_\-]{3,64}$', user_id))

def build_response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body)
    }

def lambda_handler(event, context):
    http_method = (
        event.get('httpMethod') or
        event.get('requestContext', {}).get('http', {}).get('method', '')
    ).upper()

    if http_method == 'OPTIONS':
        return {"statusCode": 200, "headers": CORS_HEADERS, "body": ""}

    try:
        raw_body = event.get('body', '{}')
        body = json.loads(raw_body) if isinstance(raw_body, str) else raw_body

        action = body.get('action', 'UPLOAD').upper()
        session_token = body.get('session_token')
        user_id = body.get('user_id')

        # --- Input Validation ---
        if action not in VALID_ACTIONS:
            return build_response(400, {"status": "Error", "message": "Invalid action."})

        if not user_id or not is_valid_user_id(user_id):
            return build_response(400, {"status": "Error", "message": "Invalid or missing user_id."})

        # --- Session bootstrap route ---
        if action == 'INIT_SESSION':
            signing_secret = get_auth_token()
            short_lived_token = issue_session_token(user_id, signing_secret, ttl_seconds=300)
            return build_response(200, {
                "status": "Success",
                "session_token": short_lived_token,
                "expires_in": 300
            })

        # --- Auth Check via Secrets Manager ---
        if not session_token:
            return build_response(401, {"status": "Error", "message": "Unauthorized."})

        expected_token = get_auth_token()
        is_valid_short_token = validate_session_token(session_token, user_id, expected_token)
        is_valid_legacy_token = ALLOW_LEGACY_STATIC_TOKEN and (session_token == expected_token)

        if not (is_valid_short_token or is_valid_legacy_token):
            logger.warning(f"Unauthorized attempt for user_id: {user_id}")
            return build_response(401, {"status": "Error", "message": "Unauthorized."})

        # --- STATUS Route ---
        if action == 'STATUS':
            table = dynamodb.Table(DYNAMODB_TABLE_NAME)
            response = table.get_item(Key={'UserId': user_id})
            item = response.get('Item', {})
            result = {
                "status": item.get('VerificationStatus', 'PENDING'),
                "verified": item.get('VerificationStatus') == 'VERIFIED',
                "similarity": f"{item.get('SimilarityScore', '0.0')}%"
            }
            if item.get('ErrorMessage'):
                result['error_message'] = item['ErrorMessage']
            return build_response(200, result)

        # --- UPLOAD Route ---
        is_id_upload = action == 'UPLOAD_ID'
        image_field = 'id_image_base64' if is_id_upload else 'selfie_image_base64'
        target_key = f"unzipped/{user_id}_{'id' if is_id_upload else 'selfie'}.png"
        image_data = body.get(image_field)

        if not image_data:
            return build_response(400, {"status": "Error", "message": f"Missing field: {image_field}"})

        if "," in image_data:
            image_data = image_data.split(",")[1]
        image_data = image_data.strip().replace(" ", "+")
        padding = "=" * ((4 - len(image_data) % 4) % 4)
        image_bytes = base64.b64decode(image_data + padding, validate=False)

        s3_client.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=target_key,
            Body=image_bytes,
            ContentType='image/png',
            ServerSideEncryption='AES256'
        )
        logger.info(f"Uploaded {target_key} to S3 for user {user_id}")

        if not is_id_upload:
            lambda_client.invoke(
                FunctionName=VERIFY_WORKER_FUNCTION,
                InvocationType='Event',
                Payload=json.dumps({
                    "user_id": user_id,
                    "id_key": f"unzipped/{user_id}_id.png",
                    "selfie_key": target_key
                })
            )
            logger.info(f"Async verify worker triggered for {user_id}")

        return build_response(200, {"status": "Success", "message": "Asset uploaded successfully."})

    except Exception as e:
        logger.error(f"Unhandled exception: {e}", exc_info=True)
        return build_response(500, {"status": "Error", "message": "Internal server error."})