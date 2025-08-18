import time
import streamlit as st
from utils import get_news_counts
from run_scrapers import RunScrapers
from extract_info import StockNewsExtractor

st.set_page_config(page_title="Scraper Dashboard", layout="wide")

st.title("📰 Stock News Scraper Dashboard")

total_count, per_source_df = get_news_counts()
st.metric("Total News", total_count)
st.dataframe(per_source_df)

while True:
    with st.spinner("Scraping in progress"):
        RunScrapers("all")
    with st.spinner("Extracting information"):
        extractor = StockNewsExtractor()
        extractor.run()
    time.sleep(60*30)