import os
import shutil
import re

src_dir = "/home/rudro/Desktop/Borad Books Chatbot/temp_clone/reference_rag/backend/app"
dst_dir = "/home/rudro/Desktop/Borad Books Chatbot/backend/app"

directories = ["api", "schemas", "services", "middleware", "formatters"]

def transform_content(text):
    # Case-sensitive replacements
    replacements = [
        (r'Mufti', r'Teacher'),
        (r'mufti', r'teacher'),
        (r'Lawyer', r'Teacher'),
        (r'lawyer', r'teacher'),
        (r'Law_ID', r'Book_ID'),
        (r'law_id', r'book_id'),
        (r'law_name', r'book_name'),
        (r'LawName', r'BookName'),
        (r'law_title', r'book_title'),
        (r'LawTitle', r'BookTitle'),
        (r'law_full_text', r'book_full_text'),
        (r'laws/ingest', r'books/upload'),
        (r'laws', r'books'),
        (r'law', r'book'),
        (r'Law', r'Book'),
        (r'Laws', r'Books'),
        (r'Legal', r'Educational'),
        (r'legal', r'educational'),
        (r'bangladesh_laws.json', r'bangladesh_books.json'),
        (r'legal_text', r'book_text'),
        (r'require_mufti_superadmin', r'require_teacher_superadmin'),
        (r'require_mufti', r'require_teacher')
    ]
    for old, new in replacements:
        text = re.sub(old, new, text)
    return text

for d in directories:
    src_path = os.path.join(src_dir, d)
    dst_path = os.path.join(dst_dir, d)
    
    if not os.path.exists(dst_path):
        os.makedirs(dst_path)
        
    for root, _, files in os.walk(src_path):
        for file in files:
            if not file.endswith('.py'):
                continue
                
            s_file = os.path.join(root, file)
            # determine relative path
            rel_path = os.path.relpath(s_file, src_path)
            d_file = os.path.join(dst_path, rel_path)
            
            # rename files if needed
            if 'law_schema' in d_file:
                d_file = d_file.replace('law_schema', 'book_schema')
                
            os.makedirs(os.path.dirname(d_file), exist_ok=True)
            
            with open(s_file, 'r', encoding='utf-8') as f:
                content = f.read()
                
            # If the file was one we already created properly (generator.py, verifier.py, retriever.py, chunk_formatter.py), skip overwriting
            if os.path.basename(d_file) in ['generator.py', 'verifier.py', 'retriever.py', 'chunk_formatter.py', 'chunker.py', 'embedder.py']:
                if os.path.exists(d_file):
                    continue # keep ours
                    
            transformed = transform_content(content)
            
            with open(d_file, 'w', encoding='utf-8') as f:
                f.write(transformed)

print("Copy and transform completed.")
