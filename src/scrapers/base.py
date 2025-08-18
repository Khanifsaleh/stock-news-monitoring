import pandas as pd
from abc import ABC, abstractmethod
from utils import now_jakarta, clean_text, query_gsheet, append_to_gsheet

class BaseScraper(ABC):
    def __init__(self, source):
        self.source = source
        self.map_columns = {
            "published": "A",
            "link": "B",
            "title": "C",
            "content": "D",
            "source": "E",
            "dw_load_ts": "F",
            "rowid": "G"
        }
        self.sheet_name = "stock_news"

    def get_last_date(self):
        """Get the most recent published date"""
        query = f"select max(A) where E = '{self.source}' label max(A) 'last_date'"
        last_date = query_gsheet(self.sheet_name, query)['last_date'].iloc[0]
        return pd.to_datetime(last_date)
    
    def get_scraped_links(self, last_date):
        """Fetch the links from the source."""
        last_date = last_date.strftime('%Y-%m-%d 00:00:00')
        query = f"select B, A, E where A >= '{last_date}' and E = '{self.source}'"
        df = query_gsheet(self.sheet_name, query)
        return df['link'].tolist() if not df.empty else []

    def get_last_rowid(self):
        """Get the last rowid from the table."""
        query = f"select max(G) label max(G) 'last_rowid'"
        df = query_gsheet(self.sheet_name, query)
        return df['last_rowid'].iloc[0].item() if not df.empty else 0

    def add_rowid(self, df: pd.DataFrame):
        """Add a rowid column to the DataFrame."""
        last_rowid = self.get_last_rowid()
        if last_rowid is not None:
            df['rowid'] = range(last_rowid + 1, last_rowid + 1 + len(df))
        return df

    def add_metadata(self, df: pd.DataFrame):
        """Add metadata columns for data warehouse."""
        df['source'] = self.source
        df['dw_load_ts'] = now_jakarta()
        df = self.add_rowid(df)
        return df
    
    def standarize_date(self, df):
        for i, row in df.iterrows():
            df.at[i, 'published'] = pd.to_datetime(row['published']).strftime('%Y-%m-%d %H:%M:%S')
        df['published'] = pd.to_datetime(df['published']).dt.strftime('%Y-%m-%d %H:%M:%S')
        return df

    @abstractmethod
    def scrape(self, last_date, links) -> pd.DataFrame:
        """
        Child classes must implement this method.
        Should return a DataFrame with columns:
        'published', 'link', 'title', 'content'
        """
        pass

    def run(self):
        """Main execution flow."""
        last_date = self.get_last_date()
        links = self.get_scraped_links(last_date)
        new_data = self.scrape(last_date, links)
        if new_data.empty:
            print("No new data to save.")
            return
        new_data = self.add_metadata(new_data)
        new_data['content'] = new_data['content'].apply(clean_text)
        new_data = new_data[list(self.map_columns)]
        new_data = self.standarize_date(new_data)
        append_to_gsheet(self.sheet_name, new_data)
        print(f"Saved {len(new_data)} new records.")