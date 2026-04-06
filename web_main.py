"""
Run PaperBoom Web App.
"""

import uvicorn


if __name__ == "__main__":
    uvicorn.run("src.web_app_clean:app", host="127.0.0.1", port=8000, reload=False)
