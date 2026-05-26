# MODULE 4: Job Card — Complete Setup Guide
## DynamoDB Table + Lambda Functions + API Gateway

> **Two Tables in this system:**
> - `MotoCultData` → Already created (Users, Workshops)
> - `JobCardData` → Creating NOW (Job Cards, Payments, Invoices, Inventory)

---

## PART 1: Create DynamoDB Table `JobCardData`

### Step 1.1 — Create the Table

1. Open **AWS Console** → Search **DynamoDB** → Click **Create table**
2. Fill in these details:

   | Field | Value |
   |---|---|
   | **Table name** | `JobCardData` |
   | **Partition key name** | `PK` |
   | **Partition key type** | `String` |
   | **Sort key name** | `SK` |
   | **Sort key type** | `String` |

3. Under **Table settings** → Select **Customize settings**
4. **Capacity mode** → Select **On-demand**
5. Click **Create table** → Wait for status **Active** (~30 seconds)

✅ Table created.

---

### Step 1.2 — Add GSI1 (Query by Status — for Kanban board)

1. Click on `JobCardData` table → Go to **Indexes** tab
2. Click **Create index**
3. Fill in:

   | Field | Value |
   |---|---|
   | **Partition key** | `GSI1_PK` |
   | **Partition key type** | `String` |
   | **Sort key** | `GSI1_SK` |
   | **Sort key type** | `String` |
   | **Index name** | `GSI1` |
   | **Attribute projections** | All |

4. Click **Create index** → Wait for status **Active**

✅ GSI1 created. Used for: filter job cards by status (DRAFT, RFE, WIP etc.)

---

### Step 1.3 — Add GSI2 (Query by Customer Mobile Number)

1. Same **Indexes** tab → Click **Create index** again
2. Fill in:

   | Field | Value |
   |---|---|
   | **Partition key** | `GSI2_PK` |
   | **Partition key type** | `String` |
   | **Sort key** | `GSI2_SK` |
   | **Sort key type** | `String` |
   | **Index name** | `GSI2` |
   | **Attribute projections** | All |

3. Click **Create index** → Wait for status **Active**

✅ GSI2 created. Used for: search all job cards by customer mobile number.

---

### Step 1.4 — Insert the Counter Record

This record generates sequential job card numbers like `MC-JC-000001`.

1. Go to `JobCardData` → Click **Explore table items** → Click **Create item**
2. Switch to **JSON view** (toggle top right)
3. Paste this:

```json
{
  "PK": {"S": "WORKSHOP#WS9FF058FD"},
  "SK": {"S": "COUNTER#JOBCARD"},
  "current_value": {"N": "0"}
}
```

> ⚠️ Replace `WS9FF058FD` with your actual `workshop_id` from `MotoCultData`.
> If you have multiple workshops later, create one counter record per workshop.

4. Click **Create item**

✅ Counter ready. First job card will be `MC-JC-000001`.

---

## PART 2: Create Lambda Functions

> **All 8 functions use these settings:**
> - Runtime: `Python 3.12`
> - Architecture: `x86_64`
> - Role: `gms-lambda-execution-role`
>
> **Environment variables for ALL functions:**
> | Key | Value |
> |---|---|
> | `DYNAMODB_TABLE_NAME` | `JobCardData` |
> | `AWS_REGION` | `ap-south-1` |

---

### Function 1: `fn-JobCard-InitDraft`
**Purpose:** User fills Page 1 (Vehicle details) → clicks Next → this runs

#### Create it:
1. AWS Console → **Lambda** → **Create function**
2. Name: `fn-JobCard-InitDraft` | Runtime: `Python 3.12`
3. Role: `gms-lambda-execution-role` → **Create function**
4. Paste this code:

```python
import boto3
import os
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']
        user_sub    = claims['sub']

        body    = json.loads(event.get('body', '{}'))
        vehicle = body.get('vehicle', {})

        if not vehicle.get('vehicleNumber'):
            return respond(400, {'error': 'vehicleNumber is required'})

        job_card_no = get_next_job_card_number(workshop_id)
        job_card_id = str(uuid.uuid4())
        now         = datetime.now(timezone.utc).isoformat()

        item = {
            'PK':          f'WORKSHOP#{workshop_id}',
            'SK':          f'JOBCARD#{job_card_id}',
            'GSI1_PK':     f'WORKSHOP#{workshop_id}',
            'GSI1_SK':     f'STATUS#DRAFT#{now}',
            'GSI2_PK':     f'MOBILE#UNKNOWN',
            'GSI2_SK':     f'JOBCARD#{now}',
            'entity_type': 'JOBCARD',
            'job_card_id': job_card_id,
            'job_card_no': job_card_no,
            'workshop_id': workshop_id,
            'created_by':  user_sub,
            'status':      'DRAFT',
            'draft_step':  'VEHICLE',
            # Vehicle fields
            'vehicle_number':  vehicle.get('vehicleNumber', ''),
            'meter_reading':   vehicle.get('meterReading', 0),
            'daily_running':   vehicle.get('dailyRunning', 0),
            'chassis_number':  vehicle.get('chassisNumber', ''),
            'engine_number':   vehicle.get('engineNumber', ''),
            'company':         vehicle.get('company', ''),
            'car_model':       vehicle.get('carModel', ''),
            'year':            vehicle.get('year', ''),
            'variant':         vehicle.get('variant', ''),
            'car_colour':      vehicle.get('carColour', ''),
            'fuel_type':       vehicle.get('fuelType', ''),
            'inside_workshop': vehicle.get('insideWorkshop', False),
            'work_type':       vehicle.get('workType', ''),
            'advisor':         vehicle.get('advisor', ''),
            'delivery_date':   vehicle.get('deliveryDate', ''),
            'created_at':      now,
            'updated_at':      now,
        }

        table.put_item(Item=item)

        return respond(201, {
            'message':     'Draft created',
            'job_card_id': job_card_id,
            'job_card_no': job_card_no,
            'status':      'DRAFT',
            'draft_step':  'VEHICLE',
        })

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def get_next_job_card_number(workshop_id):
    response = table.update_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': 'COUNTER#JOBCARD'},
        UpdateExpression='ADD current_value :inc',
        ExpressionAttributeValues={':inc': 1},
        ReturnValues='UPDATED_NEW'
    )
    count = int(response['Attributes']['current_value'])
    return f'MC-JC-{count:06d}'


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

5. Click **Deploy**
6. Go to **Configuration** → **Environment variables** → Add:
   - `DYNAMODB_TABLE_NAME` = `JobCardData`
   - `AWS_REGION` = `ap-south-1`
7. Click **Save**

✅ Function 1 done.

---

### Function 2: `fn-JobCard-SaveCustomer`
**Purpose:** User fills Page 2 (Customer details) → clicks Next → this runs

#### Create it:
1. Create new Lambda → Name: `fn-JobCard-SaveCustomer`
2. Same runtime/role → Paste this code:

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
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
                customer_name    = :cn,
                mobile           = :mob,
                alternate_number = :alt,
                customer_email   = :cem,
                house            = :house,
                area             = :area,
                city             = :city,
                #st              = :state,
                pincode          = :pin,
                driver_name      = :drv,
                birth_date       = :bd,
                customer_type    = :ct,
                GSI2_PK          = :gsi2pk,
                GSI2_SK          = :gsi2sk,
                draft_step       = :ds,
                updated_at       = :ua
            ''',
            ExpressionAttributeNames={'#st': 'state'},
            ExpressionAttributeValues={
                ':cn':     customer.get('customerName', ''),
                ':mob':    customer.get('mobile', ''),
                ':alt':    customer.get('alternateNumber', ''),
                ':cem':    customer.get('email', ''),
                ':house':  customer.get('house', ''),
                ':area':   customer.get('area', ''),
                ':city':   customer.get('city', ''),
                ':state':  customer.get('state', ''),
                ':pin':    customer.get('pincode', ''),
                ':drv':    customer.get('driverName', ''),
                ':bd':     customer.get('birthDate', ''),
                ':ct':     customer.get('customerType', 'individual'),
                ':gsi2pk': f"MOBILE#{customer.get('mobile', '')}",
                ':gsi2sk': f'JOBCARD#{now}',
                ':ds':     'CUSTOMER',
                ':ua':     now,
            },
            ConditionExpression='attribute_exists(PK)',
        )

        return respond(200, {
            'message':    'Customer saved',
            'job_card_id': job_card_id,
            'draft_step': 'CUSTOMER',
        })

    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return respond(404, {'error': 'Job card not found'})
        return respond(500, {'error': str(e)})
    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

3. Deploy → Add same environment variables → Save

✅ Function 2 done.

---

### Function 3: `fn-JobCard-SaveWork`
**Purpose:** User fills Page 3 (Problems) → clicks Submit → job card goes LIVE as RFE

#### Create it:
1. Create new Lambda → Name: `fn-JobCard-SaveWork`
2. Paste this code:

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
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
        work        = body.get('work', {})

        now = datetime.now(timezone.utc).isoformat()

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
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={
                ':npm':    work.get('noProblemMentioned', False),
                ':probs':  work.get('problems', []),
                ':st':     'RFE',
                ':ds':     'COMPLETE',
                ':gsi1sk': f'STATUS#RFE#{now}',
                ':ua':     now,
            },
            ConditionExpression='attribute_exists(PK)',
        )

        return respond(200, {
            'message':     'Job card is now live',
            'job_card_id': job_card_id,
            'status':      'RFE',
        })

    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return respond(404, {'error': 'Job card not found'})
        return respond(500, {'error': str(e)})
    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

3. Deploy → Add env variables → Save

✅ Function 3 done.

---

### Function 4: `fn-JobCard-List`
**Purpose:** Get all job cards — filtered by status for Kanban board

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

VALID_STATUSES = ['DRAFT','RFE','ESTIMATE','WIP','READY','INVOICED','DELIVERED','CANCELLED']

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
            return respond(400, {'error': f'Invalid status. Valid: {VALID_STATUSES}'})

        if status:
            response = table.query(
                IndexName='GSI1',
                KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                       Key('GSI1_SK').begins_with(f'STATUS#{status}#'),
                ScanIndexForward=False,
            )
        else:
            response = table.query(
                KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                       Key('SK').begins_with('JOBCARD#'),
                ScanIndexForward=False,
            )

        items = response.get('Items', [])

        mapped_jobcards = []
        for item in items:
            job_card_id = item.get('job_card_id', '')

            # Query payments associated with this job card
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

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```,StartLine:428,TargetContent:

✅ Function 4 done.

---

### Function 5: `fn-JobCard-GetById`
**Purpose:** Fetch one complete job card with all its payments

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

# Use REGION instead of AWS_REGION as requested
dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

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

        result = table.get_item(
            Key={
                'PK': f'WORKSHOP#{workshop_id}',
                'SK': f'JOBCARD#{job_card_id}',
            }
        )
        item = result.get('Item')
        if not item:
            return respond(404, {'error': 'Job card not found'})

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

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

✅ Function 5 done.

---

### Function 6: `fn-JobCard-UpdateStatus`
**Purpose:** Move job card through stages: RFE → WIP → READY → INVOICED → DELIVERED

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

ALLOWED_TRANSITIONS = {
    'RFE':      ['ESTIMATE', 'WIP', 'CANCELLED'],
    'ESTIMATE': ['WIP', 'CANCELLED'],
    'WIP':      ['READY', 'CANCELLED'],
    'READY':    ['INVOICED'],
    'INVOICED': ['DELIVERED'],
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

        current = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_card_id}'}
        ).get('Item')

        if not current:
            return respond(404, {'error': 'Job card not found'})

        current_status = current.get('status', '')
        allowed        = ALLOWED_TRANSITIONS.get(current_status, [])

        if new_status not in allowed:
            return respond(400, {
                'error': f'Cannot change from {current_status} to {new_status}',
                'allowed': allowed,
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
            'message':    f'Status updated: {current_status} → {new_status}',
            'job_card_id': job_card_id,
            'new_status': new_status,
        })

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

✅ Function 6 done.

---

### Function 7: `fn-JobCard-AddPayment`
**Purpose:** Add a payment to a job card at any time

```python
import boto3
import os
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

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
            return respond(400, {'error': f'method must be one of: {VALID_METHODS}'})

        payment_id = str(uuid.uuid4())
        now        = datetime.now(timezone.utc).isoformat()

        table.put_item(Item={
            'PK':            f'JOBCARD#{job_card_id}',
            'SK':            f'PAYMENT#{payment_id}',
            'entity_type':   'PAYMENT',
            'payment_id':    payment_id,
            'job_card_id':   job_card_id,
            'method':        payment.get('method'),
            'bank_name':     payment.get('bankName', ''),
            'cheque_number': payment.get('chequeNumber', ''),
            'amount':        payment.get('amount'),
            'payment_date':  payment.get('date', now[:10]),
            'created_by':    user_sub,
            'created_at':    now,
        })

        return respond(201, {
            'message':    'Payment recorded',
            'payment_id': payment_id,
            'amount':     payment.get('amount'),
        })

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

✅ Function 7 done.

---

### Function 8: `fn-JobCard-GetPayments`
**Purpose:** Get all payments for a job card + total paid amount

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        job_card_id = event['pathParameters']['id']

        payments = table.query(
            KeyConditionExpression=Key('PK').eq(f'JOBCARD#{job_card_id}') &
                                   Key('SK').begins_with('PAYMENT#'),
            ScanIndexForward=True,
        ).get('Items', [])

        total_paid = sum(float(p.get('amount', 0)) for p in payments)

        return respond(200, {
            'payments':   payments,
            'count':      len(payments),
            'total_paid': total_paid,
        })

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'error': str(e)})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }
```

✅ Function 8 done.

---

### Function 9: `fn-JobCard-SaveVehicle`
**Purpose:** Update/edit vehicle details on an existing job card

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

        now = datetime.now(timezone.utc).isoformat()

        table.update_item(
            Key={
                'PK': f'WORKSHOP#{workshop_id}',
                'SK': f'JOBCARD#{job_card_id}',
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

✅ Function 9 done.

---

## PART 3: Add Routes in API Gateway

1. Go to **API Gateway** → `GarageAPI`
2. Add these resources and methods one by one:

```
/jobcards
    POST   → fn-JobCard-InitDraft       [CognitoAuthorizer]
    GET    → fn-JobCard-List            [CognitoAuthorizer]

/jobcards/{id}
    GET    → fn-JobCard-GetById         [CognitoAuthorizer]

/jobcards/{id}/vehicle
    PUT    → fn-JobCard-SaveVehicle     [CognitoAuthorizer]

/jobcards/{id}/customer
    PUT    → fn-JobCard-SaveCustomer    [CognitoAuthorizer]

/jobcards/{id}/work
    PUT    → fn-JobCard-SaveWork        [CognitoAuthorizer]

/jobcards/{id}/status
    PUT    → fn-JobCard-UpdateStatus    [CognitoAuthorizer]

/jobcards/{id}/payments
    POST   → fn-JobCard-AddPayment      [CognitoAuthorizer]
    GET    → fn-JobCard-GetPayments     [CognitoAuthorizer]
```

3. **Enable CORS** on each resource:
   - Click resource → **Actions** → **Enable CORS** → **Yes, replace**

4. **Deploy API**:
   - **Actions** → **Deploy API** → Stage: `dev` → **Deploy**

---

## PART 4: Test the Full Flow

### Test 1 — Create Draft (Page 1)
**POST** `https://<api-url>/dev/jobcards`

Headers:
```
Authorization: <user JWT token>
Content-Type: application/json
```

Body:
```json
{
  "vehicle": {
    "vehicleNumber": "KA01AB1234",
    "meterReading": 54890,
    "company": "Maruti",
    "carModel": "Swift",
    "fuelType": "Petrol",
    "workType": "Service",
    "advisor": "Rakesh",
    "deliveryDate": "2026-05-25"
  }
}
```

Expected response:
```json
{
  "message": "Draft created",
  "job_card_id": "abc-123",
  "job_card_no": "MC-JC-000001",
  "status": "DRAFT"
}
```

### Test 2 — Save Customer (Page 2)
**PUT** `https://<api-url>/dev/jobcards/abc-123/customer`
```json
{
  "customer": {
    "customerName": "Rahul Verma",
    "mobile": "9876543210",
    "city": "Bengaluru",
    "state": "Karnataka"
  }
}
```

### Test 3 — Save Work & Activate (Page 3)
**PUT** `https://<api-url>/dev/jobcards/abc-123/work`
```json
{
  "work": {
    "noProblemMentioned": false,
    "problems": ["Engine noise", "Brake issue"]
  }
}
```

Expected: `status = "RFE"` — Job card is now live! ✅

---

## Summary Checklist

- [ ] `JobCardData` table created with PK + SK
- [ ] GSI1 added (for status filter)
- [ ] GSI2 added (for mobile search)
- [ ] Counter record inserted for your workshop
- [ ] `fn-JobCard-InitDraft` created & deployed
- [ ] `fn-JobCard-SaveCustomer` created & deployed
- [ ] `fn-JobCard-SaveWork` created & deployed
- [ ] `fn-JobCard-List` created & deployed
- [ ] `fn-JobCard-GetById` created & deployed
- [ ] `fn-JobCard-UpdateStatus` created & deployed
- [ ] `fn-JobCard-AddPayment` created & deployed
- [ ] `fn-JobCard-GetPayments` created & deployed
- [ ] All routes added in API Gateway
- [ ] CORS enabled on all resources
- [ ] API redeployed to `dev` stage
- [ ] Tested all 3 pages end to end ✅
