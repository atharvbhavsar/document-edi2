import os
import sys
from dotenv import load_dotenv

# Load env variables
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")
if not api_key or "AIzaSy" not in api_key:
    print("[ERROR]: Valid GEMINI_API_KEY not found in .env file.")
    sys.exit(1)

print("[OK]: Found Gemini API Key. Testing connection...")

try:
    import google.generativeai as genai
    from PIL import Image, ImageDraw, ImageFont

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel("gemini-flash-latest")

    # Create a simple test image with text
    print("[RUN]: Creating a test image...")
    img = Image.new('RGB', (400, 200), color='white')
    d = ImageDraw.Draw(img)
    # Draw a simple box and some text
    d.rectangle([50, 50, 350, 150], outline="blue", width=3)
    d.text((80, 90), "EDI2 Vision Test Successful!", fill="black")
    
    img_path = "test_vision.png"
    img.save(img_path)

    print(f"[RUN]: Sending image to Gemini Vision API (gemini-2.0-flash)...")
    
    # Send to Gemini
    response = model.generate_content([
        "Read the text inside the blue box in this image.", 
        img
    ])
    
    print("\n" + "="*50)
    print("[SUCCESS]: Gemini Vision responded with:")
    print("-" * 50)
    print(response.text.strip())
    print("="*50 + "\n")
    
    # Clean up test image
    if os.path.exists(img_path):
        os.remove(img_path)
        
except Exception as e:
    print("\n[FAILED]: API TEST FAILED:")
    print(str(e))
