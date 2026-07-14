import os
import json
import argparse
import requests
from datetime import datetime
from typing import Dict, List, Optional

def get_email_history(
    limit: Optional[int] = None,
    to: Optional[str] = None,
    from_email: Optional[str] = None,
    status: Optional[str] = None,
    tags: Optional[List[Dict]] = None,
    last_id: Optional[str] = None
) -> List[Dict]:
    """
    Get email history with optional filters.
    
    Args:
        limit: Maximum number of emails to return (default: API default)
        to: Filter by recipient email
        from_email: Filter by sender email
        status: Filter by email status (delivered, failed, etc.)
        tags: Filter by email tags
        last_id: Get emails after this ID (for pagination)
    """
    api_key = os.environ.get("RESEND_API_KEY")
    if not api_key:
        raise ValueError("RESEND_API_KEY environment variable is required")
    
    # Prepare query parameters
    params = {}
    if limit is not None:
        params["limit"] = limit
    if to:
        params["to"] = to
    if from_email:
        params["from"] = from_email
    if status:
        params["status"] = status
    if tags:
        params["tags"] = tags
    if last_id:
        params["last_id"] = last_id
    
    try:
        # Get emails with the specified filters
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        response = requests.get(
            "https://api.resend.com/emails",
            headers=headers,
            params=params
        )
        response.raise_for_status()
        return response.json().get("data", [])
    except Exception as e:
        print(f"Failed to get email history: {str(e)}")
        return []

def format_output(emails: List[Dict], output_format: str = "text") -> str:
    """Format the email history output in text or JSON format."""
    if output_format == "json":
        return json.dumps(emails, indent=2)
    
    # Text format
    if not emails:
        return "No emails found."
    
    output = []
    for email in emails:
        created_at = datetime.fromisoformat(email.get("created_at", "").replace("Z", "+00:00"))
        status = email.get("status", "unknown")
        subject = email.get("subject", "No subject")
        to = ", ".join(email.get("to", []))
        from_addr = email.get("from", "")
        
        output.append(f"ID: {email.get('id', 'N/A')}")
        output.append(f"Date: {created_at.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        output.append(f"Status: {status}")
        output.append(f"From: {from_addr}")
        output.append(f"To: {to}")
        output.append(f"Subject: {subject}")
        
        if email.get("tags"):
            tags = [f"{t['name']}={t['value']}" for t in email.get("tags", [])]
            output.append(f"Tags: {', '.join(tags)}")
            
        output.append("-" * 50)
    
    return "\n".join(output)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Get email history from Resend.com')
    parser.add_argument('--limit', type=int, help='Maximum number of emails to return')
    parser.add_argument('--to', help='Filter by recipient email')
    parser.add_argument('--from', dest='from_email', help='Filter by sender email')
    parser.add_argument('--status', help='Filter by email status (delivered, failed, etc.)')
    parser.add_argument('--tags', help='Filter by tags in format key1=value1,key2=value2')
    parser.add_argument('--last-id', help='Get emails after this ID (for pagination)')
    parser.add_argument('--format', choices=['text', 'json'], default='text',
                      help='Output format (text or json)')
    
    args = parser.parse_args()
    
    # Process tags if provided
    tags = None
    if args.tags:
        tags = []
        for tag_pair in args.tags.split(','):
            key, value = tag_pair.split('=')
            tags.append({"name": key.strip(), "value": value.strip()})
    
    # Get email history
    emails = get_email_history(
        limit=args.limit,
        to=args.to,
        from_email=args.from_email,
        status=args.status,
        tags=tags,
        last_id=args.last_id
    )
    
    # Format and print output
    print(format_output(emails, args.format))