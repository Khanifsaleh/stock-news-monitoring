import pandas as pd
import re
from utils.db_setup import conn

class StockInfoExtractor:
    def __init__(self):
        

    def load_data(self, news_path, company_path):
        

    def extract_codes_from_news(self, news_df, company_df):
        """
        Extract company codes from title/content if company name is mentioned (case-insensitive).
        Returns the matching company code(s), comma-separated.
        """
        name_to_code = {row['name'].lower(): row['code'] for _, row in company_df.iterrows()}
        pattern = re.compile(
            r'\b(?:' + '|'.join(re.escape(name) for name in name_to_code.keys()) + r')\b',
            re.IGNORECASE
        )

        def find_codes(text):
            matches = pattern.findall(text)
            if not matches:
                return ""
            codes = {name_to_code[m.lower()] for m in matches}
            return ','.join(sorted(codes))

        combined_text = news_df['title'].fillna('') + ' ' + news_df['content'].fillna('')
        news_df['code'] = combined_text.apply(find_codes)

        return news_df
