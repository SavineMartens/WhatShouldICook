"""
test_ocr.py

Standalone sanity check: confirms pytesseract can find your Tesseract
install and successfully read text out of an image, before we wire OCR
into the actual recipe pipeline.

USAGE:
    python test_ocr.py path\\to\\a\\screenshot.png
"""

import sys

import pytesseract
from PIL import Image

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python test_ocr.py <path-to-image>")
        sys.exit(1)

    image_path = sys.argv[1]
    image = Image.open(image_path)
    text = pytesseract.image_to_string(image)

    print("----- Extracted text -----")
    print(text)
    print("---------------------------")
    print(f"({len(text)} characters extracted)")

    # py test_ocr.py 'C:\\Users\\Savin\\Downloads\\WhatsApp Image 2026-08-30 at 22.15.48.jpeg'