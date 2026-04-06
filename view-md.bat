@echo off
REM Convert Markdown to HTML and open in browser
REM Requires: pip install markdown

echo Converting Markdown to HTML...

python -c "import markdown; html = markdown.markdown(open('%1', 'r', encoding='utf-8').read(), extensions=['extra', 'toc']); open('%~dpn1.html', 'w', encoding='utf-8').write('<html><head><meta charset=\"utf-8\"><style>body{font-family:system-ui,-apple-system,sans-serif;max-width:800px;margin:40px auto;line-height:1.6;padding:0 20px}code{background:#f4f4f4;padding:2px 6px;border-radius:3px}pre{background:#f4f4f4;padding:15px;overflow-x:auto}blockquote{border-left:4px solid #ddd;padding-left:20px;color:#666}table{border-collapse:collapse;width:100%%}th,td{border:1px solid #ddd;padding:8px;text-align:left}th{background:#f4f4f4}img{max-width:100%%}</style></head><body>' + html + '</body></html>')"

echo Opening in browser...
start "%~dpn1.html"
