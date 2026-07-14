# Acme Company Standard Newsletter Template

This is the **base template** for all Acme Company newsletters. Use this as the starting point for creating new newsletters.

## Template Files

- **`body.jinja2`** - Main HTML email template with complete styling and layout
- **`subject.jinja2`** - Subject line template (customize for each newsletter)
- **`preview.html`** - Standalone preview file for testing rendering
- **`IMAGES.md`** - Documentation about graphics and images used in the template

## How to Use This Template

### For New Newsletters

1. **Copy the template** to a new dated folder:
   ```bash
   cp -r email_tools/templates/_standard-template email_tools/templates/YYYYMMDD-newsletter
   ```

2. **Customize the content** in `body.jinja2`:
   - Update the main content sections
   - Keep the header (logo) and footer (social icons) as-is
   - Maintain the HTML structure and CSS classes

3. **Update the subject line** in `subject.jinja2`:
   - Write a compelling subject line for your newsletter
   - Keep it concise (aim for under 50 characters)

4. **Optional: Create a draft** in `draft.md`:
   - Write your newsletter content in Markdown first
   - Use this for review before converting to HTML

5. **Test locally** using `preview.html`:
   - Open `preview.html` in a browser to see how it looks
   - Or use the web server preview method

6. **Send test email** following the instructions in the main README

## Graphics and Images

All newsletter graphics are hosted at:
```
https://assets.acme.example/
```

### Available Assets

**Header:**
- `logo.png` - Acme Company logo (used in header)

**Social Media Icons:**
- `icon-github.png` - GitHub icon
- `icon-slack.png` - Slack icon
- `icon-x.png` - X (Twitter) icon
- `icon-linkedin.png` - LinkedIn icon
- `icon-youtube.png` - YouTube icon

See `IMAGES.md` for detailed documentation about images and design guidelines.

## Template Features

✅ **Professional Header** with Acme Company logo
✅ **Responsive Design** that works on mobile and desktop
✅ **Social Media Footer** with clickable icon links
✅ **Consistent Styling** with Acme Company brand colors
✅ **Clean Typography** optimized for readability
✅ **CTA Buttons** with hover effects

## Structure Overview

```html
<!DOCTYPE html>
<html>
  <head>
    <!-- Responsive meta tags -->
    <!-- Embedded CSS styles -->
  </head>
  <body>
    <!-- Header with logo -->
    <div class="header">
      <img src="logo.png" alt="Acme Company Logo">
    </div>
    
    <!-- Main content area -->
    <div class="email-content">
      <!-- Your newsletter content goes here -->
    </div>
    
    <!-- Footer with social icons -->
    <div class="footer">
      <div class="social-icons">
        <!-- GitHub, Slack, X, LinkedIn, YouTube -->
      </div>
      <p class="footer-text">© 2025 Acme Company</p>
    </div>
  </body>
</html>
```

## Design Guidelines

- **Font**: System fonts (Arial, Helvetica, sans-serif)
- **Primary Color**: `#1a73e8` (blue for links and buttons)
- **Background**: White content area with light gray outer background
- **Max Width**: 600px for optimal email client rendering
- **Line Height**: 1.6 for body text
- **Button Style**: Rounded corners, padding, hover effects

## Best Practices

1. ✅ **Keep the structure intact** - Don't modify the header/footer layout
2. ✅ **Use inline styles** where needed for email client compatibility
3. ✅ **Test in multiple clients** - Gmail, Outlook, Apple Mail, etc.
4. ✅ **Keep it concise** - Newsletter content should be scannable
5. ✅ **Include clear CTAs** - Make it obvious what action you want readers to take
6. ✅ **Maintain brand consistency** - Use the same colors, fonts, and style

## Troubleshooting

**Logo not showing?**
- Verify the URL: `https://assets.acme.example/logo.png`
- Check that the fallback alt text is set: "Acme Company Logo"

**Social icons not appearing?**
- All icons use the pattern: `icon-{platform}.png`
- Verify the base URL is correct
- Icons are 24x24px for consistent sizing

**Styling issues in email clients?**
- Some email clients strip `<style>` tags - use inline styles for critical elements
- Test in multiple clients before sending to production
- Gmail mobile app and Outlook have the most restrictions

## Questions?

See the main `email_tools/README.md` for:
- Testing and sending procedures
- Audience management
- Additional tools and scripts
