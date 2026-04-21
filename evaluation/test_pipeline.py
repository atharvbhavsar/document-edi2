import os
import time
import requests
import json

BASE_URL = "http://127.0.0.1:8000"
USAGE_KEY = "mysecretkey123"

# The documents available
PDF_PATH = "data/pdf/IT-A6-Assignment 1-MDM.pdf"

def main():
    print("=== DocuMentor AI Pipeline Test ===")
    
    print("\n[1] Uploading Document...")
    with open(PDF_PATH, "rb") as f:
        up_res = requests.post(
            f"{BASE_URL}/upload-file?key={USAGE_KEY}",
            files={"file": f}
        )
    print("Upload Status:", up_res.status_code)
    
    doc_id = None
    if up_res.status_code == 200:
        doc_id = up_res.json().get("doc_id")
    print("Using Document ID:", doc_id)
    
    if not doc_id:
        print("ERROR: Failed to upload and get doc_id.")
        return

    # 2. Query Tests
    queries = [
       "What is the main topic of this assignment or document?", # General summarization
       "Extract any specific tables, guidelines, or structured constraints mentioned.", # Information extraction
       "What is the significance of the mathematical formulas or code snippets present? Explain them.", # Deep semantic understanding
       "Is there any information about who created this or when it is due?", # Entity extraction
       "Tell me a joke about dogs." # Out-of-domain rejection test
    ]
    
    print("\n[2] Executing Queries...")
    for q in queries:
        print(f"\n-> Q: {q}")
        start = time.time()
        q_res = requests.post(
             f"{BASE_URL}/question?key={USAGE_KEY}",
             json={"question": q}
        )
        print(f"Time: {time.time()-start:.2f}s | Status: {q_res.status_code}")
        if q_res.status_code == 200:
            print("Answer:", q_res.json().get('answer'))
        else:
            print("Error Answer:", q_res.text)

import sys
sys.stdout.reconfigure(encoding='utf-8')

if __name__ == "__main__":
    main()
