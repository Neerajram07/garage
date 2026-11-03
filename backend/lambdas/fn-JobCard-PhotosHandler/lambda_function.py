import boto3
import os
import json
import uuid
from datetime import datetime, timezone, timedelta
from email import message_from_bytes
from botocore.exceptions import ClientError

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-2'))
DYNAMODB_TABLE_NAME = os.environ.get('DYNAMODB_TABLE_NAME', 'JobCardData')
PHOTOS_BUCKET_NAME = os.environ.get('PHOTOS_BUCKET_NAME', 'motocult-jobcard-photos')

dynamodb = boto3.resource('dynamodb', region_name=REGION)
table = dynamodb.Table(DYNAMODB_TABLE_NAME)
s3_client = boto3.client('s3', region_name=REGION)

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'OPTIONS,GET,PUT,POST,DELETE',
    'Access-Control-Allow-Headers': 'Content-Type,Authorization,X-Amz-Date,X-Api-Key,X-Amz-Security-Token'
}

ALLOWED_VIEWS = {
    'front': 'Front',
    'back': 'Back',
    'left': 'Left-side',
    'right': 'Right-side'
}
REQUIRED_VIEWS = ['front', 'back', 'left', 'right']

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MiB limit
PRESIGNED_URL_EXPIRY_SECONDS = 3600  # 1 hour


def lambda_handler(event, context):
    """
    Handles Job Card Photos API:
      - PUT    /jobcards/{id}/photos/{view} -> Upload or replace photo (multipart/form-data or binary)
      - DELETE /jobcards/{id}/photos/{view} -> Remove a draft photo
      - POST   /jobcards/{id}/photos/{view}/upload-url -> Optional direct-to-S3 presigned PUT URL
      - POST   /jobcards/{id}/photos/{view}/complete   -> Complete direct-to-S3 upload
    """
    http_method = event.get('httpMethod', '').upper()
    if http_method == 'OPTIONS':
        return respond(200, {})

    try:
        # 1. Authenticate caller via Cognito JWT claims
        claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id')
        user_sub = claims.get('sub')

        if not workshop_id:
            return respond(401, {'error': 'Unauthorized: Missing workshop_id in token claims'})

        # 2. Extract path parameters
        path_params = event.get('pathParameters') or {}
        job_card_id = path_params.get('id') or path_params.get('jobCardId')
        view = (path_params.get('view') or '').strip().lower()

        if not job_card_id:
            return respond(400, {'error': 'Missing jobCardId in path'})

        if view not in ALLOWED_VIEWS:
            return respond(400, {
                'error': f"Invalid view '{view}'. Allowed views are: {list(ALLOWED_VIEWS.keys())}"
            })

        # 3. Route to corresponding handler
        resource_path = event.get('resource', '')
        if resource_path.endswith('/upload-url'):
            return handle_get_upload_url(workshop_id, job_card_id, view, event)
        elif resource_path.endswith('/complete'):
            return handle_complete_direct_upload(workshop_id, job_card_id, view, event)
        elif http_method == 'PUT':
            return handle_upload_or_replace_photo(workshop_id, job_card_id, view, user_sub, event)
        elif http_method == 'DELETE':
            return handle_delete_photo(workshop_id, job_card_id, view, user_sub, event)
        else:
            return respond(405, {'error': f'Method {http_method} not allowed'})

    except ClientError as e:
        print(f"AWS ClientError: {e}")
        return respond(500, {'error': f"Storage error: {e.response['Error']['Message']}"})
    except Exception as e:
        print(f"Unexpected error: {e}")
        return respond(500, {'error': f"Internal server error: {str(e)}"})


def handle_upload_or_replace_photo(workshop_id, job_card_id, view, user_sub, event):
    """
    PUT /jobcards/{jobCardId}/photos/{view}
    Uploads or replaces photo via multipart/form-data.
    """
    # 1. Fetch current job card to verify existence, tenant ownership, and previous photo
    job_card = get_job_card(workshop_id, job_card_id)
    if not job_card:
        return respond(404, {'error': 'Job card not found'})

    # 2. Extract file from request (multipart/form-data or binary payload)
    file_info = extract_file_from_event(event)
    if not file_info:
        return respond(400, {
            'error': "No file found in request. Please send multipart/form-data with a 'file' field."
        })

    file_bytes = file_info['data']
    file_name = file_info['filename'] or f"{view}.jpg"
    size_bytes = len(file_bytes)

    # 3. Validate file size (<= 10 MiB)
    if size_bytes > MAX_FILE_SIZE:
        return respond(400, {
            'error': f"File size ({size_bytes} bytes) exceeds maximum allowed size of 10 MiB."
        })
    if size_bytes == 0:
        return respond(400, {'error': 'Uploaded file is empty.'})

    # 4. Validate file content and detect real image MIME type via magic bytes
    detected_content_type, ext = detect_image_type(file_bytes)
    if not detected_content_type:
        return respond(400, {
            'error': 'Invalid image format. Allowed formats are JPEG, PNG, and WebP.'
        })

    # 5. Check if a photo already exists for this view
    existing_photos = job_card.get('photos')
    if not isinstance(existing_photos, dict):
        existing_photos = {}

    old_photo = existing_photos.get(view)
    old_s3_key = old_photo.get('s3Key') if isinstance(old_photo, dict) else None

    # 6. Generate new unique photo ID and S3 key
    photo_id = f"PHOTO-{uuid.uuid4().hex[:8].upper()}"
    new_s3_key = f"workshops/{workshop_id}/jobcards/{job_card_id}/{view}_{photo_id}.{ext}"

    # 7. Upload new file to S3
    s3_client.put_object(
        Bucket=PHOTOS_BUCKET_NAME,
        Key=new_s3_key,
        Body=file_bytes,
        ContentType=detected_content_type,
        Metadata={
            'workshop_id': workshop_id,
            'job_card_id': job_card_id,
            'view': view,
            'uploaded_by': user_sub or ''
        }
    )

    now = datetime.now(timezone.utc).isoformat()
    new_photo_record = {
        'id': photo_id,
        'fileName': file_name,
        'contentType': detected_content_type,
        'sizeBytes': size_bytes,
        's3Key': new_s3_key,
        'uploadedAt': now
    }

    # 8. Update DynamoDB record
    try:
        if 'photos' in job_card and isinstance(job_card['photos'], dict):
            table.update_item(
                Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
                UpdateExpression='SET photos.#view = :pdata, updated_at = :now',
                ExpressionAttributeNames={'#view': view},
                ExpressionAttributeValues={':pdata': new_photo_record, ':now': now}
            )
        else:
            table.update_item(
                Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
                UpdateExpression='SET photos = :photos_map, updated_at = :now',
                ExpressionAttributeValues={
                    ':photos_map': {view: new_photo_record},
                    ':now': now
                }
            )
    except Exception as ddb_err:
        # If DynamoDB update fails, delete new S3 file and retain old photo
        try:
            s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=new_s3_key)
        except Exception:
            pass
        raise ddb_err

    # 9. Clean up old S3 photo now that new upload and DB update succeeded
    if old_s3_key and old_s3_key != new_s3_key:
        try:
            s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=old_s3_key)
        except Exception as del_err:
            print(f"Warning: Failed to delete previous photo {old_s3_key}: {del_err}")

    # 10. Generate temporary signed image URL
    presigned_url = s3_client.generate_presigned_url(
        'get_object',
        Params={'Bucket': PHOTOS_BUCKET_NAME, 'Key': new_s3_key},
        ExpiresIn=PRESIGNED_URL_EXPIRY_SECONDS
    )
    url_expires_at = (datetime.now(timezone.utc) + timedelta(seconds=PRESIGNED_URL_EXPIRY_SECONDS)).isoformat()

    # 11. Calculate photosComplete and missingViews
    all_photos = dict(existing_photos)
    all_photos[view] = new_photo_record

    missing_views = [
        v for v in REQUIRED_VIEWS
        if not (all_photos.get(v) and all_photos.get(v).get('s3Key'))
    ]
    photos_complete = (len(missing_views) == 0)

    # 12. Return contract response
    return respond(200, {
        "job_card_id": job_card_id,
        "view": view,
        "photo": {
            "id": photo_id,
            "fileName": file_name,
            "contentType": detected_content_type,
            "sizeBytes": size_bytes,
            "url": presigned_url,
            "urlExpiresAt": url_expires_at,
            "uploadedAt": now
        },
        "photosComplete": photos_complete,
        "missingViews": missing_views
    })


def handle_delete_photo(workshop_id, job_card_id, view, user_sub, event):
    """
    DELETE /jobcards/{jobCardId}/photos/{view}
    Removes a draft photo. For posted cards, deletes are rejected (requires replacement).
    """
    job_card = get_job_card(workshop_id, job_card_id)
    if not job_card:
        return respond(404, {'error': 'Job card not found'})

    card_status = job_card.get('status', 'DRAFT')
    if card_status != 'DRAFT':
        return respond(400, {
            'error': f"Cannot delete photo from a posted job card (status: {card_status}). Photos on active job cards can only be replaced."
        })

    existing_photos = job_card.get('photos')
    if not isinstance(existing_photos, dict) or view not in existing_photos:
        # Already deleted or empty, return 204
        return {
            'statusCode': 204,
            'headers': HEADERS,
            'body': ''
        }

    photo_to_delete = existing_photos.get(view, {})
    s3_key = photo_to_delete.get('s3Key') if isinstance(photo_to_delete, dict) else None
    now = datetime.now(timezone.utc).isoformat()

    # Remove from DynamoDB
    table.update_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
        UpdateExpression='REMOVE photos.#view SET updated_at = :now',
        ExpressionAttributeNames={'#view': view},
        ExpressionAttributeValues={':now': now}
    )

    # Delete from S3
    if s3_key:
        try:
            s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=s3_key)
        except Exception as e:
            print(f"Warning: Failed to delete S3 object {s3_key}: {e}")

    return {
        'statusCode': 204,
        'headers': HEADERS,
        'body': ''
    }


def handle_get_upload_url(workshop_id, job_card_id, view, event):
    """
    POST /jobcards/{jobCardId}/photos/{view}/upload-url
    Direct-to-S3 presigned PUT URL generator to bypass API Gateway 10MB binary limit.
    """
    job_card = get_job_card(workshop_id, job_card_id)
    if not job_card:
        return respond(404, {'error': 'Job card not found'})

    body = json.loads(event.get('body', '{}')) if event.get('body') else {}
    file_name = body.get('fileName', f'{view}.jpg')
    content_type = body.get('contentType', 'image/jpeg')

    allowed_types = ['image/jpeg', 'image/png', 'image/webp']
    if content_type not in allowed_types:
        return respond(400, {'error': f"Invalid contentType. Allowed: {allowed_types}"})

    ext = 'jpg' if 'jpeg' in content_type else ('png' if 'png' in content_type else 'webp')
    photo_id = f"PHOTO-{uuid.uuid4().hex[:8].upper()}"
    s3_key = f"workshops/{workshop_id}/jobcards/{job_card_id}/{view}_{photo_id}.{ext}"

    # Generate presigned PUT URL (valid for 15 minutes)
    presigned_put_url = s3_client.generate_presigned_url(
        'put_object',
        Params={
            'Bucket': PHOTOS_BUCKET_NAME,
            'Key': s3_key,
            'ContentType': content_type
        },
        ExpiresIn=900
    )

    return respond(200, {
        "job_card_id": job_card_id,
        "view": view,
        "photoId": photo_id,
        "fileName": file_name,
        "contentType": content_type,
        "s3Key": s3_key,
        "uploadUrl": presigned_put_url,
        "expiresIn": 900
    })


def handle_complete_direct_upload(workshop_id, job_card_id, view, event):
    """
    POST /jobcards/{jobCardId}/photos/{view}/complete
    Verifies uploaded S3 object and attaches metadata to the job card.
    """
    job_card = get_job_card(workshop_id, job_card_id)
    if not job_card:
        return respond(404, {'error': 'Job card not found'})

    body = json.loads(event.get('body', '{}')) if event.get('body') else {}
    s3_key = body.get('s3Key')
    photo_id = body.get('photoId') or f"PHOTO-{uuid.uuid4().hex[:8].upper()}"
    file_name = body.get('fileName', f"{view}.jpg")

    if not s3_key:
        return respond(400, {'error': 'Missing s3Key in body'})

    # Verify object in S3
    head_resp = s3_client.head_object(Bucket=PHOTOS_BUCKET_NAME, Key=s3_key)
    size_bytes = head_resp.get('ContentLength', 0)
    content_type = head_resp.get('ContentType', 'image/jpeg')

    if size_bytes > MAX_FILE_SIZE:
        s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=s3_key)
        return respond(400, {'error': 'Uploaded file exceeds 10 MiB limit'})

    existing_photos = job_card.get('photos')
    if not isinstance(existing_photos, dict):
        existing_photos = {}
    old_photo = existing_photos.get(view)
    old_s3_key = old_photo.get('s3Key') if isinstance(old_photo, dict) else None

    now = datetime.now(timezone.utc).isoformat()
    new_photo_record = {
        'id': photo_id,
        'fileName': file_name,
        'contentType': content_type,
        'sizeBytes': size_bytes,
        's3Key': s3_key,
        'uploadedAt': now
    }

    if 'photos' in job_card and isinstance(job_card['photos'], dict):
        table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
            UpdateExpression='SET photos.#view = :pdata, updated_at = :now',
            ExpressionAttributeNames={'#view': view},
            ExpressionAttributeValues={':pdata': new_photo_record, ':now': now}
        )
    else:
        table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
            UpdateExpression='SET photos = :photos_map, updated_at = :now',
            ExpressionAttributeValues={
                ':photos_map': {view: new_photo_record},
                ':now': now
            }
        )

    if old_s3_key and old_s3_key != s3_key:
        try:
            s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=old_s3_key)
        except Exception:
            pass

    presigned_url = s3_client.generate_presigned_url(
        'get_object',
        Params={'Bucket': PHOTOS_BUCKET_NAME, 'Key': s3_key},
        ExpiresIn=PRESIGNED_URL_EXPIRY_SECONDS
    )
    url_expires_at = (datetime.now(timezone.utc) + timedelta(seconds=PRESIGNED_URL_EXPIRY_SECONDS)).isoformat()

    all_photos = dict(existing_photos)
    all_photos[view] = new_photo_record
    missing_views = [
        v for v in REQUIRED_VIEWS
        if not (all_photos.get(v) and all_photos.get(v).get('s3Key'))
    ]
    photos_complete = (len(missing_views) == 0)

    return respond(200, {
        "job_card_id": job_card_id,
        "view": view,
        "photo": {
            "id": photo_id,
            "fileName": file_name,
            "contentType": content_type,
            "sizeBytes": size_bytes,
            "url": presigned_url,
            "urlExpiresAt": url_expires_at,
            "uploadedAt": now
        },
        "photosComplete": photos_complete,
        "missingViews": missing_views
    })


def get_job_card(workshop_id, job_card_id):
    """Fetches job card by PK/SK."""
    response = table.get_item(
        Key={
            'PK': f'WORKSHOP#{workshop_id}',
            'SK': f'JOBCARD#{job_card_id}'
        }
    )
    return response.get('Item')


def detect_image_type(data: bytes):
    """Validates magic bytes for JPEG, PNG, and WebP."""
    if len(data) >= 3 and data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg', 'jpg'
    if len(data) >= 8 and data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png', 'png'
    if len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp', 'webp'
    return None, None


def extract_file_from_event(event):
    """
    Extracts binary file payload and metadata from multipart/form-data or binary body.
    """
    is_base64 = event.get('isBase64Encoded', False)
    raw_body = event.get('body', '')

    if is_base64:
        import base64
        body_bytes = base64.b64decode(raw_body)
    elif isinstance(raw_body, bytes):
        body_bytes = raw_body
    else:
        body_bytes = raw_body.encode('latin-1')

    # Find Content-Type header
    headers = event.get('headers') or {}
    content_type_header = ''
    for k, v in headers.items():
        if k.lower() == 'content-type':
            content_type_header = v
            break

    if not content_type_header or 'multipart/form-data' not in content_type_header.lower():
        # Fallback: Check if payload is directly an image binary
        detected_type, ext = detect_image_type(body_bytes)
        if detected_type:
            return {
                'filename': f'photo.{ext}',
                'content_type': detected_type,
                'data': body_bytes
            }
        return None

    # Parse multipart message via standard library email parser
    mime_header = f"Content-Type: {content_type_header}\r\n\r\n".encode('latin-1')
    msg = message_from_bytes(mime_header + body_bytes)

    for part in msg.walk():
        if part.get_content_disposition() == 'form-data':
            field_name = part.get_param('name', header='content-disposition')
            filename = part.get_filename()
            if field_name == 'file' or filename:
                payload = part.get_payload(decode=True)
                if payload:
                    part_content_type = part.get_content_type()
                    return {
                        'filename': filename or 'photo.jpg',
                        'content_type': part_content_type,
                        'data': payload
                    }

    return None


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }

