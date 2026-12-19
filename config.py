import os
from dotenv import load_dotenv
load_dotenv()
API_BASE = "https://wasifali.biz.id/jazz-claimer/api"
TIMEZONE = "Asia/Karachi"
MAX_ACCOUNTS = 10
SITE_NAME = "Jazz Daily Reward Claim"
SECRET_KEY = os.getenv("SECRET_KEY", "change-me")
ADMIN_CODE = os.getenv("ADMIN_CODE", "")
PORT = int(os.getenv("PORT", "8678"))
