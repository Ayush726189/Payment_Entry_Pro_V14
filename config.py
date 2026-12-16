import os
from datetime import timedelta

basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY')
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024
    
    # Prefer DATABASE_URL env; fallback to instance/ then /tmp for compatibility
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///' + os.path.join(basedir, 'instance', 'payment_system.db')
    
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_COOKIE_SECURE = os.environ.get("HTTPS_ONLY", "0") == "1"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    
    COMPANY_NAME = 'Payment Entry Pro'
    CURRENCY_SYMBOL = '₹'
    CURRENCY_CODE = 'INR'
    DATE_FORMAT = '%d-%m-%Y'
    DEFAULT_PAYMENT_MODE = 'UPI'
    
    BACKUP_FOLDER = os.environ.get('BACKUP_FOLDER') or os.path.join(basedir, 'instance', 'backups')
    TRANSACTIONS_PER_PAGE = 20
