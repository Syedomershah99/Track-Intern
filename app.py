import os
import json
import base64
import requests
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
import gspread
from google.oauth2 import service_account
import google.generativeai as genai
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, render_template, request, jsonify
import smtplib
from email.mime.text import MIMEText
import time
from datetime import datetime
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout

load_dotenv()

app = Flask(__name__)

# Configuration
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', 'your_gemini_api_key')
EMAIL_USER = os.getenv('EMAIL_USER', 'your_email@gmail.com')
EMAIL_PASS = os.getenv('EMAIL_PASS', 'your_password')
GOOGLE_SHEETS_CREDENTIALS = os.getenv('GOOGLE_SHEETS_CREDENTIALS', 'path_to_credentials.json')
SPREADSHEET_ID = '1lNIdjg3rX0wrUZNvmFD5qzr9ZZ2CBEQSk5oVFycs-yo'  # Provided sheet
PRIORITIZE_LIMIT = int(os.getenv('PRIORITIZE_LIMIT', '200'))

# Initialize Gemini
genai.configure(api_key=GEMINI_API_KEY)
executor = ThreadPoolExecutor(max_workers=6)

# Choose a usable model automatically. This tries ListModels then falls back to
# a short list of candidate model IDs. This avoids hard 404s for unsupported IDs.
def choose_model():
    # ordered preferences (prefer low-latency flash/pro variants that support generate)
    prefs = ['gemini-pro-latest', 'gemini-2.5-pro', 'gemini-2.5-flash', 'gemini-flash-latest', 'gemini-2.5-flash-lite', 'gemini-3-pro-preview', 'gemini-3-pro', 'text-bison-001']
    try:
        models = genai.list_models()
        model_names = []
        # Normalize to string names
        for m in models:
            try:
                name = m.name
            except Exception:
                try:
                    name = m.get('name')
                except Exception:
                    name = str(m)
            model_names.append(name)
        print('Available models from API:', model_names)

        # Try to pick a model from available list using our preference order
        for pref in prefs:
            for mn in model_names:
                if pref in mn:
                    # mn is likely like 'models/gemini-2.5-pro' which is acceptable
                    print('Trying candidate model from API list:', mn)
                    try:
                        candidate = genai.GenerativeModel(mn)
                        # quick smoke-test the model with a tiny prompt and short timeout
                        def test_call(p):
                            return candidate.generate_content(p)

                        fut = executor.submit(test_call, 'Return the number 1')
                        try:
                            _ = fut.result(timeout=4)
                            print('Selected model:', mn)
                            return candidate
                        except Exception as e:
                            fut.cancel()
                            print(f'Model {mn} failed smoke test: {e}')
                            continue
                    except Exception as e:
                        print(f'Could not instantiate model {mn}: {e}')
                        continue
    except Exception as e:
        print('List models failed or not permitted:', e)

    # If nothing from the API list works, try a few well-known IDs directly
    fallback_ids = ['models/gemini-pro-latest', 'models/gemini-2.5-pro', 'models/gemini-2.5-flash', 'text-bison-001']
    for fid in fallback_ids:
        try:
            print('Trying fallback id:', fid)
            candidate = genai.GenerativeModel(fid)
            def test_call2(p):
                return candidate.generate_content(p)
            fut = executor.submit(test_call2, 'Return the number 1')
            try:
                _ = fut.result(timeout=4)
                print('Selected fallback model:', fid)
                return candidate
            except Exception as e:
                fut.cancel()
                print(f'Fallback model {fid} failed smoke test: {e}')
        except Exception as e:
            print(f'Could not instantiate fallback model {fid}: {e}')

    raise RuntimeError('No usable generative model found. Check API key / available models.')

model = choose_model()

# Google Sheets setup
creds = service_account.Credentials.from_service_account_file(GOOGLE_SHEETS_CREDENTIALS, scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"])
client = gspread.authorize(creds)
sheet = client.open_by_key(SPREADSHEET_ID).sheet1

# Ensure headers
try:
    if not sheet.get_all_values():
        sheet.append_row(['Company', 'Title', 'Link', 'Applied', 'Score', 'Date'])
        print("Headers added to sheet")
except Exception as e:
    print(f"Error adding headers: {e}")
    print("Headers added to sheet")

# Scheduler
scheduler = BackgroundScheduler()
scheduler.start()

def send_notification(message):
    # Email
    try:
        msg = MIMEText(message)
        msg['Subject'] = 'New Internship Added'
        msg['From'] = EMAIL_USER
        msg['To'] = EMAIL_USER  # Send to self

        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASS)
        server.sendmail(EMAIL_USER, EMAIL_USER, msg.as_string())
        server.quit()
        print("Notification sent")
    except Exception as e:
        print(f"Email notification failed: {e}")

def prioritize_job(job):
    try:
        prompt = f"Rate the impact of this internship on a resume from 1-10: {job['title']} at {job['company']}. Domains: AI, ML, GenAI. Return a single number (1-10) optionally followed by a one-sentence rationale."

        def call_model(p):
            # Wrap the library call so we can enforce a timeout via futures
            return model.generate_content(p)

        future = executor.submit(call_model, prompt)
        try:
            response = future.result(timeout=4)  # seconds
        except FuturesTimeout:
            future.cancel()
            print('Gemini timeout for', job.get('title'))
            return 5

        # Extract text safely from different response shapes
        text = None
        try:
            text = getattr(response, 'text', None)
        except Exception:
            text = None
        if not text:
            try:
                # some clients return candidates list
                text = response.candidates[0].content[0].text
            except Exception:
                try:
                    text = str(response)
                except Exception:
                    text = ''

        text = (text or '').strip()
        if text and text[0].isdigit():
            try:
                score = int(text.split()[0])
                return max(1, min(10, score))
            except Exception:
                return 5
        return 5
    except Exception as e:
        print(f'Gemini error for {job.get("title")} : {e}')
        return 5

def scrape_jobs():
    print("Starting scrape_jobs")
    jobs = []
    
    # GitHub repos
    initial_repos = [
        'vanshb03/Summer2026-Internships',
        'speedyapply/2026-SWE-College-Jobs',
        'speedyapply/2026-AI-College-Jobs',
        'kazisean/nyc-internship-2026',
        'summer2026internships/Summer2026-Internships'
    ]
    
    # Search for similar repos
    search_response = requests.get('https://api.github.com/search/repositories?q=Summer+2026+internships&sort=stars&order=desc&per_page=10')
    if search_response.status_code == 200:
        search_data = search_response.json()
        for item in search_data['items']:
            repo_full = item['full_name']
            if repo_full not in initial_repos:
                initial_repos.append(repo_full)
    
    for repo in initial_repos:
        try:
            api_url = f'https://api.github.com/repos/{repo}/contents/README.md'
            response = requests.get(api_url)
            print(f"Fetching {repo}: {response.status_code}")
            if response.status_code == 200:
                content = response.json()['content']
                import base64
                decoded = base64.b64decode(content).decode('utf-8')
                # Simple parsing for jobs
                lines = decoded.split('\n')
                for line in lines:
                    if ' - ' in line and 'intern' in line.lower():
                        parts = line.split(' - ')
                        if len(parts) >= 2:
                            company = parts[0].strip().lstrip('*').lstrip('-').strip()
                            title = parts[1].strip()
                            jobs.append({'title': title, 'company': company, 'link': '', 'source': f'GitHub {repo}'})
                print(f"Parsed {len(jobs)} jobs from {repo} so far")
        except:
            pass
    
    print(f"Jobs from GitHub: {len(jobs)}")
    
    # Scrape Glassdoor, LinkedIn, etc. with Selenium
    options = Options()
    options.headless = True
    driver = webdriver.Chrome(options=options)
    
    # Example: Glassdoor search for AI internships 2026
    driver.get('https://www.glassdoor.com/Job/ai-intern-jobs-SRCH_KO0,9.htm?fromAge=1')
    soup = BeautifulSoup(driver.page_source, 'html.parser')
    # Parse jobs
    job_cards = soup.find_all('li', class_='react-job-listing')
    for card in job_cards:
        title_elem = card.find('a', class_='jobLink')
        company_elem = card.find('div', class_='jobHeader')
        if title_elem and company_elem:
            title = title_elem.text.strip()
            company = company_elem.text.strip()
            link = 'https://www.glassdoor.com' + title_elem['href']
            if '2026' in title or 'summer' in title.lower():
                jobs.append({'title': title, 'company': company, 'link': link, 'source': 'Glassdoor'})
    
    driver.quit()
    
    # Filter and prioritize (limit number of model calls per run)
    filtered_jobs = []
    prioritized_count = 0
    domains = ['ai', 'ml', 'machine learning', 'generative ai', 'aws ml']
    for job in jobs:
        title = job.get('title', '') or ''
        title_l = title.lower()
        if any(domain in title_l for domain in domains):
            # Assume US-based and open to international for now
            if prioritized_count < PRIORITIZE_LIMIT:
                score = prioritize_job(job)
                prioritized_count += 1
            else:
                score = 5
            job['score'] = score
            filtered_jobs.append(job)
    
    # Sort by score descending
    filtered_jobs.sort(key=lambda x: x['score'], reverse=True)
    
    # Add to sheet
    existing = sheet.get_all_records()
    existing_titles = [row['Title'] for row in existing]
    new_jobs = [job for job in filtered_jobs if job['title'] not in existing_titles]
    
    for job in new_jobs:
        sheet.append_row([job['company'], job['title'], job.get('link', ''), False, job['score'], datetime.now().strftime('%Y-%m-%d')])
        send_notification(f"New job added: {job['title']} at {job['company']}")
    
    print(f"Added {len(new_jobs)} new jobs to sheet")
    return len(new_jobs)

# Initial scrape
scrape_jobs()

@app.route('/')
def index():
    records = sheet.get_all_records()
    return render_template('index.html', jobs=records)

@app.route('/scrape', methods=['POST'])
def manual_scrape():
    print("Manual scrape triggered")
    count = scrape_jobs()
    return jsonify({'message': f'Added {count} new jobs'})

@app.route('/search')
def search():
    query = request.args.get('q', '')
    records = sheet.get_all_records()
    filtered = [job for job in records if query.lower() in job['Title'].lower() or query.lower() in job['Company'].lower()]
    return render_template('index.html', jobs=filtered)

@app.route('/analytics')
def analytics():
    records = sheet.get_all_records()
    companies = {}
    for job in records:
        comp = job['Company']
        companies[comp] = companies.get(comp, 0) + 1
    return render_template('analytics.html', companies=companies, total=len(records))

if __name__ == '__main__':
    # Schedule every hour
    scheduler.add_job(scrape_jobs, 'interval', hours=1)
    app.run(debug=True)