# Newsletter Images

This document outlines all the images needed for the Acme Company newsletter template.

## Required Images

### 1. Logo
**Filename:** `logo.png`
**Purpose:** Main Acme Company logo for email header
**Specifications:**
- Dimensions: 200px width × auto height (maintain aspect ratio)
- Format: PNG with transparent background
- Color: Full color Acme Company logo
- Usage: Replaces "✋ Newsletter" text in header

**Location in template:** Header section, centered

---

### 2. Social Media Icons

All social icons should be:
- Format: PNG or SVG
- Size: 24×24px
- Style: Simple, flat design in white or light color (for black footer background)
- Background: Transparent

#### 2.1 GitHub Icon
**Filename:** `icon-github.png`
**Link:** https://github.com/acme-company/

#### 2.2 Slack Icon
**Filename:** `icon-slack.png`
**Link:** https://www.acme.example/joinslack

#### 2.3 X (Twitter) Icon
**Filename:** `icon-x.png`
**Link:** https://x.com/acmecompany

#### 2.4 LinkedIn Icon
**Filename:** `icon-linkedin.png`
**Link:** https://www.linkedin.com/company/acme-company

#### 2.5 YouTube Icon
**Filename:** `icon-youtube.png`
**Link:** https://www.youtube.com/@acme-company

---

## Image Hosting

All images are hosted on Vercel at:
```
https://assets.acme.example/
```

### Actual URLs:
- Logo: `https://assets.acme.example/logo.png`
- GitHub Icon: `https://assets.acme.example/icon-github.png`
- Slack Icon: `https://assets.acme.example/icon-slack.png`
- X Icon: `https://assets.acme.example/icon-x.png` (updated)
- LinkedIn Icon: `https://assets.acme.example/icon-linkedin.png`
- YouTube Icon: `https://assets.acme.example/icon-youtube.png` (now available)

---

## Design Guidelines

### Logo
- Use the official Acme Company logo
- Ensure it's clearly visible on white background
- Logo should be professional and brand-compliant

### Social Icons
- Match the minimalist aesthetic of the newsletter
- White or light gray color (#FFFFFF or #E0E0E0)
- Consistent style across all icons
- Readable against black footer background (#000000)
- Professional and clean design

---

## Alternative Text (Alt Text)

For accessibility, each image should include descriptive alt text:
- Logo: "Acme Company"
- GitHub Icon: "GitHub"
- Slack Icon: "Slack"
- X Icon: "X (Twitter)"
- LinkedIn Icon: "LinkedIn"
- YouTube Icon: "YouTube"

---

## Notes

✅ **COMPLETED**: The newsletter template files have been updated:
1. `body.jinja2` - Production template ✅
2. `preview.html` - Preview template ✅

Updates made:
- Header: Replaced "👋 Acme Company" text with logo image
- Footer: Replaced social media text links with icon images
- All social icons now use images: GitHub, Slack, X (updated), LinkedIn, YouTube (newly added)
