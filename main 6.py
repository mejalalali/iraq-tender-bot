import os
import json
import hashlib
import re
import unicodedata
import time
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
import gspread
from google.oauth2.service_account import Credentials

API_URL = "https://api.itp.iq/api/bus/tenders/get"
SOURCE_URL = "https://itp.iq/BUSINESS/tenders?count=100&page=0&statuses=all"
SPREADSHEET_ID = "1-B1L5GTpqngMpfvERI7mCCge2pW9dkOkszl_Ierlb3A"

STATE_FILE = Path("seen_tenders.json")
TRANSLATION_FILE = Path("translations.json")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()

BAGHDAD = ZoneInfo("Asia/Baghdad")
API_STATUSES = ["Published", "Closed", "Awarded", "Canceled"]

CATEGORIES = [
    "ساختمان و پروژه‌های عمرانی",
    "برق و انرژی",
    "نفت، گاز و پتروشیمی",
    "تجهیزات صنعتی و ماشین‌آلات",
    "مواد غذایی و کشاورزی",
    "دارو و تجهیزات پزشکی",
    "حمل‌ونقل و خودرو",
    "فناوری اطلاعات و مخابرات",
    "خدمات و پیمانکاری",
    "مواد شیمیایی و مواد اولیه",
    "آب و محیط زیست",
    "سایر موارد",
    "نیازمند بررسی",
]

HEADERS = [
    "ردیف",
    "شناسه مناقصه",
    "شماره مناقصه",
    "عنوان فارسی",
    "عنوان اصلی عربی/انگلیسی",
    "سازمان برگزارکننده",
    "استان",
    "دسته‌بندی",
    "تاریخ انتشار",
    "مهلت نهایی",
    "وضعیت",
    "لینک آگهی/سند",
    "آخرین زمان به‌روزرسانی",
]

# Rules use tender subject terms only; the publishing organization is not
# used to guess the subject category.
CATEGORY_RULES = [
    ("دارو و تجهیزات پزشکی", [
        "ادوية", "دواء", "مستلزمات طبية", "اجهزة طبية", "اجهزه طبيه",
        "مستشفى", "مستشفي", "مختبر", "لقاح", "مستلزمات طبيه", "medical",
        "pharmaceutical", "medicine", "medicines", "vaccine", "hospital",
        "laboratory", "lab equipment",
    ]),
    ("مواد غذایی و کشاورزی", [
        "مواد غذائية", "مواد غذائيه", "غذائية", "اغذية", "اغذيه", "اطعمة",
        "اطعم", "رز", "قمح", "حبوب", "زراعة", "زراعه", "بذور", "محاصيل",
        "اعلاف", "اسمدة زراعية", "اسمده زراعيه", "food", "foods", "agriculture",
        "agricultural", "seeds", "grain", "wheat", "rice", "feed",
    ]),
    ("نفت، گاز و پتروشیمی", [
        "نفط", "النفط", "غاز", "الغاز", "مصفى", "مصافي", "مشتقات نفطية",
        "مشتقات نفطيه", "وقود", "حفر ابار", "انابيب نفط", "بتروكيماويات",
        "oil", "petroleum", "crude", "gas field", "refinery", "refineries",
        "oilfield", "drilling", "petrochemical", "pipeline",
    ]),
    ("آب و محیط زیست", [
        "مياه", "ماء", "مياه الشرب", "مجاري", "صرف صحي", "معالجة المياه",
        "معالجه المياه", "محطات المياه", "نفايات", "بيئة", "بيئه", "تلوث",
        "water", "drinking water", "wastewater", "sewage", "water treatment",
        "environment", "environmental", "waste management", "pollution",
    ]),
    ("فناوری اطلاعات و مخابرات", [
        "حاسوب", "حواسيب", "كمبيوتر", "برمجيات", "نظم معلومات", "شبكات",
        "اتصالات", "اتصال", "منظومات الكترونية", "انظمة الكترونية",
        "تقنية المعلومات", "computer", "computers", "software", "hardware",
        "information technology", "network", "networking", "telecom",
        "telecommunications", "communication system",
    ]),
    ("برق و انرژی", [
        "كهرباء", "كهربائي", "الكهرباء", "طاقة", "طاقه", "محطة توليد",
