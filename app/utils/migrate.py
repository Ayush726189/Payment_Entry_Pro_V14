"""
Safe SQLite schema migration utility.
Adds missing tables and columns without dropping existing data.
"""
import os
import shutil
import sqlite3
from datetime import datetime
from flask import current_app


def get_db_path():
    uri = current_app.config['SQLALCHEMY_DATABASE_URI']
    if uri.startswith('sqlite:///'):
        path = uri.replace('sqlite:///', '', 1)
        if path.startswith('/') and not path.startswith('///'):
            return path
        # relative
        return path
    return None


def backup_database():
    """Create a timestamped backup before any schema change."""
    db_path = get_db_path()
    if not db_path or not os.path.exists(db_path):
        return None
    
    backup_dir = current_app.config.get('BACKUP_FOLDER') or os.path.join(os.path.dirname(db_path), 'backups')
    os.makedirs(backup_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup_name = f'pre_migrate_{timestamp}.db'
    backup_path = os.path.join(backup_dir, backup_name)
    with sqlite3.connect(db_path) as source, sqlite3.connect(backup_path) as target:
        source.backup(target)
    print(f'[MIGRATE] Backup created: {backup_path}')
    return backup_path


def get_existing_columns(conn, table_name):
    cur = conn.cursor()
    cur.execute(f'PRAGMA table_info({table_name})')
    return {row[1] for row in cur.fetchall()}


def table_exists(conn, table_name):
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
    return cur.fetchone() is not None


def add_column_if_missing(conn, table, column, col_type, default=None):
    """Safely ADD COLUMN if it doesn't exist. SQLite supports ADD COLUMN."""
    existing = get_existing_columns(conn, table)
    if column in existing:
        return False  # already exists
    
    sql = f'ALTER TABLE {table} ADD COLUMN {column} {col_type}'
    if default is not None:
        # SQLite allows DEFAULT in ADD COLUMN
        if isinstance(default, str):
            sql += f" DEFAULT '{default}'"
        else:
            sql += f' DEFAULT {default}'
    
    conn.execute(sql)
    print(f'[MIGRATE] Added column {table}.{column} ({col_type})')
    return True


def safe_migrate():
    """
    Compare models to actual SQLite schema and add missing columns/tables.
    NEVER drops tables or columns. NEVER deletes data.
    """
    db_path = get_db_path()
    if not db_path:
        print('[MIGRATE] Not SQLite — skipping safe migrate')
        return
    
    # Ensure directory exists
    os.makedirs(os.path.dirname(db_path) or '.', exist_ok=True)
    
    # Backup if DB exists and has data
    if os.path.exists(db_path) and os.path.getsize(db_path) > 0:
        backup_database()
    
    conn = sqlite3.connect(db_path)
    conn.execute('PRAGMA foreign_keys = ON')
    
    try:
        changes = 0
        
        # --- transactions table ---
        if table_exists(conn, 'transactions'):
            # Required columns that may be missing from older schemas
            txn_columns = {
                'user_id': ('INTEGER', None),
                'transaction_id': ('VARCHAR(30)', None),
                'transaction_date': ('DATE', None),
                'payment_mode': ('VARCHAR(20)', None),
                'bank_account_id': ('INTEGER', None),
                'utr_number': ('VARCHAR(50)', None),
                'cheque_number': ('VARCHAR(50)', None),
                'credit_amount': ('NUMERIC(15, 2)', 0),
                'debit_amount': ('NUMERIC(15, 2)', 0),
                'description': ('TEXT', None),
                'customer_name': ('VARCHAR(100)', None),
                'customer_id': ('INTEGER', None),  # THE MISSING COLUMN
                'transaction_reference': ('VARCHAR(100)', None),
                'notes': ('TEXT', None),
                'running_balance': ('NUMERIC(15, 2)', 0),
                'created_by': ('INTEGER', None),
                'created_at': ('DATETIME', None),
                'updated_at': ('DATETIME', None),
            }
            for col, (ctype, default) in txn_columns.items():
                if add_column_if_missing(conn, 'transactions', col, ctype, default):
                    changes += 1
        else:
            print('[MIGRATE] transactions table missing — will be created by db.create_all()')
        
        # --- users table ---
        if table_exists(conn, 'users'):
            user_columns = {
                'full_name': ('VARCHAR(120)', None),
                'mobile': ('VARCHAR(20)', None),
                'is_blocked': ('BOOLEAN', 0),
                'must_change_password': ('BOOLEAN', 0),
                'profile_image': ('VARCHAR(255)', None),
                'last_ip': ('VARCHAR(45)', None),
                'last_login': ('DATETIME', None),
                'created_at': ('DATETIME', None),
                'is_active': ('BOOLEAN', 1),
                'role': ('VARCHAR(20)', 'user'),
            }
            for col, (ctype, default) in user_columns.items():
                if add_column_if_missing(conn, 'users', col, ctype, default):
                    changes += 1
        
        # --- bank_accounts table ---
        if table_exists(conn, 'bank_accounts'):
            bank_columns = {
                'user_id': ('INTEGER', None),
                'ifsc_code': ('VARCHAR(20)', None),
                'branch_name': ('VARCHAR(100)', None),
                'is_active': ('BOOLEAN', 1),
                'is_cash': ('BOOLEAN', 0),
                'created_at': ('DATETIME', None),
                'updated_at': ('DATETIME', None),
            }
            for col, (ctype, default) in bank_columns.items():
                if add_column_if_missing(conn, 'bank_accounts', col, ctype, default):
                    changes += 1
        
        # --- settings table ---
        if table_exists(conn, 'settings'):
            settings_columns = {
                'user_id': ('INTEGER', None),
                'company_name': ('VARCHAR(150)', None),
                'currency_symbol': ('VARCHAR(5)', None),
                'currency_code': ('VARCHAR(10)', None),
                'date_format': ('VARCHAR(20)', None),
                'default_payment_mode': ('VARCHAR(20)', None),
                'theme': ('VARCHAR(20)', None),
                'address': ('TEXT', None),
                'phone': ('VARCHAR(20)', None),
                'email': ('VARCHAR(100)', None),
                'logo_path': ('VARCHAR(255)', None),
                'updated_at': ('DATETIME', None),
            }
            for col, (ctype, default) in settings_columns.items():
                if add_column_if_missing(conn, 'settings', col, ctype, default):
                    changes += 1
        
        # --- customers table: create if missing via create_all, or add columns ---
        if table_exists(conn, 'customers'):
            cust_columns = {
                'user_id': ('INTEGER', None),
                'name': ('VARCHAR(120)', None),
                'mobile': ('VARCHAR(20)', None),
                'email': ('VARCHAR(120)', None),
                'address': ('TEXT', None),
                'notes': ('TEXT', None),
                'is_active': ('BOOLEAN', 1),
                'created_at': ('DATETIME', None),
                'updated_at': ('DATETIME', None),
            }
            for col, (ctype, default) in cust_columns.items():
                if add_column_if_missing(conn, 'customers', col, ctype, default):
                    changes += 1
        
        # --- video_backgrounds ---
        if table_exists(conn, 'video_backgrounds'):
            vid_columns = {
                'title': ('VARCHAR(150)', None),
                'description': ('TEXT', None),
                'filename': ('VARCHAR(255)', None),
                'original_filename': ('VARCHAR(255)', None),
                'file_size': ('INTEGER', 0),
                'duration': ('FLOAT', 0),
                'thumbnail': ('VARCHAR(255)', None),
                'mime_type': ('VARCHAR(50)', None),
                'is_published': ('BOOLEAN', 0),
                'section': ('VARCHAR(50)', None),
                'loop_enabled': ('BOOLEAN', 1),
                'autoplay': ('BOOLEAN', 1),
                'muted': ('BOOLEAN', 1),
                'show_controls': ('BOOLEAN', 0),
                'opacity': ('FLOAT', 0.4),
                'blur': ('INTEGER', 0),
                'overlay_color': ('VARCHAR(20)', None),
                'overlay_opacity': ('FLOAT', 0.5),
                'playback_speed': ('FLOAT', 1.0),
                'start_time': ('FLOAT', 0),
                'end_time': ('FLOAT', 0),
                'mobile_enabled': ('BOOLEAN', 1),
                'desktop_enabled': ('BOOLEAN', 1),
                'sort_order': ('INTEGER', 0),
                'playlist_id': ('INTEGER', None),
                'created_at': ('DATETIME', None),
                'updated_at': ('DATETIME', None),
            }
            for col, (ctype, default) in vid_columns.items():
                if add_column_if_missing(conn, 'video_backgrounds', col, ctype, default):
                    changes += 1
        
        conn.commit()
        
        if changes:
            print(f'[MIGRATE] Applied {changes} column addition(s)')
        else:
            print('[MIGRATE] Schema up to date — no column changes needed')
        
    except Exception as e:
        conn.rollback()
        print(f'[MIGRATE] ERROR: {e}')
        raise
    finally:
        conn.close()
