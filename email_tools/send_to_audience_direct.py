import os
import json
import argparse
import requests
from pathlib import Path
from jinja2 import Environment, FileSystemLoader

# This script is designed to be compliant with the CAN-SPAM Act:
# 1. It uses accurate header information (from, subject, etc.)
# 2. The subject line accurately reflects the content
# 3. The email includes a physical postal address
# 4. It provides a clear way to opt out via the {{{RESEND_UNSUBSCRIBE_URL}}} variable
# 5. Opt-out requests are handled automatically by Resend

def load_template(template_dir: str, template_name: str) -> str:
    """Load a Jinja2 template from the specified directory."""
    env = Environment(loader=FileSystemLoader(template_dir))
    return env.get_template(template_name)

def send_broadcast_to_audience(
    template_dir: str,
    audience_id: str,
    from_email: str = "Acme Company <hello@acme.example>",
    reply_to: str = None,
    topic_id: str = None,
    tags=None,
    scheduled_at=None,
    test_mode=False
):
    """
    Send a broadcast email to a Resend audience using the direct API.
    
    Args:
        template_dir: Path to directory containing email templates
        audience_id: Resend audience ID
        from_email: Sender email address (with optional name)
        topic_id: Optional topic ID to send to contacts subscribed to a specific topic
        tags: Optional list of tags for email tracking
        scheduled_at: Optional scheduling time (ISO 8601 or natural language)
        test_mode: If True, don't actually send the broadcast
    """
    if not os.environ.get("RESEND_API_KEY"):
        raise ValueError("RESEND_API_KEY environment variable is required")
    
    api_key = os.environ["RESEND_API_KEY"]
    
    # Load templates
    subject_template = load_template(template_dir, "subject.jinja2")
    body_template = load_template(template_dir, "body.jinja2")
    
    # Render templates with empty context (no personalization for broadcasts)
    # Note: The {{{RESEND_UNSUBSCRIBE_URL}}} variable will be automatically replaced by Resend
    subject = subject_template.render()
    html_body = body_template.render(name="")  # Using empty name as fallback
    
    # Create broadcast
    try:
        # Prepare the broadcast data
        broadcast_data = {
            "name": subject,
            "from": from_email,
            "subject": subject,
            "html": html_body,
            "audience_id": audience_id
        }
        
        if reply_to:
            broadcast_data["reply_to"] = reply_to

        if topic_id:
            broadcast_data["topic_id"] = topic_id
        
        if tags:
            broadcast_data["tags"] = tags
        
        if test_mode:
            print("TEST MODE: Would create broadcast with the following data:")
            print(json.dumps(broadcast_data, indent=2))
            return "test-mode-broadcast-id"
        
        # Create the broadcast using direct API call
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        # Step 1: Create the broadcast
        create_response = requests.post(
            "https://api.resend.com/broadcasts",
            headers=headers,
            json=broadcast_data
        )
        
        if create_response.status_code != 200:
            print(f"Error creating broadcast: {create_response.text}")
            return None
            
        broadcast_data = create_response.json()
        broadcast_id = broadcast_data.get("id")
        
        if not broadcast_id:
            print(f"Error: No broadcast ID returned: {broadcast_data}")
            return None
            
        print(f"Broadcast created with ID: {broadcast_id}")
        
        # Step 2: Send the broadcast
        send_payload = {}
        if scheduled_at:
            send_payload["scheduled_at"] = scheduled_at
            
        send_response = requests.post(
            f"https://api.resend.com/broadcasts/{broadcast_id}/send",
            headers=headers,
            json=send_payload if send_payload else None
        )
        
        if send_response.status_code != 200:
            print(f"Error sending broadcast: {send_response.text}")
            print("\nThe broadcast was created but could not be sent automatically.")
            print("To send it manually:")
            print("1. Go to the Resend dashboard: https://resend.com/broadcasts")
            print(f"2. Find the broadcast with ID: {broadcast_id}")
            print("3. Click on the broadcast and use the 'Send' button")
            return broadcast_id
            
        print(f"Broadcast sent successfully: {send_response.text}")
        return broadcast_id
        
    except Exception as e:
        print(f"Error with broadcast: {str(e)}")
        
        # If we hit a quota limit, suggest using the CSV method instead
        if "quota" in str(e).lower():
            print("\nSuggestion: You've hit the Resend quota limit. Try using the CSV method instead:")
            print("python send_email.py test_recipients.csv email_tools/templates/20260601-newsletter --from-email=\"Acme Company <hello@acme.example>\" --batch-size=1")
        
        return None

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Send email to a Resend audience')
    parser.add_argument('template_dir', help='Path to directory containing email templates')
    parser.add_argument('--audience-id', required=True, help='Resend audience ID')
    parser.add_argument('--topic-id', help='Optional topic ID to filter to contacts subscribed to that topic')
    parser.add_argument('--from-email', help='Sender email address (with optional name)',
                      default="Acme Company <hello@acme.example>")
    parser.add_argument('--reply-to', help='Reply-to email address (e.g. hello@acme.example)')
    parser.add_argument('--scheduled-at', help='Schedule time (ISO 8601 or natural language like "in 5 minutes")')
    parser.add_argument('--tags', help='Email tags in format key1=value1,key2=value2')
    parser.add_argument('--test', action='store_true', help='Test mode - do not actually send')
    
    args = parser.parse_args()
    
    # Process tags if provided
    tags = None
    if args.tags:
        tags = []
        for tag_pair in args.tags.split(','):
            key, value = tag_pair.split('=')
            tags.append({"name": key.strip(), "value": value.strip()})
    
    broadcast_id = send_broadcast_to_audience(
        template_dir=args.template_dir,
        audience_id=args.audience_id,
        from_email=args.from_email,
        reply_to=args.reply_to,
        topic_id=args.topic_id,
        tags=tags,
        scheduled_at=args.scheduled_at,
        test_mode=args.test
    )
    
    if broadcast_id:
        if args.test:
            print(f"Test successful - broadcast would be created with ID: {broadcast_id}")
        else:
            print(f"Successfully created broadcast with ID: {broadcast_id}")
            print("Check the Resend dashboard to confirm the broadcast status.")
    else:
        print("Failed to create broadcast")