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
**GET /jobcards/{id}** — Fetch full details of one job card

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

# Use REGION instead of AWS_REGION as requested
dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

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

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']
        job_card_id = event['pathParameters']['id']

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

        # Construct exact requested structure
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
                "status": {
                    "currentStatus": current_status,
                    "nextActionDate": item.get('next_action_date', item.get('delivery_date', '')),
                    "additionalNotes": item.get('additional_notes', '')
                },
                "statusHistory": status_history
            }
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
**PUT /jobcards/{id}/status** — Move job card through workflow stages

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

# Valid status transitions
ALLOWED_TRANSITIONS = {
    'RFE':       ['ESTIMATE', 'WIP', 'CANCELLED'],
    'ESTIMATE':  ['WIP', 'CANCELLED'],
    'WIP':       ['READY', 'CANCELLED'],
    'READY':     ['INVOICED'],
    'INVOICED':  ['DELIVERED'],
}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']
        job_card_id = event['pathParameters']['id']
        body        = json.loads(event.get('body', '{}'))
        new_status  = body.get('status', '').upper()

        if not new_status:
            return respond(400, {'error': 'status is required'})

        # Fetch current job card to validate the transition
        current = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'}
        ).get('Item')

        if not current:
            return respond(404, {'error': 'Job card not found'})

        current_status = current.get('status', '')
        allowed = ALLOWED_TRANSITIONS.get(current_status, [])

        if new_status not in allowed:
            return respond(400, {
                'error': f'Cannot move from {current_status} to {new_status}',
                'allowed_transitions': allowed,
            })

        now = datetime.now(timezone.utc).isoformat()

        table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'},
            UpdateExpression='SET #status = :st, GSI1_SK = :gsi1sk, updated_at = :ua',
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={
                ':st':     new_status,
                ':gsi1sk': f'STATUS#{new_status}#{now}',
                ':ua':     now,
            },
        )

        return respond(200, {
            'message':      f'Status updated to {new_status}',
            'job_card_id':  job_card_id,
            'old_status':   current_status,
            'new_status':   new_status,
        })

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'error': 'Failed to update status'})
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
