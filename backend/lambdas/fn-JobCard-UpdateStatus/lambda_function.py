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

