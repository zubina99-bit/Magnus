"""Only the legacy feature tests use this explicit authentication bypass.

The actual app.py entry always requires authentication. browser_login.py tests it.
"""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app

if __name__ == '__main__':
    create_app(auth_test_bypass=True).run(port=int(os.environ.get('PORT', '5077')))