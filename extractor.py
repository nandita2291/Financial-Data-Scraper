import os
import json
import base64
import io
import requests
import pypdf  
from dotenv import load_dotenv

load_dotenv()

#SMART FILTERING LOGIC
#this will scan the pdf for financial keywords and only retun the relevant pages
def smart_filter_pdf(pdf_bytes):
    print("DEBUG: Smart-Filtering PDF pages...")
    
    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)
    
    keywords = [
        "Restated Consolidated Statement of Assets and Liabilities",
        "Restated Consolidated Statement of Profit and Loss",
        "Statement of Profit and Loss", 
        "Balance Sheet",
        "Financial Information"
    ]
    
    relevant_pages = set()
    
    # 1. Scan every page for keywords
    for i in range(total_pages):
        try:
            text = reader.pages[i].extract_text()
            if not text: continue
            
            # If we find a keyword, we grab this page AND the next 2 pages 
            # (because tables often spill over)
            for key in keywords:
                if key.lower() in text.lower():
                    relevant_pages.add(i)
                    if i + 1 < total_pages: relevant_pages.add(i + 1)
                    if i + 2 < total_pages: relevant_pages.add(i + 2)
                    break # Found a keyword, move to next page
                    
        except Exception:
            continue

    # 2. If we found nothing, fallback to sending the first 50 pages or whole doc
    if not relevant_pages:
        print("DEBUG: No keywords found. Sending first 50 pages as fallback.")
        relevant_pages = set(range(min(50, total_pages)))

    # 3. Create a new, smaller PDF
    writer = pypdf.PdfWriter()
    sorted_pages = sorted(list(relevant_pages))
    
    print(f"DEBUG: Optimization! Reduced {total_pages} pages to {len(sorted_pages)} pages.")
    
    for p in sorted_pages:
        writer.add_page(reader.pages[p])
        
    output_stream = io.BytesIO()
    writer.write(output_stream)
    return output_stream.getvalue()

# MAIN EXTRACTION LOGIC
def extract_financial_data(pdf_bytes):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {"error": "Missing GEMINI_API_KEY"}

    try:
        # RUN THE OPTIMIZER
        # This cuts the PDF down from ~400 pages to ~5-10 pages
        optimized_pdf_bytes = smart_filter_pdf(pdf_bytes)
        
        # Convert to Base64 for the API
        pdf_base64 = base64.b64encode(optimized_pdf_bytes).decode('utf-8')

        # 2. DEFINE THE REQUEST 
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        
        headers = {"Content-Type": "application/json"}
        
        payload = {
            "contents": [{
                "parts": [
                    {
                        "text": """
                        You are a financial analyst. Extract data from this specific section of the document.
                        Return ONLY valid JSON with this structure:
                        {
                            "periods": ["FY21", "FY22", "FY23"],
                            "financials": {
                                "Total Revenue": [100, 150, 200],
                                "Profit After Tax": [10, 15, 20]
                            },
                            "currency": "INR",
                            "unit_scale": "Crores"
                        }
                        Rules:
                        1. Look for 'Restated Consolidated Statement' tables first.
                        2. Use null for missing data.
                        3. No markdown formatting, just raw JSON.
                        """
                    },
                    {
                        "inline_data": {
                            "mime_type": "application/pdf",
                            "data": pdf_base64
                        }
                    }
                ]
            }],
            "generationConfig": {
                "temperature": 0.0,
                "response_mime_type": "application/json"
            }
        }

        # 3. SEND REQUEST
        print("DEBUG: Sending optimized PDF to AI...")
        response = requests.post(url, headers=headers, json=payload, timeout=50)
        
        if response.status_code != 200:
            print(f"Google API Error: {response.text}")
            return {"error": f"Google refused: {response.status_code}", "details": response.text}

        result = response.json()

        usage = result.get("usageMetadata", {})
        prompt_tokens = usage.get("promptTokenCount", 0)
        resp_tokens = usage.get("candidatesTokenCount", 0)
        total = usage.get("totalTokenCount", 0)
        
        print(f"\n TOKEN USAGE REPORT:")
        print(f"   - Input (PDF + Prompt): {prompt_tokens}")
        print(f"   - Output (JSON):        {resp_tokens}")
        print(f"   - TOTAL:                {total}")
        print(f"   -----------------------------\n")
        
        try:
            raw_text = result["candidates"][0]["content"]["parts"][0]["text"]
            clean_text = raw_text.replace("```json", "").replace("```", "").strip()
            return json.loads(clean_text)
            
        except (KeyError, IndexError):
            return {"error": "AI returned empty response", "raw": result}

    except Exception as e:
        print(f"Critical Extraction Error: {str(e)}")
        # Fallback: Return empty structure instead of crashing
        return {"periods": [], "financials": {}, "error": str(e)}