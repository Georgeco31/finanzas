"""Authorized catalog-only check: never generates text or embeddings, never logs credentials."""
from pathlib import Path
import os
from dotenv import dotenv_values
from google import genai
from google.genai.errors import APIError
ROOT=Path(__file__).resolve().parents[1]
def main():
    key=os.getenv('GOOGLE_API_KEY') or dotenv_values(ROOT/'.env').get('GOOGLE_API_KEY')
    if not key:
        print('CONFIGURATION: GOOGLE_API_KEY absent');return 2
    try:
        with genai.Client(api_key=key) as client:
            models={m.name for m in client.models.list()}
        for name in ('gemini-3.5-flash-lite','gemini-embedding-001'):
            print(name+': '+('AVAILABLE' if 'models/'+name in models else 'NOT IN CATALOG'))
        return 0 if all('models/'+n in models for n in ('gemini-3.5-flash-lite','gemini-embedding-001')) else 3
    except APIError as error:
        code=error.code
        category='AUTHENTICATION/PERMISSIONS' if code in (401,403) else 'QUOTA/RATE LIMIT' if code==429 else 'PROVIDER/API'
        print(f'{category}: HTTP {code} (provider body suppressed)');return 1
    except Exception:
        print('NETWORK/CLIENT: catalog check failed (details suppressed)');return 1
if __name__=='__main__':raise SystemExit(main())
