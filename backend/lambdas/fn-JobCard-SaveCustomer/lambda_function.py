import base64
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError
from cors_utils import handle_preflight, respond as cors_respond

dynamodb = boto3.resource('dynamodb', region_name=os.environ.get('REGION', os.environ.get('AWS_REGION', 'ap-south-2')))
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])


def lambda_handler(event, context):
    preflight = handle_preflight(event)
    if preflight:
        return preflight

    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims['custom:workshop_id']
        job_card_id = event['pathParameters']['id']

        raw_body = event.get('body') or '{}'
        if event.get('isBase64Encoded'):
            raw_body = base64.b64decode(raw_body).decode('utf-8')
        body     = json.loads(raw_body)
        customer = body.get('customer', {})

        if not customer.get('customerName') or not customer.get('mobile'):
            return cors_respond(400, {'error': 'customerName and mobile are required'}, event)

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

        return cors_respond(200, {
            'message':     'Customer saved',
            'job_card_id': job_card_id,
            'draft_step':  'CUSTOMER',
        }, event)

    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return cors_respond(404, {'error': 'Job card not found'}, event)
        return cors_respond(500, {'error': str(e)}, event)
    except Exception as e:
        print(f'Error: {e}')
        return cors_respond(500, {'error': str(e)}, event)
