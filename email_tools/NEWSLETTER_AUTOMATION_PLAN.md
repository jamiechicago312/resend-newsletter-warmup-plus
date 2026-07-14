# Newsletter Automation Plan

This document outlines the plan to automate the newsletter workflow, reducing manual steps while maintaining safety for production sends.

## Current State

### Already Automated (GitHub Action)

1. **Newsletter generation**: Issue → `/create-newsletter` → Acme Company generates templates → Draft PR created
2. **Validation**: Checks for release notes, validates YAML manifest
3. **PR creation**: Automatic branch and draft PR with `subject.jinja2`, `body.jinja2`, `draft.md`

### Still Manual (Pain Points)

| Step | Current Process | Pain Point |
|------|-----------------|------------|
| Notion sync | Copy `draft.md` to Notion → Team edits → Ask Acme Company to sync back | Manual copy/paste, manual sync request |
| Test send | Open terminal, run `send_to_audience_direct.py` with test audience ID | Requires terminal/IDE access |
| Visual QA | Check browser light mode + mobile dark mode | Manual (keep as-is, subjective) |
| Production send | Run script with production audience ID | Requires terminal, risk of accidental send |

## Proposed Automation

### Phase 1: Notion Integration (Bidirectional)

#### Part A: Auto-Create Notion Page (After Newsletter Generation)

**Trigger**: Automatically after newsletter PR is created

**What it does**:
1. Creates a new Notion page titled `YYYYMMDD-newsletter` (e.g., `20260401-newsletter`)
2. Uses Notion's markdown API to populate with `draft.md` content directly
3. Stores the Notion page ID in the PR (as a comment or in a metadata file)
4. Comments on PR: "📝 Notion page created: [link] - Edit there, then `/sync-from-notion` when ready"

**API Approach** (Notion supports native markdown):
```bash
# Create page with markdown content
curl -X POST 'https://api.notion.com/v1/pages' \
  -H "Authorization: Bearer $NOTION_INTEGRATION_KEY" \
  -H "Notion-Version: 2022-06-28" \
  -H "Content-Type: application/json" \
  -d '{
    "parent": {"page_id": "PARENT_PAGE_ID"},
    "properties": {
      "title": {"title": [{"text": {"content": "20260401-newsletter"}}]}
    },
    "markdown": "# Newsletter content from draft.md..."
  }'
```

This is simple - just paste the markdown, same as you do manually today.

#### Part B: Sync from Notion (When Ready)

**Trigger**: `/sync-from-notion` comment on newsletter PR (no URL needed!)

**What it does**:
1. Looks up the Notion page ID from PR metadata (stored during creation)
2. Fetches current content as markdown via Notion's markdown API:
   ```bash
   curl 'https://api.notion.com/v1/pages/PAGE_ID/markdown' \
     -H "Authorization: Bearer $NOTION_INTEGRATION_KEY" \
     -H "Notion-Version: 2022-06-28"
   ```
3. Runs Acme Company to regenerate `body.jinja2` and `subject.jinja2` to match edited content
4. Commits changes to the existing PR branch
5. Comments: "✅ Synced from Notion - templates updated"

**Requirements**:
- `NOTION_INTEGRATION_KEY` secret in GitHub
- `NOTION_NEWSLETTER_PARENT_PAGE_ID` secret (the parent page/database where newsletters live)
- Notion integration must have access to the parent page

**Flexibility retained**: 
- User controls when to trigger sync (after reviews done, after blogs published, etc.)
- No need to manually copy/paste or remember Notion URLs
- Team can edit in familiar Notion interface
- Markdown in, markdown out - no format conversion needed

---

### Phase 2: Test Send

**Trigger**: `/test-send` comment on newsletter PR

**What it does**:
1. Renders the newsletter templates
2. Creates and sends broadcast to test segment via Resend API
3. Comments on PR with confirmation

**Requirements**:
- `RESEND_API_KEY` secret in GitHub
- `RESEND_TEST_SEGMENT_ID` secret in GitHub

**Safety**: Low risk - small test audience, easy to trigger repeatedly

---

### Phase 3: Production Send (With Safety Gates)

**Trigger**: `/send-production` comment on newsletter PR

**Flow**:

```
/send-production comment
         │
         ▼
┌─────────────────────────────────────────┐
│ Job 1: Create Draft (runs immediately)  │
│                                         │
│ • Creates broadcast in Resend           │
│ • send: false (draft mode only)         │
│ • Comments on PR with Resend link       │
└─────────────────────────────────────────┘
         │
         ▼
   PR Comment:
   "✅ Draft created!
    View in Resend: https://resend.com/broadcasts/abc123
    Recipients: ~60,000
    
    ⏳ Waiting 10 minutes before approval step..."
         │
         │  ← Sender checks Resend dashboard
         │    Verifies formatting, images, content
         │
         ▼ (10 minute wait timer)
┌─────────────────────────────────────────┐
│ Job 2: Send (requires approval)         │
│                                         │
│ • Environment: production-newsletter    │
│ • Shows "Review pending deployments"    │
│ • Sender clicks Approve (or Reject)     │
│ • Calls POST /broadcasts/{id}/send      │
└─────────────────────────────────────────┘
         │
         ▼
   "🚀 Newsletter sent to ~60,000 recipients!"
```

**Safety features**:
1. **Draft created first** - Sender can verify in Resend UI before any emails go out
2. **10 minute delay** - Forced pause to catch mistakes
3. **Manual approval required** - Must click Approve button in GitHub
4. **Easy abort** - Can cancel workflow or click Reject at any time
5. **Audit trail** - GitHub logs who triggered and who approved

---

## GitHub Environment Configuration

### Environment: `production-newsletter`

| Setting | Value | Purpose |
|---------|-------|---------|
| Wait timer | 10 minutes | Forced pause for verification |
| Required reviewers | Newsletter team members | Must approve before send |
| Allow self-review | Yes (initially) | Single person can complete flow |

### Future Option: Team Approval

When the list grows larger, change environment settings:
- Require approval from someone *other* than the person who triggered
- Or require 2 approvals

This uses the same workflow - just stricter environment rules.

---

## Resend API Constraints

### Key Limitation

> "Broadcasts created with the API are distinct from those created in the visual editor. You can only edit and send broadcasts from the location they were created."

This means:
- ✅ API-created drafts **can be viewed** in Resend dashboard
- ❌ API-created drafts **cannot be sent** from Resend dashboard
- ✅ API-created drafts **can be sent** via API

**Implication**: Production send must use API (via GitHub workflow), not Resend UI. This is why we use the GitHub Environment approval gate instead.

### Email Rendering

Emails will render identically whether sent via API or UI because:
- Same HTML processed by Resend infrastructure
- Same template variables (`{{{RESEND_UNSUBSCRIBE_URL}}}`, etc.)
- Same delivery path

---

## Required GitHub Secrets

| Secret | Purpose | Where to get it |
|--------|---------|-----------------|
| `RESEND_API_KEY` | Authenticate with Resend API | Resend dashboard → API Keys |
| `RESEND_TEST_SEGMENT_ID` | Target segment for test sends | Resend dashboard → Segments |
| `RESEND_PROD_SEGMENT_ID` | Target segment for production sends | Resend dashboard → Segments |
| `NOTION_INTEGRATION_KEY` | Authenticate with Notion API | Notion → Settings → Integrations |
| `NOTION_NEWSLETTER_PARENT_PAGE_ID` | Parent page where newsletter pages are created | Notion page URL (extract ID) |

---

## Workflow Files to Create/Modify

### Modify Existing Workflow

1. **`.github/workflows/create-newsletter.yml`** (modify)
   - After PR creation, add step to:
     - Create Notion page with `draft.md` content
     - Store Notion page ID in PR comment/metadata
     - Comment with link to Notion page

### New Workflows

1. **`.github/workflows/newsletter-notion-sync.yml`**
   - Trigger: `/sync-from-notion` comment
   - Looks up Notion page ID from PR
   - Fetches Notion content, updates templates

2. **`.github/workflows/newsletter-send.yml`**
   - Trigger: `/test-send` or `/send-production` comment
   - Handles both test and production sends
   - Production uses environment protection

### New GitHub Environment

1. **`production-newsletter`**
   - Settings → Environments → New environment
   - Configure wait timer (10 min) + required reviewers

---

## User Experience Summary

### Full End-to-End Flow

```
1. Create GitHub Issue with newsletter request
                │
                ▼
2. Comment /create-newsletter
                │
                ▼
3. Bot creates PR + Notion page automatically
   "📝 Notion page created: [link]"
                │
                ▼
4. Team edits in Notion (familiar interface)
                │
                ▼
5. When ready, comment /sync-from-notion on PR
   (no URL needed - bot knows which page)
                │
                ▼
6. Comment /test-send → check email in inbox
                │
                ▼
7. Comment /send-production → 10 min wait → Approve
                │
                ▼
8. 🚀 Newsletter sent!
```

### For Notion Editing

1. Newsletter PR is created
2. **Automatically** see comment: "📝 Notion page created: [link]"
3. Click link, edit in Notion (team can collaborate)
4. When done, comment `/sync-from-notion` on PR
5. Templates updated automatically

### For Test Sends

1. Comment `/test-send` on newsletter PR
2. Receive confirmation comment with send details
3. Check email in inbox (light mode, dark mode, mobile)
4. If issues found, edit in Notion → `/sync-from-notion` → `/test-send` again

### For Production Sends

1. Comment `/send-production` on newsletter PR
2. See comment: "Draft created! View at: [Resend link]"
3. Open Resend dashboard, verify email looks correct
4. Wait for 10-minute timer
5. Receive GitHub notification: "Approval required"
6. Click **Approve** to send (or **Reject** to abort)
7. See confirmation: "Newsletter sent!"

### For Non-Technical Team Members

- ✅ No terminal access needed
- ✅ No audience IDs to remember
- ✅ No copy/paste between Notion and GitHub
- ✅ No Notion URLs to track
- ✅ Edit in familiar Notion interface
- ✅ Just GitHub comments + clicking Approve button
- ✅ Clear visual feedback at every step

---

## Implementation Order

1. **Phase 2 (Test Send)** - Lower risk, validates the basic send flow
2. **Phase 3 (Production Send)** - Add safety gates, test thoroughly
3. **Phase 1A (Notion Page Creation)** - Auto-create Notion page after PR
4. **Phase 1B (Notion Sync)** - Sync edits back from Notion

Rationale: Send functionality is the biggest pain point (terminal access). Notion integration improves workflow but isn't blocking.

---

## Rollback Plan

If issues arise:
- Workflows can be disabled in GitHub Actions settings
- Manual process still works via `send_to_audience_direct.py`
- No changes to existing template structure

---

## Open Questions

1. **Notion parent location**: Where should newsletter pages be created?
   - A dedicated "Newsletters" page?
   - A Notion database with properties (date, status, etc.)?

2. **Multiple senders**: Should the `from_email` be configurable per-send, or always use what's in the PR?

3. **Scheduled sends**: Do we need ability to schedule production sends for a specific time, or always send immediately after approval?

4. **Reply-to address**: Currently hardcoded - should this be configurable?

~~**Notion page structure**~~: Resolved - Notion has native markdown API endpoints. We can read/write markdown directly, same as manual copy/paste today.

---

## References

- Current newsletter workflow: `email_tools/README.md`
- Newsletter generation workflow: `.github/workflows/create-newsletter.yml`
- Send script: `email_tools/send_to_audience_direct.py`
- Resend Broadcast API: https://resend.com/docs/api-reference/broadcasts/create-broadcast
- GitHub Environments: https://docs.github.com/en/actions/deployment/targeting-different-environments/using-environments-for-deployment
- Notion Markdown API: https://developers.notion.com/guides/data-apis/working-with-markdown-content
