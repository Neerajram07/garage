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
        body    = json.loads(raw_body)
        vehicle = body.get('vehicle', {})

        if not vehicle.get('vehicleNumber'):
            return cors_respond(400, {'error': 'vehicleNumber is required'}, event)

        pk_key = f'WORKSHOP#{workshop_id}'
        sk_key = f'JOBCARD#{job_card_id}'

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
                #yr              = :yr,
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

        return cors_respond(200, {
            'message':     'Vehicle details updated',
            'job_card_id': job_card_id,
        }, event)

    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return cors_respond(404, {'error': 'Job card not found'}, event)
        print(f'DynamoDB error: {e}')
        return cors_respond(500, {'error': str(e)}, event)
    except Exception as e:
        print(f'Unexpected error: {e}')
        return cors_respond(500, {'error': str(e)}, event)
