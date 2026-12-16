from app import db
from app.models import (
    BankAccount, Transaction, AuditLog, Settings, WebsiteConfig,
    ParticleSettings, AnimationSettings, Notification, User
)
from datetime import datetime, date
from decimal import Decimal
from flask import request, current_app
from flask_login import current_user
from sqlalchemy import func
import os
import shutil

def get_settings(user_id=None):
    if user_id is None and current_user.is_authenticated:
        user_id = current_user.id
    if user_id:
        return Settings.get_for_user(user_id)
    return Settings(company_name='Payment Entry Pro', currency_symbol='₹')

def get_website_config():
    return WebsiteConfig.get()

def get_particle_settings():
    return ParticleSettings.get()

def get_animation_settings():
    return AnimationSettings.get()

def format_currency(amount, symbol='₹'):
    try:
        amount = float(amount or 0)
        return f"{symbol}{amount:,.2f}"
    except:
        return f"{symbol}0.00"

def format_date(d, fmt='%d-%m-%Y'):
    if not d:
        return ''
    if isinstance(d, str):
        return d
    return d.strftime(fmt)

def log_audit(action, entity_type=None, entity_id=None, details=None):
    try:
        log = AuditLog(
            user_id=current_user.id if current_user.is_authenticated else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
            ip_address=request.remote_addr if request else None
        )
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()

def create_notification(title, message, user_id=None, type='info', link=None, created_by=None):
    try:
        n = Notification(
            user_id=user_id,
            title=title,
            message=message,
            type=type,
            link=link,
            created_by=created_by or (current_user.id if current_user.is_authenticated else None)
        )
        db.session.add(n)
        db.session.commit()
        return n
    except Exception:
        db.session.rollback()
        return None

def recalculate_bank_balance(bank_id):
    bank = db.session.get(BankAccount, bank_id)
    if not bank:
        return
    result = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0)
    ).filter(Transaction.bank_account_id == bank_id).first()
    total_credit = Decimal(str(result[0] or 0))
    total_debit = Decimal(str(result[1] or 0))
    bank.current_balance = Decimal(str(bank.opening_balance or 0)) + total_credit - total_debit
    db.session.flush()
    return bank.current_balance

def update_running_balances(bank_id):
    bank = db.session.get(BankAccount, bank_id)
    if not bank:
        return
    transactions = Transaction.query.filter_by(bank_account_id=bank_id, user_id=bank.user_id)\
        .order_by(Transaction.transaction_date.asc(), Transaction.id.asc()).all()
    balance = Decimal(str(bank.opening_balance or 0))
    for txn in transactions:
        balance += Decimal(str(txn.credit_amount or 0)) - Decimal(str(txn.debit_amount or 0))
        txn.running_balance = balance
    bank.current_balance = balance
    db.session.flush()

def apply_transaction_effect(bank_id, credit, debit, reverse=False):
    bank = db.session.get(BankAccount, bank_id)
    if not bank:
        raise ValueError("Bank account not found")
    credit = Decimal(str(credit or 0))
    debit = Decimal(str(debit or 0))
    if reverse:
        bank.current_balance = Decimal(str(bank.current_balance)) - credit + debit
    else:
        bank.current_balance = Decimal(str(bank.current_balance)) + credit - debit
    db.session.flush()
    return bank.current_balance

def get_dashboard_stats(user_id):
    today = date.today()
    totals = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0).label('total_credit'),
        func.coalesce(func.sum(Transaction.debit_amount), 0).label('total_debit'),
        func.count(Transaction.id).label('total_txns')
    ).filter(Transaction.user_id == user_id).first()
    
    today_stats = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0).label('today_credit'),
        func.coalesce(func.sum(Transaction.debit_amount), 0).label('today_debit')
    ).filter(Transaction.user_id == user_id, Transaction.transaction_date == today).first()
    
    banks = BankAccount.query.filter_by(user_id=user_id, is_active=True).all()
    total_balance = sum(float(b.current_balance or 0) for b in banks)
    cash_account = BankAccount.query.filter_by(user_id=user_id, is_cash=True, is_active=True).first()
    cash_balance = float(cash_account.current_balance) if cash_account else 0.0
    
    return {
        'total_credit': float(totals.total_credit or 0),
        'total_debit': float(totals.total_debit or 0),
        'total_balance': total_balance,
        'total_transactions': totals.total_txns or 0,
        'today_credit': float(today_stats.today_credit or 0),
        'today_debit': float(today_stats.today_debit or 0),
        'cash_balance': cash_balance,
        'bank_balance': total_balance - cash_balance
    }

def get_monthly_overview(user_id, year=None, month=None):
    from calendar import monthrange
    if not year:
        year = date.today().year
    if not month:
        month = date.today().month
    data = []
    current = date(year, month, 1)
    for i in range(5, -1, -1):
        m = current.month - i
        y = current.year
        while m <= 0:
            m += 12
            y -= 1
        start = date(y, m, 1)
        end = date(y, m, monthrange(y, m)[1])
        result = db.session.query(
            func.coalesce(func.sum(Transaction.credit_amount), 0),
            func.coalesce(func.sum(Transaction.debit_amount), 0)
        ).filter(
            Transaction.user_id == user_id,
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end
        ).first()
        data.append({
            'month': start.strftime('%b %Y'),
            'credit': float(result[0] or 0),
            'debit': float(result[1] or 0)
        })
    return data

def ensure_cash_account(user_id):
    cash = BankAccount.query.filter_by(user_id=user_id, is_cash=True).first()
    if not cash:
        cash = BankAccount(
            user_id=user_id,
            bank_name='Cash',
            account_holder='Cash Account',
            account_number='CASH-001',
            opening_balance=0,
            current_balance=0,
            is_cash=True,
            is_active=True
        )
        db.session.add(cash)
        db.session.commit()
    return cash

def create_backup():
    db_path = current_app.config['SQLALCHEMY_DATABASE_URI'].replace('sqlite:///', '')
    if not os.path.exists(db_path):
        return None
    backup_dir = current_app.config['BACKUP_FOLDER']
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup_name = f'payment_backup_{timestamp}.db'
    backup_path = os.path.join(backup_dir, backup_name)
    import sqlite3
    with sqlite3.connect(db_path) as source, sqlite3.connect(backup_path) as target:
        source.backup(target)
    return backup_path, backup_name

def restore_backup(backup_filename):
    backup_dir = current_app.config['BACKUP_FOLDER']
    if os.path.basename(backup_filename) != backup_filename or not backup_filename.endswith(".db"):
        raise ValueError("Invalid backup name")
    backup_path = os.path.join(backup_dir, backup_filename)
    if not os.path.exists(backup_path):
        raise FileNotFoundError("Backup file not found")
    db_path = current_app.config['SQLALCHEMY_DATABASE_URI'].replace('sqlite:///', '')
    if not current_app.config['SQLALCHEMY_DATABASE_URI'].startswith('sqlite:///'):
        raise ValueError('Restore is available for SQLite only.')
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(backup_path)) as source:
        if source.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('Backup failed the database check.')
        names = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'users','bank_accounts','transactions'} <= names:
            raise ValueError('Not a payment database.')
        create_backup()
        db.session.remove()
        db.engine.dispose()
        with closing(sqlite3.connect(db_path)) as target:
            source.backup(target)
    from app.utils.migrate import safe_migrate
    safe_migrate()
    db.create_all()
    return True

def get_admin_stats():
    total_users = User.query.filter(User.role != 'superadmin').count()
    active_users = User.query.filter(User.role != 'superadmin', User.is_active == True, User.is_blocked == False).count()
    blocked_users = User.query.filter(User.is_blocked == True).count()
    total_txns = Transaction.query.count()
    totals = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0)
    ).first()
    total_banks = BankAccount.query.filter_by(is_cash=False).count()
    recent_users = User.query.filter(User.role != 'superadmin').order_by(User.created_at.desc()).limit(5).all()
    recent_activity = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(10).all()
    return {
        'total_users': total_users,
        'active_users': active_users,
        'blocked_users': blocked_users,
        'total_transactions': total_txns,
        'total_credit': float(totals[0] or 0),
        'total_debit': float(totals[1] or 0),
        'total_banks': total_banks,
        'recent_users': recent_users,
        'recent_activity': recent_activity
    }
