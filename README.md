# Summer 2026 Internships Tracker

An innovative app that continuously tracks and adds US Summer 2026 internships in AI, ML, and Generative AI domains to a Google Spreadsheet, prioritized by resume impact.

Spreadsheet: https://docs.google.com/spreadsheets/d/1lNIdjg3rX0wrUZNvmFD5qzr9ZZ2CBEQSk5oVFycs-yo

## Features

- Real-time scraping from Glassdoor, LinkedIn, Workday, and career pages
- Integration with GitHub repos: vanshb03/Summer2026-Internships, speedyapply/2026-SWE-College-Jobs, speedyapply/2026-AI-College-Jobs, kazisean/nyc-internship-2026, summer2026internships/Summer2026-Internships
- Automatic discovery of similar GitHub repos
- AI-powered job extraction from markdown using Gemini
- AI-powered prioritization using Gemini
- Google Sheets integration
- Email notifications
- Web dashboard with search and analytics
- Charts for job distribution

## Setup

1. Clone the repo
2. Create virtual environment: `python -m venv venv`
3. Activate: `venv\Scripts\activate`
4. Install dependencies: `pip install -r requirements.txt`

### Credentials Setup

You need to set up the following credentials:

1. **Google Gemini API**:
   - Go to [Google AI Studio](https://makersuite.google.com/app/apikey)
   - Create an API key
   - Set `GEMINI_API_KEY` to this key

2. **Google Sheets**:
   - Go to [Google Cloud Console](https://console.cloud.google.com/)
   - Create a project or select existing
   - Enable Google Sheets API and Google Drive API
   - Create a Service Account: IAM & Admin > Service Accounts > Create Service Account
   - Generate a key (JSON) and download it
   - Share the Google Sheet with the service account email (found in the JSON)
   - Set `GOOGLE_SHEETS_CREDENTIALS` to the path of the downloaded JSON file (e.g., `credentials.json`)

3. **Email (Gmail)**:
   - Set `EMAIL_USER` to your Gmail address
   - Set `EMAIL_PASS` to your Gmail app password (not regular password; enable 2FA and generate app password)

### Environment Variables

For local testing:
- Create a `.env` file in the root directory with:
  ```
  GEMINI_API_KEY=your_key
  EMAIL_USER=your_email
  EMAIL_PASS=your_pass
  GOOGLE_SHEETS_CREDENTIALS=credentials.json
  ```
- Install python-dotenv and load it in app.py: `from dotenv import load_dotenv; load_dotenv()`

For deployment (e.g., Railway, Heroku), set these as environment variables in the platform's dashboard.

5. Run: `python app.py`

## Deployment

Deploy to Heroku, Render, or Railway.

For Heroku:
- Create app
- Set config vars
- Deploy

## Usage

- Visit the web app to view jobs
- Use search to filter
- Check analytics for insights
- App auto-scrapes every hour