import sys
import os
import re
import pytz
import json
import ast
from datetime import datetime
from io import StringIO
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account
from urllib.parse import quote
import pandas as pd
import gspread
import streamlit as st

this_dir = os.path.dirname(__file__)
sys.path.append(this_dir)
from config import sheet_id

# =================================== COMMON ===================================
try:
    google_service_account = st.secrets["google_service_account"]
except:
    with open("google_service_account.json") as f:
        google_service_account = f.read()
    print('google_service_account', google_service_account)
    google_service_account = ast.literal_eval(google_service_account)

try:
    google_ai_api_keys = st.secrets["google_ai_api_keys"]
except:
    with open("google_ai_api_keys.json") as f:
        google_ai_api_keys = f.read()
    print('google_ai_api_keys', google_ai_api_keys)
    google_ai_api_keys = ast.literal_eval(google_ai_api_keys)

google_ai_api_keys = list(google_ai_api_keys.values())

JAKARTA_TZ = pytz.timezone("Asia/Jakarta")
def now_jakarta():
    """Return current datetime in Asia/Jakarta as ISO string."""
    return datetime.now(JAKARTA_TZ).strftime("%Y-%m-%d %H:%M:%S")

# =================================== GOOGLE SHEETS ===================================
scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
creds = service_account.Credentials.from_service_account_info(
    google_service_account,
    scopes=["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"],
)

def query_gsheet(sheet_name, query):
    if query is None:
        url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={sheet_name}"
    else:
        query = quote(query) 
        url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={sheet_name}&tq={query}"
    authed_session = AuthorizedSession(creds)
    resp = authed_session.get(url)
    return pd.read_csv(StringIO(resp.text))

def append_to_gsheet(sheet_name, df):
    """Append DataFrame to Google Sheets using gspread."""
    client = gspread.authorize(creds)
    sh = client.open_by_key(sheet_id)
    worksheet = sh.worksheet(sheet_name)
    worksheet.append_rows(df.values.tolist(), value_input_option="RAW")

def get_news_counts(sheet_name="stock_news"):
    query = "select E"
    df = query_gsheet(sheet_name, query)
    df = df['source'].value_counts().to_frame().reset_index()
    df.columns = ['Source', 'Total News']
    total_count = df['Total News'].sum()
    return total_count, df

# =================================== CLEANING TEXT ===================================
def clean_invisible_spaces(text):
    """Remove invisible spaces like non-breaking space and zero-width spaces."""
    return re.sub(r'[\u00A0\u2000-\u200B\u202F\u205F\u3000]', ' ', text).strip()

PHRASES_PATTERN = re.compile(
    r'Jakarta, CNBC Indonesia|'
    r'IDXChannel—|KONTAN\.CO\.ID JAKARTA\.?|'
    r'Bisnis\.com , JAKARTA|Bisnis\.com, JAKARTA|'
    r'JAKARTA, investor\.id|Pasardana\.id|KONTAN\.CO\.ID|'
    r'IQPlus,{0,}\s{0,}\(\d+/\d+\)',
    re.IGNORECASE
)
LEADING_PUNCT_PATTERN = re.compile(r'^[^\w\s]+')
DASH_PATTERN = re.compile(r'\s*[-–—]\s*')
MULTISPACE_PATTERN = re.compile(r'\s+')

def clean_text(text):
    """Cleans news text by removing boilerplate phrases, leading punctuation,
    dashes, invisible spaces, and collapsing multiple spaces."""
    if not isinstance(text, str):
        return text
    text = clean_invisible_spaces(text)
    text = PHRASES_PATTERN.sub(' ', text).strip()
    text = LEADING_PUNCT_PATTERN.sub('', text)
    text = DASH_PATTERN.sub(' ', text)
    text = MULTISPACE_PATTERN.sub(' ', text)
    return text.strip()