# MODULE 10: Job Card Photos API — Setup & Lambda Implementation Guide
## Production-Ready | S3 + DynamoDB + Python 3.12 Lambda + API Gateway

---

## 1. Overview & API Specification

The Job Card Photo API allows workshops to capture/upload vehicle inspection photos from both camera and gallery on mobile/web browsers. Photos are securely stored in private Amazon S3 blob storage, permanent metadata is stored in DynamoDB, and authorized, temporary presigned viewing URLs are generated on demand.

### Endpoints Implemented

| Method | Endpoint | Lambda Function | Description |
|---|---|---|---|
| `PUT` | `/jobcards/{id}/photos/{view}` | `fn-JobCard-PhotosHandler` | Upload or replace a photo (`front`, `back`, `left`, `right`) |
| `DELETE` | `/jobcards/{id}/photos/{view}` | `fn-JobCard-PhotosHandler` | Remove a draft photo (204 No Content) |
| `GET` | `/jobcards/{id}` | `fn-JobCard-GetById` | Extended with `photos`, `photosComplete`, `missingViews` |
| `PUT` | `/jobcards/{id}/status` | `fn-JobCard-UpdateStatus` | Validates all 4 photos before moving from `DRAFT` to active status |
| `POST` | `/jobcards/{id}/photos/{view}/upload-url` | `fn-JobCard-PhotosHandler` | (Optional) Direct-to-S3 presigned PUT URL |
| `POST` | `/jobcards/{id}/photos/{view}/complete` | `fn-JobCard-PhotosHandler` | (Optional) Completion endpoint for direct S3 upload |

---

## 2. PART 1: Amazon S3 Bucket Setup

### 2.1 — Create S3 Bucket

1. Open AWS Console → **Amazon S3** → Click **Create bucket**.
2. Settings:
   - **Bucket name:** `motocult-jobcard-photos` (or your preferred unique bucket name, e.g., `garage-jobcard-photos-<account-id>`)
   - **AWS Region:** `ap-south-2` (Mumbai)
   - **Block Public Access:** **Keep ALL 4 checkboxes checked (Block all public access)**. Blobs must remain completely private.
   - **Bucket Versioning:** Optional (or Disabled)
   - **Default Encryption:** Server-side encryption with Amazon S3 managed keys (SSE-S3)
3. Click **Create bucket**.

### 2.2 — Configure S3 CORS (Essential for Browser Viewing)

When the frontend loads photos using presigned S3 URLs, CORS must allow `GET` requests from your frontend origin.

1. In the S3 console, click `motocult-jobcard-photos` → Go to the **Permissions** tab.
2. Scroll down to **Cross-origin resource sharing (CORS)** → Click **Edit**.
3. Paste this configuration:

```json
[
  {
    "AllowedHeaders": ["*"],
    "AllowedMethods": ["GET", "PUT", "HEAD"],
    "AllowedOrigins": ["*"],
    "ExposeHeaders": ["ETag"],
    "MaxAgeSeconds": 3600
  }
]
```

4. Click **Save changes**.

---

## 3. PART 2: IAM Permissions for Lambda

Add S3 access to your existing Lambda execution role (`gms-lambda-execution-role`).

1. Open AWS Console → **IAM** → **Roles** → Select `gms-lambda-execution-role`.
2. Under **Permissions policies**, click **Add permissions** → **Create inline policy**.
3. Switch to **JSON** editor and paste:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "JobCardPhotosS3Access",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:GetObject",
        "s3:DeleteObject",
        "s3:HeadObject"
      ],
      "Resource": "arn:aws:s3:::motocult-jobcard-photos/*"
    }
  ]
}
```

4. Policy Name: `JobCardPhotosS3Policy` → Click **Create policy**.

---

## 4. PART 3: Create `fn-JobCard-PhotosHandler` Lambda

### 4.1 — Function Configuration

1. AWS Console → **Lambda** → **Create function**.
2. Settings:
   - **Function name:** `fn-JobCard-PhotosHandler`
   - **Runtime:** `Python 3.12`
   - **Architecture:** `x86_64`
   - **Existing role:** `gms-lambda-execution-role`
3. Under **Configuration** → **General configuration**:
   - **Memory:** `256 MB`
   - **Timeout:** `20 seconds`
4. Under **Configuration** → **Environment variables**:
   - `DYNAMODB_TABLE_NAME`: `JobCardData`
   - `PHOTOS_BUCKET_NAME`: `motocult-jobcard-photos`
   - `AWS_REGION`: `ap-south-2`

### 4.2 — Code: `fn-JobCard-PhotosHandler`

File location in repository: [`backend/lambdas/fn-JobCard-PhotosHandler/lambda_function.py`](file:///d:/G/garage/backend/lambdas/fn-JobCard-PhotosHandler/lambda_function.py)

```python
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
    http_method = event.get('httpMethod', '').upper()
    if http_method == 'OPTIONS':
        return respond(200, {})

    try:
        claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id')
        user_sub = claims.get('sub')

        if not workshop_id:
            return respond(401, {'error': 'Unauthorized: Missing workshop_id in token claims'})

        path_params = event.get('pathParameters') or {}
        job_card_id = path_params.get('id') or path_params.get('jobCardId')
        view = (path_params.get('view') or '').strip().lower()

        if not job_card_id:
            return respond(400, {'error': 'Missing jobCardId in path'})

        if view not in ALLOWED_VIEWS:
            return respond(400, {
                'error': f"Invalid view '{view}'. Allowed views are: {list(ALLOWED_VIEWS.keys())}"
            })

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
    job_card = get_job_card(workshop_id, job_card_id)
    if not job_card:
        return respond(404, {'error': 'Job card not found'})

    file_info = extract_file_from_event(event)
    if not file_info:
        return respond(400, {
            'error': "No file found in request. Please send multipart/form-data with a 'file' field."
        })

    file_bytes = file_info['data']
    file_name = file_info['filename'] or f"{view}.jpg"
    size_bytes = len(file_bytes)

    if size_bytes > MAX_FILE_SIZE:
        return respond(400, {
            'error': f"File size ({size_bytes} bytes) exceeds maximum allowed size of 10 MiB."
        })
    if size_bytes == 0:
        return respond(400, {'error': 'Uploaded file is empty.'})

    detected_content_type, ext = detect_image_type(file_bytes)
    if not detected_content_type:
        return respond(400, {
            'error': 'Invalid image format. Allowed formats are JPEG, PNG, and WebP.'
        })

    existing_photos = job_card.get('photos')
    if not isinstance(existing_photos, dict):
        existing_photos = {}

    old_photo = existing_photos.get(view)
    old_s3_key = old_photo.get('s3Key') if isinstance(old_photo, dict) else None

    photo_id = f"PHOTO-{uuid.uuid4().hex[:8].upper()}"
    new_s3_key = f"workshops/{workshop_id}/jobcards/{job_card_id}/{view}_{photo_id}.{ext}"

    # 1. Upload new photo to S3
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

    # 2. Update DynamoDB item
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
        try:
            s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=new_s3_key)
        except Exception:
            pass
        raise ddb_err

    # 3. Only delete old photo after new photo and DB update succeed
    if old_s3_key and old_s3_key != new_s3_key:
        try:
            s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=old_s3_key)
        except Exception as del_err:
            print(f"Warning: Failed to delete previous photo {old_s3_key}: {del_err}")

    presigned_url = s3_client.generate_presigned_url(
        'get_object',
        Params={'Bucket': PHOTOS_BUCKET_NAME, 'Key': new_s3_key},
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
        return {'statusCode': 204, 'headers': HEADERS, 'body': ''}

    photo_to_delete = existing_photos.get(view, {})
    s3_key = photo_to_delete.get('s3Key') if isinstance(photo_to_delete, dict) else None
    now = datetime.now(timezone.utc).isoformat()

    table.update_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
        UpdateExpression='REMOVE photos.#view SET updated_at = :now',
        ExpressionAttributeNames={'#view': view},
        ExpressionAttributeValues={':now': now}
    )

    if s3_key:
        try:
            s3_client.delete_object(Bucket=PHOTOS_BUCKET_NAME, Key=s3_key)
        except Exception as e:
            print(f"Warning: Failed to delete S3 object {s3_key}: {e}")

    return {'statusCode': 204, 'headers': HEADERS, 'body': ''}


def handle_get_upload_url(workshop_id, job_card_id, view, event):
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
    job_card = get_job_card(workshop_id, job_card_id)
    if not job_card:
        return respond(404, {'error': 'Job card not found'})

    body = json.loads(event.get('body', '{}')) if event.get('body') else {}
    s3_key = body.get('s3Key')
    photo_id = body.get('photoId') or f"PHOTO-{uuid.uuid4().hex[:8].upper()}"
    file_name = body.get('fileName', f"{view}.jpg")

    if not s3_key:
        return respond(400, {'error': 'Missing s3Key in body'})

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
    response = table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'}
    )
    return response.get('Item')


def detect_image_type(data: bytes):
    if len(data) >= 3 and data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg', 'jpg'
    if len(data) >= 8 and data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png', 'png'
    if len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp', 'webp'
    return None, None


def extract_file_from_event(event):
    is_base64 = event.get('isBase64Encoded', False)
    raw_body = event.get('body', '')

    if is_base64:
        import base64
        body_bytes = base64.b64decode(raw_body)
    elif isinstance(raw_body, bytes):
        body_bytes = raw_body
    else:
        body_bytes = raw_body.encode('latin-1')

    headers = event.get('headers') or {}
    content_type_header = ''
    for k, v in headers.items():
        if k.lower() == 'content-type':
            content_type_header = v
            break

    if not content_type_header or 'multipart/form-data' not in content_type_header.lower():
        detected_type, ext = detect_image_type(body_bytes)
        if detected_type:
            return {
                'filename': f'photo.{ext}',
                'content_type': detected_type,
                'data': body_bytes
            }
        return None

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
```

---

## 5. PART 4: Configure API Gateway

### 5.1 — Enable Binary Media Types in API Gateway

API Gateway must pass multipart payloads to Lambda as binary (base64-encoded).

1. In AWS Console → **API Gateway** → Click `GarageAPI`.
2. In the left navigation, click **API Settings**.
3. Under **Binary Media Types**, click **Manage media types** (or **Add binary media type**).
4. Add:
   - `multipart/form-data`
   - `*/*`
5. Click **Save Changes**.

### 5.2 — Add Routes in API Gateway

1. In `GarageAPI` → Go to **Resources**.
2. Click on `/jobcards/{id}`.
3. Click **Create resource**:
   - Resource Name: `photos`
   - Resource Path: `photos`
   - Click **Create resource** (Creates `/jobcards/{id}/photos`).
4. Select `/jobcards/{id}/photos` → Click **Create resource**:
   - Resource Name: `view`
   - Resource Path: `{view}`
   - Click **Create resource** (Creates `/jobcards/{id}/photos/{view}`).
5. Under `/jobcards/{id}/photos/{view}`:
   - **Create Method: `PUT`**
     - Integration type: Lambda function
     - Lambda function: `fn-JobCard-PhotosHandler`
     - Use Lambda Proxy integration: **Checked**
     - Method Request → Authorization: `CognitoAuthorizer`
   - **Create Method: `DELETE`**
     - Integration type: Lambda function
     - Lambda function: `fn-JobCard-PhotosHandler`
     - Use Lambda Proxy integration: **Checked**
     - Method Request → Authorization: `CognitoAuthorizer`
   - **Enable CORS**:
     - Click **Enable CORS** on `/jobcards/{id}/photos/{view}`
     - Allow Methods: `OPTIONS,PUT,DELETE`
     - Allow Headers: `Content-Type,Authorization,X-Amz-Date,X-Api-Key,X-Amz-Security-Token`
6. Deploy API:
   - Click **Deploy API** → Stage: `prod`.

---

## 6. PART 5: Frontend Integration Guide

### 6.1 — Uploading Photo via `multipart/form-data`

```javascript
/**
 * Uploads a vehicle view photo (front, back, left, right)
 * @param {string} jobCardId - e.g. "abc-123-uuid"
 * @param {string} view - "front" | "back" | "left" | "right"
 * @param {File} fileObject - Native File object from <input type="file"> or camera capture
 * @param {string} token - Cognito Bearer JWT token
 */
export async function uploadJobCardPhoto(jobCardId, view, fileObject, token) {
  const formData = new FormData();
  formData.append('file', fileObject, fileObject.name || `${view}.jpg`);

  const response = await fetch(`https://api.yourdomain.com/jobcards/${jobCardId}/photos/${view}`, {
    method: 'PUT',
    headers: {
      'Authorization': `Bearer ${token}`
      // Note: Do NOT manually set Content-Type; the browser automatically adds
      // multipart/form-data with the correct boundary!
    },
    body: formData
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || data.message || 'Photo upload failed');
  }

  return data;
}
```

### 6.2 — Removing a Draft Photo

```javascript
export async function deleteDraftPhoto(jobCardId, view, token) {
  const response = await fetch(`https://api.yourdomain.com/jobcards/${jobCardId}/photos/${view}`, {
    method: 'DELETE',
    headers: {
      'Authorization': `Bearer ${token}`
    }
  });

  if (response.status === 204) {
    return true;
  }
  const data = await response.json();
  throw new Error(data.error || 'Failed to remove draft photo');
}
```

### 6.3 — Final Submission with Photo Validation Handling

```javascript
export async function finalizeJobCard(jobCardId, token) {
  const response = await fetch(`https://api.yourdomain.com/jobcards/${jobCardId}/status`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`
    },
    body: JSON.stringify({ status: 'RFE' })
  });

  const data = await response.json();

  if (response.status === 422 && data.code === 'REQUIRED_PHOTOS_MISSING') {
    // Show validation prompt to user:
    // e.g. "Back and right-side photos are required."
    alert(data.message);
    return { success: false, missingViews: data.missingViews };
  }

  if (!response.ok) {
    throw new Error(data.error || 'Failed to finalize job card');
  }

  return { success: true, data };
}
```

---

## 7. PART 6: Testing with cURL / Postman

### 1. Upload a Photo
```bash
curl -X PUT "https://<api-id>.execute-api.ap-south-2.amazonaws.com/prod/jobcards/<jobCardId>/photos/front" \
  -H "Authorization: Bearer <COGNITO_TOKEN>" \
  -F "file=@/path/to/front_car.jpg"
```

### 2. Verify Incomplete Photos Response on Finalize
```bash
curl -X PUT "https://<api-id>.execute-api.ap-south-2.amazonaws.com/prod/jobcards/<jobCardId>/status" \
  -H "Authorization: Bearer <COGNITO_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"status": "RFE"}'
```
Response:
```json
{
  "code": "REQUIRED_PHOTOS_MISSING",
  "message": "Back, left-side and right-side photos are required.",
  "missingViews": ["back", "left", "right"]
}
```

### 3. Fetch Job Card With Photos
```bash
curl -X GET "https://<api-id>.execute-api.ap-south-2.amazonaws.com/prod/jobcards/<jobCardId>" \
  -H "Authorization: Bearer <COGNITO_TOKEN>"
```

### 4. Delete a Draft Photo
```bash
curl -i -X DELETE "https://<api-id>.execute-api.ap-south-2.amazonaws.com/prod/jobcards/<jobCardId>/photos/front" \
  -H "Authorization: Bearer <COGNITO_TOKEN>"
```
Response: `204 No Content`

