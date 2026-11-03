import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-2'))
DYNAMODB_TABLE_NAME = os.environ.get('DYNAMODB_TABLE_NAME', 'JobCardData')

dynamodb = boto3.resource('dynamodb', region_name=REGION)
table = dynamodb.Table(DYNAMODB_TABLE_NAME)

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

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
        work = body.get('work', {})

        now = datetime.now(timezone.utc).isoformat()
        no_problem = work.get('noProblemMentioned', False)
        problems = work.get('problems', [])

        table.update_item(
            Key={
                'PK': f'WORKSHOP#{workshop_id}',
                'SK': f'JOBCARD#{job_card_id}',
            },
            UpdateExpression='''SET
                no_problem_mentioned = :npm,
                problems             = :probs,
                draft_step           = :ds,
                updated_at           = :ua''',
            ExpressionAttributeValues={
                ':npm':   no_problem,
                ':probs': problems,
                ':ds':    'WORK',
                ':ua':    now,
            }
        )

        return respond(200, {
            'message':     'Work details saved. Proceed to photo uploads.',
            'job_card_id': job_card_id,
            'status':      'DRAFT',
            'draft_step':  'WORK',
        })

    except ClientError as e:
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

