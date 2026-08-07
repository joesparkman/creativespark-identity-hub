import json
import boto3
import os
import logging
import traceback
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

rekognition = boto3.client('rekognition')
dynamodb = boto3.resource('dynamodb')

DYNAMODB_TABLE_NAME = os.environ['DYNAMODB_TABLE_NAME']
S3_BUCKET_NAME = os.environ['S3_BUCKET_NAME']

def update_verification_ledger(user_id: str, status: str, similarity: str, error_message: str | None = None):
    table = dynamodb.Table(DYNAMODB_TABLE_NAME)
    item = {
        'UserId': user_id,
        'VerificationStatus': status,
        'status': 'PROCESSED' if status == 'VERIFIED' else 'FAILED',
        'verified': status == 'VERIFIED',
        'SimilarityScore': similarity
    }
    if error_message:
        item['ErrorMessage'] = error_message[:500]

    table.put_item(Item=item)
    logger.info(f"Ledger updated for {user_id}: {status}")

def lambda_handler(event, context):
    logger.info("--- VERIFY WORKER V2 STARTED ---")
    logger.info(f"Event: {json.dumps(event)}")

    user_id = event.get('user_id', 'unknown')

    try:
        id_key = event.get('id_key', f"unzipped/{user_id}_id.png")
        selfie_key = event.get('selfie_key', f"unzipped/{user_id}_selfie.png")

        rek_response = rekognition.compare_faces(
            SourceImage={'S3Object': {'Bucket': S3_BUCKET_NAME, 'Name': id_key}},
            TargetImage={'S3Object': {'Bucket': S3_BUCKET_NAME, 'Name': selfie_key}},
            SimilarityThreshold=70.0
        )  # <-- closing paren was missing in original

        logger.info(f"Rekognition response: {json.dumps(rek_response)}")
        face_matches = rek_response.get('FaceMatches', [])

        if face_matches:
            similarity_score = face_matches[0]['Similarity']
            logger.info(f"Match found! Confidence: {similarity_score:.2f}%")
            update_verification_ledger(user_id, "VERIFIED", f"{similarity_score:.2f}")
            return {"status": "SUCCESS", "similarity": similarity_score}
        else:
            
            logger.warning("No face match found.")
            update_verification_ledger(user_id, "REJECTED", "0.0")
            return {"status": "REJECTED"}

    except ClientError as e:
        logger.error(f"Rekognition client error:\n{traceback.format_exc()}")
        error_code = e.response.get('Error', {}).get('Code', 'ClientError')
        error_message = e.response.get('Error', {}).get('Message', str(e))
        update_verification_ledger(user_id, "ERROR", "0.0", f"{error_code}: {error_message}")
        return {"status": "ERROR", "message": error_message}

    except Exception as e:
        logger.error(f"Verify worker crash:\n{traceback.format_exc()}")
        update_verification_ledger(user_id, "ERROR", "0.0", str(e))
        return {"status": "ERROR", "message": str(e)}