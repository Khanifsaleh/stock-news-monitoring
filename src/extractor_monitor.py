import time
import streamlit as st
from utils import get_news_counts
from extract_info import StockNewsExtractor

st.set_page_config(page_title="Extractor Dashboard", layout="wide")
st.title("📰 Stock News Extractor Dashboard")

while True:
    with st.spinner("Extracting information"):
        extractor = StockNewsExtractor()
        extractor.run()
    time.sleep(60*30)