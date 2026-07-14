# Webhook Automation for Bounced Emails

This guide explains how to automate bounce email collection and deletion using Resend webhooks, OpenHands SDK agent, and human-in-the-loop approval.

## 🎯 Goal

Automatically collect bounced emails via webhooks, have an AI agent generate daily reports, allow human review, and execute deletions with approval.

---

## 🏗️ Architecture Overview

```
Resend → Webhook → Database → Daily Agent → Human Review → Deletion
         (Vercel)  (Supabase)  (Cron + AI)   (Slack/UI)    (Script)
```

### Components

1. **Webhook Receiver** - Captures bounce events in real-time
2. **Database** - Stores bounce data for review
3. **Daily Agent** - Uses OpenHands SDK to analyze and report
4. **Human Review** - Approves/rejects deletions via UI/Slack
5. **Deletion Script** - Removes approved emails from Resend

---

## 📋 Implementation Steps

### Step 1: Set Up Webhook Receiver

**Host on Vercel** (serverless function)

**File: `api/webhooks/bounce.ts`**
```typescript
import { Resend } from 'resend';
import { createClient } from '@supabase/supabase-js';

const supabase = createClient(
  process.env.SUPABASE_URL!,
  process.env.SUPABASE_KEY!
);

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }

  const event = req.body;

  // Only process bounce events
  if (event.type === 'email.bounced') {
    const { email_id, to, subject, bounce } = event.data;
    
    // Store in database
    await supabase.from('bounced_emails').insert({
      email_address: to[0],
      email_id,
      subject,
      bounce_type: bounce.type, // "Permanent" or "Transient"
      bounce_subtype: bounce.subType,
      bounce_reason: bounce.message,
      received_at: new Date().toISOString(),
      reviewed: false,
      approved_for_deletion: false
    });
  }

  return res.status(200).json({ received: true });
}
```

**Register webhook in Resend:**
- URL: `https://your-app.vercel.app/api/webhooks/bounce`
- Events: `email.bounced`

---

### Step 2: Create Database Schema

**Supabase table: `bounced_emails`**

```sql
CREATE TABLE bounced_emails (
  id SERIAL PRIMARY KEY,
  email_address TEXT NOT NULL,
  email_id TEXT,
  subject TEXT,
  bounce_type TEXT, -- "Permanent" or "Transient"
  bounce_subtype TEXT,
  bounce_reason TEXT,
  received_at TIMESTAMP,
  reviewed BOOLEAN DEFAULT false,
  approved_for_deletion BOOLEAN DEFAULT false,
  deleted_at TIMESTAMP,
  created_at TIMESTAMP DEFAULT NOW()
);

-- Index for faster queries
CREATE INDEX idx_reviewed ON bounced_emails(reviewed, bounce_type);
```

---

### Step 3: Build Daily Review Agent (OpenHands SDK)

**File: `agent/bounce_reviewer.py`**

```python
from openhands_sdk import Agent, Task
from supabase import create_client
import csv
from datetime import datetime

# Initialize Supabase
supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_KEY"]
)

# Initialize OpenHands Agent
agent = Agent(
    name="bounce-reviewer",
    instructions="""
    You are a bounce email reviewer. Your job:
    1. Query unreviewed hard bounces from database
    2. Categorize by newsletter vs transactional
    3. Generate CSV report with recommendations
    4. Send report to human for approval
    """
)

def generate_daily_report():
    # Query unreviewed permanent bounces
    result = supabase.table('bounced_emails').select('*').eq(
        'reviewed', False
    ).eq(
        'bounce_type', 'Permanent'
    ).execute()
    
    bounces = result.data
    
    if not bounces:
        print("No new hard bounces today!")
        return
    
    # Categorize bounces
    newsletter_bounces = []
    transactional_bounces = []
    
    for bounce in bounces:
        subject = bounce['subject'].lower()
        if 'verify' in subject or 'welcome' in subject:
            transactional_bounces.append(bounce)
        else:
            newsletter_bounces.append(bounce)
    
    # Generate report CSV
    report_file = f"bounce_report_{datetime.now().strftime('%Y%m%d')}.csv"
    with open(report_file, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['email', 'subject', 'bounce_reason', 'recommendation'])
        writer.writeheader()
        
        for bounce in newsletter_bounces:
            writer.writerow({
                'email': bounce['email_address'],
                'subject': bounce['subject'],
                'bounce_reason': bounce['bounce_reason'],
                'recommendation': 'DELETE - Newsletter bounce'
            })
        
        for bounce in transactional_bounces:
            writer.writerow({
                'email': bounce['email_address'],
                'subject': bounce['subject'],
                'bounce_reason': bounce['bounce_reason'],
                'recommendation': 'KEEP - Transactional email'
            })
    
    # Send report for human review
    send_to_slack(report_file, newsletter_bounces, transactional_bounces)
    
    return report_file

def send_to_slack(report_file, newsletter, transactional):
    """Send report to Slack with approval buttons"""
    # TODO: Implement Slack webhook
    message = f"""
    📊 **Daily Bounce Report**
    
    Newsletter bounces (recommend delete): {len(newsletter)}
    Transactional bounces (keep): {len(transactional)}
    
    Review the CSV and click APPROVE to delete newsletter bounces.
    """
    # Attach CSV to Slack message with approval buttons

if __name__ == "__main__":
    generate_daily_report()
```

---

### Step 4: Set Up Daily Cron Job

**File: `vercel.json`**
```json
{
  "crons": [
    {
      "path": "/api/cron/review-bounces",
      "schedule": "0 9 * * *"
    }
  ]
}
```

**File: `api/cron/review-bounces.ts`**
```typescript
import { exec } from 'child_process';
import { promisify } from 'util';

const execAsync = promisify(exec);

export default async function handler(req, res) {
  // Verify cron secret
  if (req.headers.authorization !== `Bearer ${process.env.CRON_SECRET}`) {
    return res.status(401).json({ error: 'Unauthorized' });
  }

  try {
    // Run agent script
    const { stdout, stderr } = await execAsync('python agent/bounce_reviewer.py');
    
    console.log('Agent output:', stdout);
    if (stderr) console.error('Agent errors:', stderr);
    
    return res.status(200).json({ success: true, output: stdout });
  } catch (error) {
    console.error('Cron error:', error);
    return res.status(500).json({ error: error.message });
  }
}
```

---

### Step 5: Human Review Interface

**Simple approval page or Slack bot**

**Option A: Slack Bot with Buttons**
```typescript
// Slack message with approval buttons
{
  "text": "Daily Bounce Report",
  "blocks": [
    {
      "type": "section",
      "text": {
        "type": "mrkdwn",
        "text": "*Newsletter bounces found:* 23\n*Transactional bounces:* 5"
      }
    },
    {
      "type": "actions",
      "elements": [
        {
          "type": "button",
          "text": { "type": "plain_text", "text": "Approve Deletion" },
          "style": "danger",
          "action_id": "approve_deletion"
        },
        {
          "type": "button",
          "text": { "type": "plain_text", "text": "Review CSV" },
          "action_id": "review_csv"
        }
      ]
    }
  ]
}
```

**Option B: Simple Web UI**
```typescript
// File: pages/review.tsx
export default function ReviewPage() {
  const [bounces, setBounces] = useState([]);
  
  const handleApprove = async () => {
    // Mark bounces as approved in database
    await fetch('/api/approve-bounces', {
      method: 'POST',
      body: JSON.stringify({ bounceIds })
    });
    
    // Trigger deletion
    await fetch('/api/delete-approved', { method: 'POST' });
  };
  
  return (
    <div>
      <h1>Daily Bounce Review</h1>
      <table>{/* Show bounces */}</table>
      <button onClick={handleApprove}>Approve Deletion</button>
    </div>
  );
}
```

---

### Step 6: Execute Deletion

**File: `api/delete-approved.ts`**
```typescript
import { exec } from 'child_process';
import { createClient } from '@supabase/supabase-js';

const supabase = createClient(
  process.env.SUPABASE_URL!,
  process.env.SUPABASE_KEY!
);

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }

  // Get approved bounces
  const { data: approved } = await supabase
    .from('bounced_emails')
    .select('email_address')
    .eq('approved_for_deletion', true)
    .eq('deleted_at', null);

  if (!approved || approved.length === 0) {
    return res.status(200).json({ message: 'No emails to delete' });
  }

  // Create CSV for deletion script
  const csv = approved.map(b => b.email_address).join('\n');
  await fs.writeFile('/tmp/to_delete.csv', `email\n${csv}`);

  // Run deletion script
  exec(
    'python scripts/remove_emails_from_csv.py --csv /tmp/to_delete.csv --no-dry-run',
    { env: { ...process.env, RESEND_API_KEY: process.env.RESEND_API_KEY } },
    async (error, stdout, stderr) => {
      if (error) {
        console.error('Deletion error:', error);
        return res.status(500).json({ error: error.message });
      }

      // Mark as deleted in database
      await supabase
        .from('bounced_emails')
        .update({ deleted_at: new Date().toISOString() })
        .in('email_address', approved.map(b => b.email_address));

      return res.status(200).json({
        success: true,
        deleted: approved.length,
        output: stdout
      });
    }
  );
}
```

---

## 🗂️ Repository Structure

```
your-repo/
├── api/
│   ├── webhooks/
│   │   └── bounce.ts           # Webhook receiver
│   ├── cron/
│   │   └── review-bounces.ts   # Daily agent trigger
│   ├── approve-bounces.ts      # Human approval endpoint
│   └── delete-approved.ts      # Execute deletion
├── agent/
│   └── bounce_reviewer.py      # OpenHands SDK agent
├── scripts/
│   └── remove_emails_from_csv.py  # Deletion script (already exists)
├── pages/
│   └── review.tsx              # Optional: Web UI for review
├── supabase/
│   └── migrations/
│       └── 001_create_bounces_table.sql
├── vercel.json                 # Cron configuration
└── package.json
```

---

## 🚀 Deployment Guide

### 1. Set Up Vercel Project

```bash
# Install Vercel CLI
npm i -g vercel

# Deploy
vercel

# Set environment variables
vercel env add RESEND_API_KEY
vercel env add SUPABASE_URL
vercel env add SUPABASE_KEY
vercel env add CRON_SECRET
```

### 2. Set Up Supabase

1. Create account at [supabase.com](https://supabase.com)
2. Create new project
3. Run migration SQL from above
4. Copy URL and API key to Vercel

### 3. Register Webhook in Resend

1. Go to [resend.com/webhooks](https://resend.com/webhooks)
2. Add endpoint: `https://your-app.vercel.app/api/webhooks/bounce`
3. Select event: `email.bounced`
4. Save webhook

### 4. Test the Flow

1. Send test email that will bounce
2. Check Supabase - should see bounce recorded
3. Wait for daily cron (or trigger manually)
4. Check Slack/UI for report
5. Approve deletion
6. Verify emails deleted from Resend

---

## 📊 Daily Workflow

**9 AM (Automated):**
1. Cron job triggers agent
2. Agent queries new hard bounces from database
3. Agent categorizes (newsletter vs transactional)
4. Agent generates CSV report
5. Slack message sent with summary + CSV

**Human Reviews:**
1. Human opens Slack/web UI
2. Reviews bounce list
3. Clicks "Approve Deletion" button

**Agent Executes:**
1. Marks approved bounces in database
2. Generates CSV for deletion
3. Runs `remove_emails_from_csv.py`
4. Updates database with deletion timestamp
5. Sends confirmation to Slack

---

## 🔒 Security Considerations

- **Webhook verification**: Verify Resend webhook signatures
- **Cron secret**: Protect cron endpoint with secret token
- **Database access**: Use row-level security in Supabase
- **Human approval**: Require explicit approval before deletion
- **Audit log**: Keep deletion history in database

---

## 💰 Cost Estimate

**Free tier:**
- Vercel: Free (hobby plan)
- Supabase: Free (500MB database)
- Resend: Free webhooks
- OpenHands SDK: Free for basic usage

**Paid (optional):**
- Slack: Free or $7/user/month
- Vercel Pro: $20/month (if needed)

---

## 🎓 For Frontend Developers

**Skills needed:**
- ✅ Next.js/TypeScript (you already know this!)
- ✅ Basic SQL (copy/paste the schema above)
- ✅ Environment variables (Vercel UI is simple)
- ⚠️ Python basics (for agent script - mostly copy/paste)

**What's easy:**
- Deploying to Vercel (one command)
- Creating webhook endpoints (like API routes)
- Building review UI (standard React)

**What might be new:**
- Setting up Supabase (but UI is friendly)
- Running cron jobs (Vercel handles it)
- Python agent script (can use mostly as-is)

---

## 🆘 Troubleshooting

**Webhook not receiving events:**
- Check webhook URL is correct
- Verify webhook is enabled in Resend
- Check Vercel logs: `vercel logs`

**Cron not running:**
- Verify `vercel.json` cron configuration
- Check cron secret is set
- View cron logs in Vercel dashboard

**Agent errors:**
- Check Python dependencies are installed
- Verify Supabase credentials
- Check agent logs in Vercel

**Deletion failing:**
- Verify RESEND_API_KEY is set
- Check rate limiting (1 req/sec)
- Review deletion script logs

---

## 📚 Resources

- [Resend Webhooks](https://resend.com/docs/webhooks)
- [Vercel Cron Jobs](https://vercel.com/docs/cron-jobs)
- [Supabase Quickstart](https://supabase.com/docs/guides/getting-started)
- [OpenHands SDK](https://docs.openhands.dev/sdk)
- [Slack Block Kit](https://api.slack.com/block-kit)

---

## 🎯 Next Steps

1. **Start simple**: Set up webhook receiver first
2. **Test with prints**: Log events to Vercel console
3. **Add database**: Store bounces in Supabase
4. **Build UI**: Create simple review page
5. **Add agent**: Integrate OpenHands SDK last
6. **Automate**: Set up cron and approval flow

**Questions?** Refer to the resources above or ask in the team!
