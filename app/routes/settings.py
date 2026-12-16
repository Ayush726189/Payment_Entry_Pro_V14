from app.models import utc_now
from flask import abort, Blueprint, render_template, redirect, url_for, flash, request, send_file, current_app
from flask_login import login_required, current_user
from app import db
from app.models import Settings, User
from app.utils.helpers import get_settings, log_audit, create_backup, restore_backup
from app.routes.auth import admin_required
from datetime import datetime
import os

settings_bp = Blueprint('settings', __name__, url_prefix='/settings')

@settings_bp.route('/')
@login_required
def index():
    settings = get_settings()
    return render_template('settings/index.html', settings=settings)

@settings_bp.route('/update', methods=['POST'])
@login_required
def update():
    settings = get_settings()
    
    if 'full_name' in request.form:
        full_name = request.form['full_name'].strip()
        mobile = request.form.get('personal_mobile','').strip()
        if not 2 <= len(full_name) <= 120 or len(mobile)>20:
            flash('Enter a valid name and phone number.', 'danger')
            return redirect(url_for('settings.index'))
        current_user.full_name = full_name
        current_user.mobile = mobile or None
    settings.company_name = request.form.get('company_name', '').strip() or 'Payment Entry Pro'
    settings.currency_symbol = request.form.get('currency_symbol', '₹').strip() or '₹'
    settings.currency_code = request.form.get('currency_code', 'INR').strip() or 'INR'
    settings.date_format = request.form.get('date_format', 'DD-MM-YYYY').strip()
    settings.default_payment_mode = request.form.get('default_payment_mode', 'UPI')
    settings.theme = request.form.get('theme', 'light')
    settings.address = request.form.get('address', '').strip() or None
    settings.phone = request.form.get('phone', '').strip() or None
    settings.email = request.form.get('email', '').strip() or None
    settings.updated_at = utc_now()
    
    db.session.commit()
    log_audit('UPDATE', 'Settings', settings.id, 'Settings updated')
    flash('Settings updated successfully!', 'success')
    return redirect(url_for('settings.index'))

@settings_bp.route('/backup')
@login_required
@admin_required
def backup_page():
    if not current_user.is_admin():
        abort(403)
    settings = get_settings()
    backup_dir = current_app.config['BACKUP_FOLDER']
    backups = []
    
    if os.path.exists(backup_dir):
        for f in sorted(os.listdir(backup_dir), reverse=True):
            if f.endswith('.db'):
                path = os.path.join(backup_dir, f)
                size = os.path.getsize(path)
                mtime = datetime.fromtimestamp(os.path.getmtime(path))
                backups.append({
                    'name': f,
                    'size': size,
                    'date': mtime
                })
    
    return render_template('settings/backup.html', settings=settings, backups=backups)

@settings_bp.route('/backup/create', methods=['POST'])
@login_required
@admin_required
def create_backup_route():
    if not current_user.is_admin():
        abort(403)
    try:
        path, name = create_backup()
        log_audit('BACKUP', details=f'Created backup {name}')
        flash(f'Backup created successfully: {name}', 'success')
    except Exception as e:
        flash(f'Backup failed: {str(e)}', 'danger')
    return redirect(url_for('settings.backup_page'))

@settings_bp.route('/backup/download/<filename>')
@login_required
@admin_required
def download_backup(filename):
    if not current_user.is_admin():
        abort(403)
    backup_dir = current_app.config['BACKUP_FOLDER']
    path = os.path.join(backup_dir, filename)
    if os.path.exists(path) and filename.endswith('.db'):
        return send_file(path, as_attachment=True, download_name=filename)
    flash('Backup file not found.', 'danger')
    return redirect(url_for('settings.backup_page'))

@settings_bp.route('/backup/restore/<filename>', methods=['POST'])
@login_required
@admin_required
def restore_backup_route(filename):
    if not current_user.is_admin():
        abort(403)
    try:
        restore_backup(filename)
        log_audit('RESTORE', details=f'Restored from {filename}')
        flash(f'Database restored from {filename}. Please refresh the page.', 'success')
    except Exception as e:
        flash(f'Restore failed: {str(e)}', 'danger')
    return redirect(url_for('settings.backup_page'))

@settings_bp.route('/backup/delete/<filename>', methods=['POST'])
@login_required
@admin_required
def delete_backup(filename):
    if not current_user.is_admin():
        abort(403)
    backup_dir = current_app.config['BACKUP_FOLDER']
    path = os.path.join(backup_dir, filename)
    if os.path.exists(path) and filename.endswith('.db'):
        os.remove(path)
        flash(f'Backup {filename} deleted.', 'success')
    else:
        flash('Backup not found.', 'danger')
    return redirect(url_for('settings.backup_page'))

@settings_bp.route('/users')
@login_required
@admin_required
def users():
    users_list = User.query.order_by(User.username).all()
    settings = get_settings()
    return render_template('settings/users.html', users=users_list, settings=settings)

@settings_bp.route('/users/add', methods=['POST'])
@login_required
@admin_required
def add_user():
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip()
    password = request.form.get('password', '')
    role = request.form.get('role', 'user')
    
    if role not in ('admin', 'user', 'staff') or (role == 'admin' and not current_user.is_superadmin()):
        abort(403)
    if len(password) < 10:
        flash('Use at least 10 characters.', 'danger')
        return redirect(url_for('settings.users'))
    if not username or not email or not password:
        flash('All fields are required.', 'danger')
        return redirect(url_for('settings.users'))
    
    if User.query.filter_by(username=username).first():
        flash('Username already exists.', 'danger')
        return redirect(url_for('settings.users'))
    
    if User.query.filter_by(email=email).first():
        flash('Email already exists.', 'danger')
        return redirect(url_for('settings.users'))
    
    user = User(username=username, email=email, role=role, must_change_password=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    
    log_audit('CREATE', 'User', user.id, f'Created user {username}')
    flash(f'User {username} created successfully.', 'success')
    return redirect(url_for('settings.users'))

@settings_bp.route('/users/<int:user_id>/toggle', methods=['POST'])
@login_required
@admin_required
def toggle_user(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id or user.is_superadmin() or (user.is_admin() and not current_user.is_superadmin()):
        flash('You cannot deactivate yourself.', 'danger')
        return redirect(url_for('settings.users'))
    
    user.is_active = not user.is_active
    db.session.commit()
    status = 'activated' if user.is_active else 'deactivated'
    flash(f'User {user.username} {status}.', 'success')
    return redirect(url_for('settings.users'))