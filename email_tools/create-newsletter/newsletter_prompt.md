# Newsletter Generation Instructions

You are tasked with creating a new Acme Company newsletter based on the information provided in the GitHub issue.

## Your Tasks

### 1. Parse the Issue Information
Extract the following from the issue body:
- Newsletter date (YYYYMMDD format)
- Blog post URLs and order
- Blog post image filenames
- Introduction content (if provided)
- Conclusion content (if provided)
- Other special content and placement (if provided)
- From email name

### 2. Reference the Previous Newsletter
- Navigate to `email_tools/templates/`
- Find the most recent newsletter folder (sorted by date YYYYMMDD-newsletter)
- Use it as a reference for styling and structure
- The previous newsletter will have: `body.jinja2`, `subject.jinja2`, and `draft.md`

### 3. Create the Newsletter Subject
- Create a punchy, engaging title based on the blog post titles/URLs provided
- The title should be under 50 characters
- The title is based off the first blog post featured in the newsleter.
- Save it to: `email_tools/templates/YYYYMMDD-newsletter/subject.jinja2`
- Just the subject line, no extra formatting

### 4. Create the Newsletter Body
Create `email_tools/templates/YYYYMMDD-newsletter/body.jinja2` by copying the structure from the most recent previous newsletter and updating:

#### Simple Approach - DO NOT fetch external content:
1. **Copy the entire HTML structure** from the most recent newsletter in `email_tools/templates/`
2. **Update Header** - Keep the same Acme Company logo and structure
3. **Update Email Description** - You can tease a second blog post if there is one,release notes, or upcoming events. Just pick one.
4. **Update Introduction** - Use the custom introduction if provided in the issue. You need to reword and match tone for the rest of the newsletter.
5. **Update Blog Post(s)** sections:
   - For EACH blog post URL provided in the issue:
     - Create a placeholder summary based on the blog URL/title (DO NOT try to fetch the content)
     - Use the provided image filename: `https://assets.acme.example/{image_filename}`
     - Add a "Read More" CTA button linking to the blog post URL
     - Use similar HTML structure as the previous newsletter
6. **Update Release Notes** section:
   - You MUST create a `Release Notes` or `Recent Updates` section in every newsletter.
   - Place this section immediately before the conclusion/sign-off block.
   - Add inline links to the tracked product release pages.
   - Fetch the latest release notes for each repo using the time frame from the previous newsletter through today.
   - Write a summary of the 1 to 3 most important changes from each repo that released in that window.
   - If a repo had no releases in that window, skip that repo.
   - If none of the tracked repos had releases in that window, you must still keep the section and state that there were no major product releases since the last newsletter, with links to the release pages.
7. **Update Conclusion**
   - Use custom conclusion if provided in the issue
   - You need to reword the content shared in the issue to make sure it is inline with the tone of the newsletter.
   - Keep the "See What's New" CTA
   - Sign off with the from_email name from the issue
8. **Keep Footer** - Same as previous newsletter

#### Styling Guidelines:
- Follow the exact HTML structure and CSS from the previous newsletter
- Use the same classes: `.newsletter-container`, `.content`, `.hero-section`, `.cta-button`, `.section-heading`, `.footer`
- Maintain responsive design for mobile
- Use black text on white background
- Ensure all images have proper alt text
- Make all links use descriptive text
- All image assets have the same base url of `assets.acme.example`

### 5. Create the Draft Markdown
Create `email_tools/templates/YYYYMMDD-newsletter/draft.md` with:
- A markdown version of the newsletter content (same structure as body.jinja2)
- Include blog post URLs, image placeholders, and section headings
- Include the same Release Notes/Recent Updates section before the conclusion/sign-off
- Use clean markdown formatting
- This will be copied to Notion where the team will add actual content

### 6. Important Notes
- The tone should be professional but friendly, factual and straightforward
- Avoid overly excited or promotional language
- Focus on providing value and clear information
- Ensure all links are working and correct
- Double-check that image URLs are properly formatted
- Match the factual tone of previous newsletters

### 7. Output Files
Create all three files in the new folder:
- `email_tools/templates/YYYYMMDD-newsletter/subject.jinja2`
- `email_tools/templates/YYYYMMDD-newsletter/body.jinja2`
- `email_tools/templates/YYYYMMDD-newsletter/draft.md`

### 8. Reference Materials
- Previous newsletter template: Check the most recent folder in `email_tools/templates/`
- Copy the structure and styling from the previous newsletter
- Update only the content that's specific to this newsletter

## Success Criteria
- [ ] All three files created in correct location: `email_tools/templates/YYYYMMDD-newsletter/`
- [ ] Subject line is punchy and under 50 characters
- [ ] HTML body.jinja2 follows the same structure as previous newsletter
- [ ] Blog post placeholders created with correct URLs and image links
- [ ] Release notes section is present in both body.jinja2 and draft.md, before the conclusion/sign-off
- [ ] Release notes cover changes from the previous newsletter through today, or explicitly say there were no major product releases in that window
- [ ] All links are properly formatted
- [ ] draft.md contains markdown version of the content
- [ ] Files are ready for manual content enhancement by the team
