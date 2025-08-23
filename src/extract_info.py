from operator import index
import pandas as pd
import re
import streamlit as st
from tqdm import tqdm
import json
import time
import random
import warnings
warnings.filterwarnings("ignore")

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain.chains import LLMChain
from utils import query_gsheet, append_to_gsheet, now_jakarta, google_ai_api_keys

api_keys = google_ai_api_keys
prompt_template = ChatPromptTemplate.from_template("""
You are a professional stock market analyst. 
Analyze the news article and extract insights that traders could use to make buy/sell decisions.  

Important:
- Always convert company names into their stock ticker codes (e.g., Bank Mandiri → BMRI, Bank BCA → BBCA).
- If multiple companies are mentioned, include them all, but use only codes.
- Stock sentiment must be tied to the company's financials, actions, or outlook (not just the tone of the article).

News Title:
{title}

News Content:
{content}

Extracted ticker using regex:
{tickers}

Requirements:
1. Provide a summary of the news in two sentences or less, in Bahasa Indonesia.
2. Determine the overall market sentiment of the article (positive, negative, or neutral).
3. Identify the mentioned companies and map them to their ticker symbols (if known).
4. For each company, provide:
   - ticker_name: the ticker symbol (e.g., "TLKM")
   - stock_sentiment: positive, negative, or neutral
   - stock_sentiment_keywords: a indonesian concise sentence (predicate + object) summarizing the main event related to the issuer, for example laba bersih naik 20%, rugi perusahaan turun 15%, umumkan dividen tunai sebesar 100 milyar, etc.
   - potential_market_reaction: "rise", "fall", or "uncertain"
   - main_keywords: a stock-relevant common phrase (max 3 words), such as "sales naik", "laba naik", "rugi turun", "dividen", "right issue", "akuisisi", "utang", "harga anjlok", "kinerja membaik", "saham suspend", "ganti pengurus" etc. Must be category-like, not full sentences.

Output format:
{{
 "summary": "Your summary in Indonesian",
 "overall_market_sentiment": "positive / negative / neutral",
 "analysis": [
    [ticker_name, stock_sentiment, stock_sentiment_keywords, potential_market_reaction, main_keywords]
  ]
}}
""")

class StockNewsExtractor:
    def __init__(self, sheet_name="stock_news"):
        self.sheet_name = sheet_name
        self.analysis_map_cols = {
            'ticker_name': 'A',
            'stock_sentiment': 'B',
            'stock_sentiment_keywords': 'C',
            'potential_market_reaction': 'D',
            'main_keywords': 'E',
            'rowid': 'F',
            'published': 'G',
            'title': 'H',
            'link': 'I',
            'sector': 'J',
            'sharia': 'K'
            }
        self.required_keys = {
            "ticker_name",
            "stock_sentiment",
            "stock_sentiment_keywords",
            "potential_market_reaction",
            "main_keywords",
        }
        self.df_ticker = self.load_ticker()
        self.listed_tickers = self.df_ticker['code'].tolist()
        self.name_to_code = {row['name'].lower(): row['code'] for _, row in self.df_ticker.iterrows()}
        self.name_pattern = re.compile(
            r'\b(?:' + '|'.join(re.escape(name) for name in self.name_to_code.keys()) + r')\b',
            re.IGNORECASE
        )
        self.code_pattern = re.compile(
            r'\b(?:' + '|'.join(re.escape(code) for code in self.df_ticker['code']) + r')\b'
        )
        
    def load_ticker(self):
        """Load ticker names from Google Sheets."""
        query = "select A, B, C, D"
        df = query_gsheet("ticker", query)
        df['code'] = df['code'].str.upper()
        return df
    
    def find_codes(self, text):
        codes_found = set()
        for name in self.name_pattern.findall(text):
            codes_found.add(self.name_to_code[name.lower()])        
        for code in self.code_pattern.findall(text):
            codes_found.add(code)
        return list(codes_found)

    def get_last_rowid(self):
        """Get the last row ID from the Google Sheet."""
        query = "select max(F) label max(F) 'last_rowid'"
        df = query_gsheet("stock_analysis", query)
        if df.empty:
            return None
        return df['last_rowid'].iloc[0].item()

    def load_data(self, last_rowid):
        """Load data from the Google Sheet."""
        if last_rowid is not None:
            query = f"select G, A, B, C, D where G > {last_rowid}"
        else:
            query = f"select G, A, B, C, D"
        df = query_gsheet("stock_news", query)
        return df
    
    def get_chain(self, api_key):
        llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash-lite",
            google_api_key=api_key,
            model_kwargs={"response_mime_type": "application/json"}
        )
        return LLMChain(llm=llm, prompt=prompt_template)

    def parse_result(self, raw_result):
        """Clean and safely load JSON result."""
        try:
            cleaned = raw_result.replace("```", "").replace("json", "")
            return json.loads(cleaned)
        except Exception as e:
            return {"__error__": str(e)}

    def extract_stock_data(self, stock, rowid):
        """Normalize stock data into dict or return None if invalid."""
        if isinstance(stock, list):
            if len(stock) < 5:
                self.write_error_log("Invalid stock data format", rowid)
                return None
            return dict(
                ticker_name=stock[0],
                stock_sentiment=stock[1],
                stock_sentiment_keywords=stock[2],
                potential_market_reaction=stock[3],
                main_keywords=stock[4],
            )

        if isinstance(stock, dict):
            if not self.required_keys.issubset(stock):
                self.write_error_log("Invalid stock data format", rowid)
                return None
            return {k: stock[k] for k in self.required_keys}

        return None

    def write_error_log(self, error_message, rowid):
        """Write error message to Google Sheets."""
        df_error = pd.DataFrame([{
            "message": error_message,
            "rowid": rowid,
            "dw_load_ts": now_jakarta(),
            "is_fixed": False
        }])
        append_to_gsheet("error_logs", df_error)

    def write_news_analysis(self, result, rowid):
        try:
            df = pd.DataFrame({
                "rowid": [rowid],
                "summary": [result["summary"]],
                "overall_market_sentiment": [result["overall_market_sentiment"]],
                "dw_load_ts": [now_jakarta()]
            })
            append_to_gsheet("news_analysis", df)
        except Exception as e:
            self.write_error_log("news_analysis : " + str(e), rowid)

    def write_stock_analysis(self, result, row):
        try:
            for stock in result.get("analysis", []):
                stock_data = self.extract_stock_data(stock, row['rowid'])
                if not stock_data:
                    continue

                if stock_data["ticker_name"] not in self.listed_tickers:
                    continue

                df = pd.DataFrame([{
                    "ticker_name": stock_data["ticker_name"],
                    "stock_sentiment": stock_data["stock_sentiment"],
                    "stock_sentiment_keywords": stock_data["stock_sentiment_keywords"],
                    "potential_market_reaction": stock_data["potential_market_reaction"],
                    "main_keywords": stock_data["main_keywords"],
                    "rowid": row['rowid'],
                    "published": row['published'],
                    "title": row['title'],
                    "link": row['link']
                }])
                df = df.merge(
                    self.df_ticker[['code', 'sector', 'is_sharia']].drop_duplicates(), 
                    left_on='ticker_name', right_on='code', how='left'
                ).drop(columns=['code'])
                append_to_gsheet("stock_analysis", df)

        except Exception as e:
            self.write_error_log("stock_analysis : " + str(e), row['rowid'])

    def run(self):
        news_analysis_records = []
        stock_analysis_records = []
        error_logs_records = []

        def execute_per_row(row, api_key):
            tickers = self.find_codes(f"{row['title']} {row['content']}")
            if not tickers:
                return

            chain = self.get_chain(api_key)
            result = self.parse_result(
                chain.run({
                    "title": row["title"],
                    "content": row["content"],
                    "tickers": ", ".join(tickers)
                })
            )

            if "__error__" in result:
                error_logs_records.append({
                    "message": result["__error__"],
                    "rowid": row["rowid"],
                    "dw_load_ts": now_jakarta(),
                    "is_fixed": False
                })
            else:
                # collect news_analysis
                news_analysis_records.append({
                    "rowid": row["rowid"],
                    "summary": result["summary"],
                    "overall_market_sentiment": result["overall_market_sentiment"],
                    "dw_load_ts": now_jakarta()
                })

                # collect stock_analysis
                for stock in result.get("analysis", []):
                    stock_data = self.extract_stock_data(stock, row['rowid'])
                    if not stock_data:
                        continue
                    if stock_data["ticker_name"] not in self.listed_tickers:
                        continue

                    merged = self.df_ticker[
                        self.df_ticker["code"] == stock_data["ticker_name"]
                    ][['sector', 'is_sharia']].drop_duplicates()

                    stock_analysis_records.append({
                        "ticker_name": stock_data["ticker_name"],
                        "stock_sentiment": stock_data["stock_sentiment"],
                        "stock_sentiment_keywords": stock_data["stock_sentiment_keywords"],
                        "potential_market_reaction": stock_data["potential_market_reaction"],
                        "main_keywords": stock_data["main_keywords"],
                        "rowid": row['rowid'],
                        "published": row['published'],
                        "title": row['title'],
                        "link": row['link'],
                        "sector": merged["sector"].iloc[0] if not merged.empty else None,
                        "is_sharia": merged["is_sharia"].iloc[0] if not merged.empty else None,
                    })

        last_rowid = self.get_last_rowid()
        df = self.load_data(last_rowid)
        if df.empty:
            print("No new data to process.")
            return

        df['title'] = df['title'].fillna('')
        df['content'] = df['content'].fillna('')
        df = df.reset_index(drop=True)

        index = 0
        api_key = api_keys[index % len(api_keys)]
        for i, row in tqdm(df.iterrows(), total=len(df)):
            api_key = api_keys[index % len(api_keys)]
            try:
                execute_per_row(row, api_key)
                index += 1
            except Exception as e:
                print(f"Error processing row {i}: {e}")
                time.sleep(30)
                index += 1
                api_key = api_keys[index % len(api_keys)]
                print(f"Re-execute row {i}")
                execute_per_row(row, api_key)
            time.sleep(2.1)

        # 🔹 Write in batch after loop
        if news_analysis_records:
            append_to_gsheet("news_analysis", pd.DataFrame(news_analysis_records))
        if stock_analysis_records:
            append_to_gsheet("stock_analysis", pd.DataFrame(stock_analysis_records))
        if error_logs_records:
            append_to_gsheet("error_logs", pd.DataFrame(error_logs_records))


    # def run(self):
    #     def execute_per_row(row, api_key):
    #         tickers = self.find_codes(f"{row['title']} {row['content']}")
    #         if not tickers:
    #             return None

    #         chain = self.get_chain(api_key)
    #         result = self.parse_result(
    #             chain.run({
    #                 "title": row["title"],
    #                 "content": row["content"],
    #                 "tickers": ", ".join(tickers)
    #             })
    #         )

    #         if "__error__" in result:
    #             self.write_error_log(result["__error__"], row["rowid"])
    #         else:
    #             self.write_news_analysis(result, row["rowid"])
    #             self.write_stock_analysis(result, row)

    #     last_rowid = self.get_last_rowid() 
    #     df = self.load_data(last_rowid)
    #     if df.empty:
    #         print("No new data to process.")
    #         return
    #     df['title'] = df['title'].fillna('')
    #     df['content'] = df['content'].fillna('')
    #     df = df.reset_index(drop=True)
    #     index = 0
    #     api_key = api_keys[index % len(api_keys)]
    #     for i, row in tqdm(df.iterrows(), total=len(df)):
    #         api_key = api_keys[index % len(api_keys)]
    #         try:
    #             execute_per_row(row, api_key)
    #             index += 1
    #         except Exception as e:
    #             print(f"Error processing row {i}: {e}")
    #             time.sleep(30)
    #             index += 1
    #             api_key = api_keys[index % len(api_keys)]
    #             print(f"Re-execute row {i}")
    #             execute_per_row(row, api_key)
    #         time.sleep(2.1)

if __name__ == "__main__":
    extractor = StockNewsExtractor()
    extractor.run()
