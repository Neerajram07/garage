import boto3
import os
import json
from datetime import datetime, timezone, timedelta
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from cors_utils import handle_preflight, respond

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-2'))
DYNAMODB_TABLE_NAME = os.environ.get('DYNAMODB_TABLE_NAME', 'JobCardData')
PHOTOS_BUCKET_NAME = os.environ.get('PHOTOS_BUCKET_NAME', 'motocult-jobcard-photos')

dynamodb = boto3.resource('dynamodb', region_name=REGION)
table = dynamodb.Table(DYNAMODB_TABLE_NAME)
s3_client = boto3.client('s3', region_name=REGION)

STATUS_MAP = {
    'DRAFT': 'Draft',
    'RFE': 'Ready for Estimate',
    'ESTIMATE': 'Estimate Created',
    'WIP': 'Work in Progress',
    'READY': 'Ready for Delivery',
    'INVOICED': 'Invoiced',
    'DELIVERED': 'Delivered',
    'CANCELLED': 'Cancelled'
}

REQUIRED_VIEWS = ['front', 'back', 'left', 'right']
PRESIGNED_URL_EXPIRY_SECONDS = 3600  # 1 hour


def lambda_handler(event, context):
    # CORS_PATCHED_V2
    preflight = handle_preflight(event)
    if preflight:
        return preflight

    try:
        request_context = event.get('requestContext') or {}
        authorizer = request_context.get('authorizer') or {}
        claims = authorizer.get('claims') or {}
        workshop_id = claims.get('custom:workshop_id')
        path_params = event.get('pathParameters') or {}
        job_card_id = path_params.get('id')

        if not workshop_id:
            return respond(401, {'error': 'Unauthorized: Missing workshop_id in token claims'}, event)

        if not job_card_id:
            return respond(400, {'error': 'Missing id parameter'}, event)

        response = table.get_item(
            Key={
                'PK': f'WORKSHOP#{workshop_id}',
                'SK': f'JOBCARD#{job_card_id}',
            }
        )

        item = response.get('Item')
        if not item:
            return respond(404, {'error': 'Job card not found'}, event)

        # Also fetch payments for this job card
        payments_response = table.query(
            KeyConditionExpression=Key('PK').eq(f'JOBCARD#{job_card_id}') &
                                   Key('SK').begins_with('PAYMENT#')
        )
        payments = payments_response.get('Items', [])

        # Process payment details
        total_paid = 0
        latest_payment = {}
        if payments:
            try:
                sorted_payments = sorted(payments, key=lambda x: x.get('created_at', ''))
                latest_payment = sorted_payments[-1]
                total_paid = sum(float(p.get('amount', 0)) for p in payments)
            except Exception as pe:
                print(f"Error sorting payments: {pe}")
                if payments:
                    latest_payment = payments[0]
                    total_paid = float(latest_payment.get('amount', 0))

        payment_info = {
            "method": latest_payment.get('method', ''),
            "bankName": latest_payment.get('bank_name', ''),
            "chequeNumber": latest_payment.get('cheque_number', ''),
            "amount": total_paid,
            "date": latest_payment.get('payment_date', '')
        }

        # Process status and history
        raw_status = item.get('status', 'DRAFT')
        current_status = STATUS_MAP.get(raw_status, raw_status)

        status_history = item.get('status_history')
        if not status_history:
            status_history = [
                {
                    "date": item.get('updated_at', item.get('created_at', '')),
                    "status": current_status,
                    "note": "Job card saved." if raw_status == 'DRAFT' else f"Status updated to {current_status}."
                }
            ]

        # Process photos and generate fresh temporary viewing URLs
        photos_record = item.get('photos')
        if not isinstance(photos_record, dict):
            photos_record = {}

        formatted_photos = {}
        missing_views = []

        now_utc = datetime.now(timezone.utc)
        url_expires_at = (now_utc + timedelta(seconds=PRESIGNED_URL_EXPIRY_SECONDS)).isoformat()

        for view in REQUIRED_VIEWS:
            p = photos_record.get(view)
            if p and isinstance(p, dict) and p.get('s3Key'):
                try:
                    fresh_url = s3_client.generate_presigned_url(
                        'get_object',
                        Params={
                            'Bucket': PHOTOS_BUCKET_NAME,
                            'Key': p.get('s3Key')
                        },
                        ExpiresIn=PRESIGNED_URL_EXPIRY_SECONDS
                    )
                    formatted_photos[view] = {
                        "id": p.get('id', ''),
                        "fileName": p.get('fileName', f"{view}.jpg"),
                        "contentType": p.get('contentType', 'image/jpeg'),
                        "sizeBytes": int(p.get('sizeBytes', 0)),
                        "url": fresh_url,
                        "urlExpiresAt": url_expires_at,
                        "uploadedAt": p.get('uploadedAt', '')
                    }
                except Exception as s3_err:
                    print(f"Error generating presigned url for view '{view}': {s3_err}")
                    formatted_photos[view] = None
                    missing_views.append(view)
            else:
                formatted_photos[view] = None
                missing_views.append(view)

        photos_complete = (len(missing_views) == 0)

        # Construct mapped response with photos alongside existing fields
        mapped_response = {
            "jobCard": {
                "job_card_id": job_card_id,
                "job_card_no": item.get('job_card_no', ''),
                "createdAt": item.get('created_at', ''),
                "updatedAt": item.get('updated_at', ''),
                "vehicle": {
                    "vehicleNumber": item.get('vehicle_number', ''),
                    "meterReading": item.get('meter_reading', 0),
                    "dailyRunning": item.get('daily_running', 0),
                    "chassisNumber": item.get('chassis_number', ''),
                    "engineNumber": item.get('engine_number', ''),
                    "company": item.get('company', ''),
                    "carModel": item.get('car_model', ''),
                    "year": item.get('year', ''),
                    "variant": item.get('variant', ''),
                    "insideWorkshop": item.get('inside_workshop', False),
                    "workType": item.get('work_type', ''),
                    "carColour": item.get('car_colour', ''),
                    "fuelType": item.get('fuel_type', ''),
                    "advisor": item.get('advisor', ''),
                    "deliveryDate": item.get('delivery_date', '')
                },
                "customer": {
                    "customerName": item.get('customer_name', ''),
                    "mobile": item.get('mobile', ''),
                    "alternateNumber": item.get('alternate_number', ''),
                    "email": item.get('customer_email', ''),
                    "house": item.get('house', ''),
                    "area": item.get('area', ''),
                    "city": item.get('city', ''),
                    "state": item.get('state', ''),
                    "pincode": item.get('pincode', ''),
                    "driverName": item.get('driver_name', ''),
                    "birthDate": item.get('birth_date', ''),
                    "customerType": item.get('customer_type', 'individual')
                },
                "work": {
                    "noProblemMentioned": item.get('no_problem_mentioned', False),
                    "problems": item.get('problems', [])
                },
                "payment": payment_info,
                "photos": formatted_photos,
                "photosComplete": photos_complete,
                "missingViews": missing_views,
                "status": {
                    "currentStatus": current_status,
                    "nextActionDate": item.get('next_action_date', item.get('delivery_date', '')),
                    "additionalNotes": item.get('additional_notes', '')
                },
                "statusHistory": status_history
            },
            # Also returned at top-level for direct access
            "photos": formatted_photos,
            "photosComplete": photos_complete,
            "missingViews": missing_views
        }

        return respond(200, mapped_response, event)

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to fetch job card'}, event)
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': str(e)}, event)
