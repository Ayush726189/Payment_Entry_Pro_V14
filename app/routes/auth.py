from app.models import utc_now
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.models import User, LoginHistory, Settings
from app.utils.helpers import log_audit, create_notification, ensure_cash_account, get_website_config
from datetime import datetime
from functools import wraps

auth_bp = Blueprint('auth', __name__)

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            flash('Admin access required.', 'danger')
            return redirect(url_for('dashboard.index'))
        return f(*args, **kwargs)
    return decorated_function

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if current_user.is_admin():
            return redirect(url_for('admin.index'))
        return redirect(url_for('dashboard.index'))
    
    cfg = get_website_config()
    
    if request.method == 'POST':
        username_or_email = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = request.form.get('remember') == 'on'
        
        if not username_or_email or not password:
            flash('Username/Email and password are required.', 'danger')
            return render_template('auth/login.html', cfg=cfg)
        
        user = User.query.filter(
            (User.username == username_or_email) | (User.email == username_or_email)
        ).first()
        
        success = False
        if user and user.check_password(password):
            if user.is_blocked:
                flash('Your account has been blocked. Contact administrator.', 'danger')
            elif not user.is_active:
                flash('Your account is inactive. Contact administrator.', 'danger')
            else:
                success = True
                login_user(user, remember=remember)
                user.last_login = utc_now()
                user.last_ip = request.remote_addr
                db.session.commit()
                
                # Login history
                hist = LoginHistory(
                    user_id=user.id,
                    ip_address=request.remote_addr,
                    user_agent=request.headers.get('User-Agent', '')[:255],
                    success=True
                )
                db.session.add(hist)
                db.session.commit()
                
                log_audit('LOGIN', details=f'User {user.username} logged in')
                
                if user.must_change_password:
                    flash('Please change your default password.', 'warning')
                    return redirect(url_for('auth.change_password'))
                
                flash(f'Welcome back, {user.full_name or user.username}!', 'success')
                next_page = None  # use known local destinations only
                if user.is_admin():
                    return redirect(next_page or url_for('admin.index'))
                return redirect(next_page or url_for('dashboard.index'))
        
        if not success:
            if user:
                hist = LoginHistory(
                    user_id=user.id,
                    ip_address=request.remote_addr,
                    user_agent=request.headers.get('User-Agent', '')[:255],
                    success=False
                )
                db.session.add(hist)
                db.session.commit()
            flash('Invalid username/email or password.', 'danger')
    
    return render_template('auth/login.html', cfg=cfg)

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    cfg = get_website_config()
    if not cfg.allow_registration:
        flash('Registration is currently disabled.', 'warning')
        return redirect(url_for('auth.login'))
    
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))
    
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        username = request.form.get('username', '').strip().lower()
        email = request.form.get('email', '').strip().lower()
        mobile = request.form.get('mobile', '').strip()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')
        
        errors = []
        if not full_name or len(full_name) < 2:
            errors.append('Full name is required.')
        if '@' in username or len(username)>80 or len(full_name)>120 or len(mobile)>20:
            errors.append('Check field lengths and use a username without @.')
        if not username or len(username) < 3:
            errors.append('Username must be at least 3 characters.')
        if not email or '@' not in email or len(email) > 120:
            errors.append('Valid email is required.')
        if len(password) < 10:
            errors.append('Password must be at least 10 characters.')
        if password != confirm:
            errors.append('Passwords do not match.')
        if User.query.filter_by(username=username).first():
            errors.append('Username already taken.')
        if User.query.filter_by(email=email).first():
            errors.append('Email already registered.')
        
        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('auth/register.html', cfg=cfg, form_data=request.form)
        
        user = User(
            full_name=full_name,
            username=username,
            email=email,
            mobile=mobile or None,
            role='user'
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        
        # Create user settings + cash account
        Settings.get_for_user(user.id)
        ensure_cash_account(user.id)
        
        for recipient in User.query.filter(User.role.in_(['admin','superadmin'])).all():
            create_notification('New user registered', f'{username} joined the workspace.',
                                user_id=recipient.id, type='info')

        log_audit('REGISTER', 'User', user.id, f'New registration: {username}')
        flash('Registration successful! Please log in.', 'success')
        return redirect(url_for('auth.login'))
    
    return render_template('auth/register.html', cfg=cfg, form_data={})

@auth_bp.route('/logout')
@login_required
def logout():
    log_audit('LOGOUT', details=f'User {current_user.username} logged out')
    logout_user()
    flash('You have been logged out successfully.', 'info')
    return redirect(url_for('auth.login'))

@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        if not current_user.check_password(current_password):
            flash('Current password is incorrect.', 'danger')
            return render_template('auth/change_password.html')
        
        if len(new_password) < 10:
            flash('New password must be at least 10 characters.', 'danger')
            return render_template('auth/change_password.html')
        
        if new_password != confirm_password:
            flash('New passwords do not match.', 'danger')
            return render_template('auth/change_password.html')
        
        if current_user.check_password(new_password) or new_password in ('admin', 'admin123', 'password', '123456'):
            flash('Please choose a stronger password.', 'danger')
            return render_template('auth/change_password.html')
        
        current_user.set_password(new_password)
        current_user.must_change_password = False
        db.session.commit()
        log_audit('PASSWORD_CHANGE', details='Password changed successfully')
        flash('Password changed successfully!', 'success')
        
        if current_user.is_admin():
            return redirect(url_for('admin.index'))
        return redirect(url_for('dashboard.index'))
    
    return render_template('auth/change_password.html')
