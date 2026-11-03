# MODULE 5: Job Card — Lambda Functions (Python)
## All 8 Functions | Production Ready

---

## fn-JobCard-InitDraft
**POST /jobcards** — Step 1: Save vehicle data, create draft job card

```python
import boto3
import os
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        # --- Read caller identity from JWT token ---
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']
        user_sub    = claims['sub']

        body = json.loads(event.get('body', '{}'))
        vehicle = body.get('vehicle', {})

        # --- Validate required vehicle fields ---
        if not vehicle.get('vehicleNumber'):
            return respond(400, {'error': 'vehicleNumber is required'})

        # --- Generate sequential job card number ---
        job_card_no = get_next_job_card_number(workshop_id)

        # --- Generate unique job card ID ---
        job_card_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        item = {
            'PK':          f'WORKSHOP#{workshop_id}',
            'SK':          f'JOBCARD#{job_card_id}',
            'GSI1_PK':     f'WORKSHOP#{workshop_id}',
            'GSI1_SK':     f'STATUS#DRAFT#{now}',
            'GSI2_PK':     f'MOBILE#{vehicle.get("mobile", "UNKNOWN")}',
            'GSI2_SK':     f'JOBCARD#{now}',
            'entity_type': 'JOBCARD',
            'job_card_id': job_card_id,
            'job_card_no': job_card_no,
            'workshop_id': workshop_id,
            'created_by':  user_sub,
            'status':      'DRAFT',
            'draft_step':  'VEHICLE',

            # Vehicle fields
            'vehicle_number':   vehicle.get('vehicleNumber', ''),
            'meter_reading':    vehicle.get('meterReading', 0),
            'daily_running':    vehicle.get('dailyRunning', 0),
            'chassis_number':   vehicle.get('chassisNumber', ''),
            'engine_number':    vehicle.get('engineNumber', ''),
            'company':          vehicle.get('company', ''),
            'car_model':        vehicle.get('carModel', ''),
            'year':             vehicle.get('year', ''),
            'variant':          vehicle.get('variant', ''),
            'car_colour':       vehicle.get('carColour', ''),
            'fuel_type':        vehicle.get('fuelType', ''),
            'inside_workshop':  vehicle.get('insideWorkshop', False),
            'work_type':        vehicle.get('workType', ''),
            'advisor':          vehicle.get('advisor', ''),
            'delivery_date':    vehicle.get('deliveryDate', ''),

            'created_at': now,
            'updated_at': now,
        }

        table.put_item(Item=item)

        return respond(201, {
            'message':     'Job card draft created',
            'job_card_id': job_card_id,
            'job_card_no': job_card_no,
            'status':      'DRAFT',
            'draft_step':  'VEHICLE',
        })

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to create job card'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': 'Internal server error'})


def get_next_job_card_number(workshop_id):
    """Atomically increments the job card counter and returns next number."""
    response = table.update_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': 'COUNTER#JOBCARD'},
        UpdateExpression='ADD current_value :inc',
        ExpressionAttributeValues={':inc': 1},
        ReturnValues='UPDATED_NEW'
    )
    count = int(response['Attributes']['current_value'])
    return f'MC-JC-{count:06d}'   # e.g. MC-JC-000001


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

---

## fn-JobCard-SaveCustomer
**PUT /jobcards/{id}/customer** — Step 2: Add customer data to existing draft

```python
import boto3
import os
import json
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']

        job_card_id = event['pathParameters']['id']
        body        = json.loads(event.get('body', '{}'))
        customer    = body.get('customer', {})

        if not customer.get('customerName') or not customer.get('mobile'):
            return respond(400, {'error': 'customerName and mobile are required'})

        now = datetime.now(timezone.utc).isoformat()

        table.update_item(
            Key={
                'PK': f'WORKSHOP#{workshop_id}',
                'SK': f'JOBCARD#{job_card_id}',
            },
            UpdateExpression='''SET
                customer_name     = :cn,
                mobile            = :mob,
                alternate_number  = :alt,
                customer_email    = :cem,
                house             = :house,
                area              = :area,
                city              = :city,
                #st               = :state,
                pincode           = :pin,
                driver_name       = :drv,
                birth_date        = :bd,
                customer_type     = :ct,
                GSI2_PK           = :gsi2pk,
                draft_step        = :ds,
                updated_at        = :ua
            ''',
            ExpressionAttributeNames={'#st': 'state'},  # 'state' is a reserved word
            ExpressionAttributeValues={
                ':cn':    customer.get('customerName', ''),
                ':mob':   customer.get('mobile', ''),
                ':alt':   customer.get('alternateNumber', ''),
                ':cem':   customer.get('email', ''),
                ':house': customer.get('house', ''),
                ':area':  customer.get('area', ''),
                ':city':  customer.get('city', ''),
                ':state': customer.get('state', ''),
                ':pin':   customer.get('pincode', ''),
                ':drv':   customer.get('driverName', ''),
                ':bd':    customer.get('birthDate', ''),
                ':ct':    customer.get('customerType', 'individual'),
                ':gsi2pk': f"MOBILE#{customer.get('mobile', '')}",
                ':ds':    'CUSTOMER',
                ':ua':    now,
            },
            ConditionExpression='attribute_exists(PK)',  # Job card must exist
        )

        return respond(200, {
            'message':     'Customer details saved',
            'job_card_id': job_card_id,
            'draft_step':  'CUSTOMER',
        })

    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return respond(404, {'error': 'Job card not found'})
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to save customer details'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': 'Internal server error'})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

---

## fn-JobCard-SaveWork
**PUT /jobcards/{id}/work** — Step 3: Save problems → activates job card to RFE status

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']

        job_card_id = event['pathParameters']['id']
        body        = json.loads(event.get('body', '{}'))
        work        = body.get('work', {})

        now              = datetime.now(timezone.utc).isoformat()
        no_problem       = work.get('noProblemMentioned', False)
        problems         = work.get('problems', [])
        new_status       = 'RFE'
        new_gsi1_sk      = f'STATUS#RFE#{now}'

        table.update_item(
            Key={
                'PK': f'WORKSHOP#{workshop_id}',
                'SK': f'JOBCARD#{job_card_id}',
            },
            UpdateExpression='''SET
                no_problem_mentioned = :npm,
                problems             = :probs,
                #status              = :st,
                draft_step           = :ds,
                GSI1_SK              = :gsi1sk,
                updated_at           = :ua
            ''',
            ExpressionAttributeNames={'#status': 'status'},  # 'status' is reserved
            ExpressionAttributeValues={
                ':npm':    no_problem,
                ':probs':  problems,
                ':st':     new_status,
                ':ds':     'COMPLETE',
                ':gsi1sk': new_gsi1_sk,
                ':ua':     now,
            },
            ConditionExpression='attribute_exists(PK)',
        )

        return respond(200, {
            'message':     'Job card activated',
            'job_card_id': job_card_id,
            'status':      new_status,
            'draft_step':  'COMPLETE',
        })

    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return respond(404, {'error': 'Job card not found'})
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to save work details'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': 'Internal server error'})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

---

## fn-JobCard-List
**GET /jobcards?status=WIP** — List job cards, optionally filtered by status

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

VALID_STATUSES = ['DRAFT', 'RFE', 'ESTIMATE', 'WIP', 'READY', 'INVOICED', 'DELIVERED', 'CANCELLED']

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

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']

        params      = event.get('queryStringParameters') or {}
        status      = params.get('status', '').upper()

        if status and status not in VALID_STATUSES:
            return respond(400, {'error': f'Invalid status. Must be one of: {VALID_STATUSES}'})

        if status:
            # Query by status using GSI1
            response = table.query(
                IndexName='GSI1',
                KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                       Key('GSI1_SK').begins_with(f'STATUS#{status}#'),
                ScanIndexForward=False,  # newest first
            )
        else:
            # Get ALL job cards for this workshop
            response = table.query(
                KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                       Key('SK').begins_with('JOBCARD#'),
                ScanIndexForward=False,
            )

        items = response.get('Items', [])

        mapped_jobcards = []
        for item in items:
            job_card_id = item.get('job_card_id', '')

            # Query payments for this job card to calculate total paid amount
            try:
                payments_response = table.query(
                    KeyConditionExpression=Key('PK').eq(f'JOBCARD#{job_card_id}') &
                                           Key('SK').begins_with('PAYMENT#')
                )
                payments = payments_response.get('Items', [])
                total_paid = sum(float(p.get('amount', 0)) for p in payments)
            except Exception as pe:
                print(f"Error fetching payments for {job_card_id}: {pe}")
                total_paid = 0

            raw_status = item.get('status', 'DRAFT')
            current_status = STATUS_MAP.get(raw_status, raw_status)

            mapped_item = {
                "id": job_card_id,
                "jobCardNo": item.get('job_card_no', ''),
                "createdAt": item.get('created_at', ''),
                "updatedAt": item.get('updated_at', ''),
                "vehicle": {
                    "vehicleNumber": item.get('vehicle_number', ''),
                    "company": item.get('company', ''),
                    "carModel": item.get('car_model', ''),
                    "workType": item.get('work_type', ''),
                    "advisor": item.get('advisor', ''),
                    "deliveryDate": item.get('delivery_date', '')
                },
                "customer": {
                    "customerName": item.get('customer_name', ''),
                    "mobile": item.get('mobile', '')
                },
                "payment": {
                    "amount": total_paid
                },
                "status": {
                    "currentStatus": current_status
                }
            }
            mapped_jobcards.append(mapped_item)

        return respond(200, {
            "jobcards": mapped_jobcards
        })

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to fetch job cards'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```,StartLine:309,TargetContent:

---

## fn-JobCard-GetById
**GET /jobcards/{id}** — Fetch full details of one job card (including photos and fresh viewing URLs)

```python
import boto3
import os
import json
from datetime import datetime, timezone, timedelta
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-1'))
DYNAMODB_TABLE_NAME = os.environ.get('DYNAMODB_TABLE_NAME', 'JobCardData')
PHOTOS_BUCKET_NAME = os.environ.get('PHOTOS_BUCKET_NAME', 'motocult-jobcard-photos')

dynamodb = boto3.resource('dynamodb', region_name=REGION)
table = dynamodb.Table(DYNAMODB_TABLE_NAME)
s3_client = boto3.client('s3', region_name=REGION)

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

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
    try:
        claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id')
        job_card_id = event.get('pathParameters', {}).get('id')

        if not workshop_id:
            return respond(401, {'error': 'Unauthorized: Missing workshop_id in token claims'})

        if not job_card_id:
            return respond(400, {'error': 'Missing id parameter'})

        response = table.get_item(
            Key={
                'PK': f'WORKSHOP#{workshop_id}',
                'SK': f'JOBCARD#{job_card_id}',
            }
        )

        item = response.get('Item')
        if not item:
            return respond(404, {'error': 'Job card not found'})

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

        return respond(200, mapped_response)

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to fetch job card'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }

```

---

## fn-JobCard-UpdateStatus
**PUT /jobcards/{id}/status** — Move job card through workflow stages (enforces 4 required photos before moving from DRAFT to posted status)

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-1'))
DYNAMODB_TABLE_NAME = os.environ.get('DYNAMODB_TABLE_NAME', 'JobCardData')

dynamodb = boto3.resource('dynamodb', region_name=REGION)
table = dynamodb.Table(DYNAMODB_TABLE_NAME)

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

# Valid status transitions
ALLOWED_TRANSITIONS = {
    'DRAFT':     ['RFE', 'CANCELLED'],
    'RFE':       ['ESTIMATE', 'WIP', 'CANCELLED'],
    'ESTIMATE':  ['WIP', 'CANCELLED'],
    'WIP':       ['READY', 'CANCELLED'],
    'READY':     ['INVOICED'],
    'INVOICED':  ['DELIVERED'],
}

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


def lambda_handler(event, context):
    try:
        claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id')
        job_card_id = event.get('pathParameters', {}).get('id')

        if not workshop_id:
            return respond(401, {'error': 'Unauthorized: Missing workshop_id in token claims'})

        if not job_card_id:
            return respond(400, {'error': 'Missing id parameter'})

        body = json.loads(event.get('body', '{}'))
        new_status = body.get('status', '').upper()

        if not new_status:
            return respond(400, {'error': 'status is required'})

        # Fetch current job card to validate the transition
        current = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'}
        ).get('Item')

        if not current:
            return respond(404, {'error': 'Job card not found'})

        current_status = current.get('status', 'DRAFT')
        allowed = ALLOWED_TRANSITIONS.get(current_status, [])

        if new_status not in allowed:
            return respond(400, {
                'error': f'Cannot move from {current_status} to {new_status}',
                'allowed_transitions': allowed,
            })

        # --- Photo validation when finalizing a draft ---
        # When moving from DRAFT to an active workflow status (e.g., RFE), all 4 photos must exist.
        if current_status == 'DRAFT' and new_status not in ['CANCELLED', 'DRAFT']:
            existing_photos = current.get('photos')
            if not isinstance(existing_photos, dict):
                existing_photos = {}

            missing_views = [
                v for v in REQUIRED_VIEWS
                if not (existing_photos.get(v) and existing_photos.get(v).get('s3Key'))
            ]

            if missing_views:
                return respond(422, {
                    "code": "REQUIRED_PHOTOS_MISSING",
                    "message": format_missing_message(missing_views),
                    "missingViews": missing_views
                })

        now = datetime.now(timezone.utc).isoformat()
        friendly_status = STATUS_MAP.get(new_status, new_status)
        new_history_entry = {
            "date": now,
            "status": friendly_status,
            "note": body.get('note', f"Status updated to {friendly_status}.")
        }

        # Build update expression
        update_expr = 'SET #status = :st, GSI1_SK = :gsi1sk, updated_at = :ua'
        expr_attr_names = {'#status': 'status'}
        expr_attr_values = {
            ':st': new_status,
            ':gsi1sk': f'STATUS#{new_status}#{now}',
            ':ua': now,
        }

        # If transitioning from DRAFT, set draft_step to COMPLETE
        if current_status == 'DRAFT':
            update_expr += ', draft_step = :ds'
            expr_attr_values[':ds'] = 'COMPLETE'

        # Append to status_history
        status_history = current.get('status_history', [])
        if not isinstance(status_history, list):
            status_history = []
        status_history.append(new_history_entry)

        update_expr += ', status_history = :sh'
        expr_attr_values[':sh'] = status_history

        table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_attr_names,
            ExpressionAttributeValues=expr_attr_values,
        )

        return respond(200, {
            'message': f'Job card status updated to {new_status}',
            'job_card_id': job_card_id,
            'previous_status': current_status,
            'current_status': new_status,
            'updated_at': now,
        })

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to update job card status'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': 'Internal server error'})


def format_missing_message(missing_views):
    """
    Constructs friendly message like:
      - 'Back and right-side photos are required.'
      - 'Front photo is required.'
    """
    view_names = {
        'front': 'Front',
        'back': 'Back',
        'left': 'Left-side',
        'right': 'Right-side'
    }
    labels = [view_names.get(v, v.capitalize()) for v in missing_views]
    if not labels:
        return ""
    if len(labels) == 1:
        return f"{labels[0]} photo is required."
    elif len(labels) == 2:
        return f"{labels[0]} and {labels[1].lower()} photos are required."
    else:
        return f"{', '.join(labels[:-1])} and {labels[-1].lower()} photos are required."


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }

```

---

## fn-JobCard-AddPayment
**POST /jobcards/{id}/payments** — Add a payment to a job card at any time

```python
import boto3
import os
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

VALID_METHODS = ['Cash', 'Card', 'UPI', 'Cheque', 'NetBanking']

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        user_sub    = claims['sub']
        job_card_id = event['pathParameters']['id']
        body        = json.loads(event.get('body', '{}'))
        payment     = body.get('payment', {})

        if not payment.get('amount') or not payment.get('method'):
            return respond(400, {'error': 'amount and method are required'})

        if payment['method'] not in VALID_METHODS:
            return respond(400, {'error': f"method must be one of: {VALID_METHODS}"})

        payment_id = str(uuid.uuid4())
        now        = datetime.now(timezone.utc).isoformat()

        item = {
            'PK':           f'JOBCARD#{job_card_id}',
            'SK':           f'PAYMENT#{payment_id}',
            'entity_type':  'PAYMENT',
            'payment_id':   payment_id,
            'job_card_id':  job_card_id,
            'method':       payment.get('method'),
            'bank_name':    payment.get('bankName', ''),
            'cheque_number':payment.get('chequeNumber', ''),
            'amount':       payment.get('amount'),
            'payment_date': payment.get('date', now[:10]),
            'created_by':   user_sub,
            'created_at':   now,
        }

        table.put_item(Item=item)

        return respond(201, {
            'message':    'Payment recorded',
            'payment_id': payment_id,
            'amount':     payment.get('amount'),
            'method':     payment.get('method'),
        })

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to record payment'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': 'Internal server error'})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

---

## fn-JobCard-GetPayments
**GET /jobcards/{id}/payments** — Get all payments for a job card

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        job_card_id = event['pathParameters']['id']

        response = table.query(
            KeyConditionExpression=Key('PK').eq(f'JOBCARD#{job_card_id}') &
                                   Key('SK').begins_with('PAYMENT#'),
            ScanIndexForward=True,  # oldest first
        )

        payments   = response.get('Items', [])
        total_paid = sum(float(p.get('amount', 0)) for p in payments)

        return respond(200, {
            'payments':   payments,
            'count':      len(payments),
            'total_paid': total_paid,
        })

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to fetch payments'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': 'Internal server error'})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

---

## fn-JobCard-SaveVehicle
**PUT /jobcards/{id}/vehicle** — Save/Update vehicle details of an existing job card

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

# Use REGION instead of AWS_REGION as requested
dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']
        job_card_id = event['pathParameters']['id']
        body        = json.loads(event.get('body', '{}'))
        vehicle     = body.get('vehicle', {})

        if not vehicle.get('vehicleNumber'):
            return respond(400, {'error': 'vehicleNumber is required'})

        pk_key = f'WORKSHOP#{workshop_id}'
        sk_key = f'JOBCARD#{job_card_id}'

        # --- DEBUG LOGGING ---
        print(f"DEBUG: Target PK: '{pk_key}'")
        print(f"DEBUG: Target SK: '{sk_key}'")

        # Check if the item actually exists before trying to update
        debug_check = table.get_item(Key={'PK': pk_key, 'SK': sk_key})
        db_item = debug_check.get('Item')
        print(f"DEBUG: Database Item Found? {'YES' if db_item else 'NO'}")
        if db_item:
            print(f"DEBUG: Existing Item details: {db_item}")
        # ---------------------

        now = datetime.now(timezone.utc).isoformat()

        table.update_item(
            Key={
                'PK': pk_key,
                'SK': sk_key,
            },
            UpdateExpression='''SET
                vehicle_number   = :vn,
                meter_reading    = :mr,
                daily_running    = :dr,
                chassis_number   = :ch,
                engine_number    = :en,
                company          = :co,
                car_model        = :cm,
                #yr               = :yr,
                variant          = :vr,
                inside_workshop  = :iw,
                work_type        = :wt,
                car_colour       = :cc,
                fuel_type        = :ft,
                advisor          = :ad,
                delivery_date    = :dd,
                updated_at       = :ua
            ''',
            ExpressionAttributeNames={
                '#yr': 'year'
            },
            ExpressionAttributeValues={
                ':vn': vehicle.get('vehicleNumber', ''),
                ':mr': vehicle.get('meterReading', 0),
                ':dr': vehicle.get('dailyRunning', 0),
                ':ch': vehicle.get('chassisNumber', ''),
                ':en': vehicle.get('engineNumber', ''),
                ':co': vehicle.get('company', ''),
                ':cm': vehicle.get('carModel', ''),
                ':yr': vehicle.get('year', ''),
                ':vr': vehicle.get('variant', ''),
                ':iw': vehicle.get('insideWorkshop', False),
                ':wt': vehicle.get('workType', ''),
                ':cc': vehicle.get('carColour', ''),
                ':ft': vehicle.get('fuelType', ''),
                ':ad': vehicle.get('advisor', ''),
                ':dd': vehicle.get('deliveryDate', ''),
                ':ua': now,
            },
            ConditionExpression='attribute_exists(PK)',
        )

        return respond(200, {
            'message':     'Vehicle details updated',
            'job_card_id': job_card_id,
        })

    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return respond(404, {'error': 'Job card not found'})
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': str(e)})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

---

## Setup Steps in AWS Console

### 1. Create All 8 Lambda Functions

For each function:
- Runtime: `Python 3.12`
- Role: `gms-lambda-execution-role`
- Environment Variables:
  - `DYNAMODB_TABLE_NAME` = `MotoCultData`
  - `AWS_REGION` = `ap-south-1`

### 2. Create the Counter Record in DynamoDB

Before creating the first job card, add this record to `MotoCultData`:
```json
{
  "PK": {"S": "WORKSHOP#WS9FF058FD"},
  "SK": {"S": "COUNTER#JOBCARD"},
  "current_value": {"N": "0"}
}
```

### 3. Add Routes to API Gateway `GarageAPI`

Follow the structure from Module 4 plan. Set `CognitoAuthorizer` on all routes.

### 4. Test with this payload

**POST /jobcards** (Step 1):
```json
{
  "vehicle": {
    "vehicleNumber": "KA01AB1234",
    "meterReading": 54890,
    "dailyRunning": 35,
    "chassisNumber": "MA3FJEB1S00679281",
    "engineNumber": "K12MN7782",
    "company": "Maruti",
    "carModel": "Swift",
    "year": "2022",
    "variant": "Petrol / Top model",
    "insideWorkshop": true,
    "workType": "Service",
    "carColour": "White",
    "fuelType": "Petrol",
    "advisor": "Rakesh",
    "deliveryDate": "2026-05-25"
  }
}
```

Expected response:
```json
{
  "message": "Job card draft created",
  "job_card_id": "abc-123-uuid",
  "job_card_no": "MC-JC-000001",
  "status": "DRAFT",
  "draft_step": "VEHICLE"
}
```


---

## fn-JobCard-PhotosHandler
**PUT /jobcards/{id}/photos/{view}** — Upload or replace inspection photo (`front`, `back`, `left`, `right`)
**DELETE /jobcards/{id}/photos/{view}** — Remove a draft photo

```python
import boto3
import os
import json
import uuid
from datetime import datetime, timezone, timedelta
from email import message_from_bytes
from botocore.exceptions import ClientError

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-1'))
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

```
