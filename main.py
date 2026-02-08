import os
import uvicorn
import requests
import traceback
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from dotenv import load_dotenv
from extractor import extract_financial_data 

load_dotenv()
app = FastAPI()

# Config
DB_API_BASE_URL = "https://iponotify.up.railway.app/api/ipo/id"

# Demo dta
DEMO_PDF_MAP = {
    "ashwini-container-movers-ipo": "https://corporateprofessionals.com/docs/IPO/Ashwini_Container/Final_RHP.pdf",
    "swiggy-ipo": "https://www.sebi.gov.in/sebi_data/attachdocs/oct-2024/1729853903823.pdf", # Example real link
    "default": "https://corporateprofessionals.com/docs/IPO/Ashwini_Container/Final_RHP.pdf" # Catch-all
}

def get_pdf_url_safe(company_id: str, api_key: str):
    url = f"{DB_API_BASE_URL.rstrip('/')}/{company_id}"
    headers = {"x-api-key": api_key, "Content-Type": "application/json"}
    
    print(f"DEBUG: Attempting to connect to API: {url}")
    
    try:
        # Try Real API
        response = requests.get(url, headers=headers, verify=False, timeout=120)
        response.raise_for_status()
        data = response.json()
        print(data)
        print(response)
        return data.get("documentUrl")
        
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
        print(f"\n[WARNING] Network Unreachable ({str(e)}). Switching to DEMO MODE.")
        
        # Fallback Logic
        fallback_url = DEMO_PDF_MAP.get(company_id)
        if not fallback_url:
            print(f"DEBUG: No specific PDF for {company_id}, using default.")
            fallback_url = DEMO_PDF_MAP["default"]
            
        return fallback_url

def download_pdf_content(url: str):
    print(f"DEBUG: Downloading PDF from {url}...")
    response = requests.get(url, verify=False, timeout=60)
    response.raise_for_status()
    return response.content

# --- MAIN ENDPOINT ---
@app.get("/process/{company_id}")
async def process_company_data(company_id: str):
    
    print(f"\n--- PROCESSING REQUEST: {company_id} ---")
    db_api_key = os.getenv("DB_API_KEY", "").strip()

    try:
        # 1. GET PDF URL (With automatic failover)
        pdf_url = await run_in_threadpool(get_pdf_url_safe, company_id, db_api_key)
        
        if not pdf_url:
            raise HTTPException(status_code=404, detail="Could not find PDF URL (API down & no fallback)")

        print(f"DEBUG: Success! Using PDF: {pdf_url}")

        # 2. DOWNLOAD PDF
        pdf_content = await run_in_threadpool(download_pdf_content, pdf_url)

        # 3. EXTRACT WITH GEMINI
        print("DEBUG: Sending to Gemini AI...")
        return await run_in_threadpool(extract_financial_data, pdf_content)

    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"System Error: {str(e)}")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)