from app import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
import uuid
import json
from datetime import timezone


def utc_now():
    # Existing SQLite timestamps are stored as naive UTC.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120))
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    mobile = db.Column(db.String(20))
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), default='user')  # user / admin / superadmin
    is_active = db.Column(db.Boolean, default=True)
    is_blocked = db.Column(db.Boolean, default=False)
    must_change_password = db.Column(db.Boolean, default=False)
    profile_image = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=utc_now)
    last_login = db.Column(db.DateTime)
    last_ip = db.Column(db.String(45))
    
    banks = db.relationship('BankAccount', backref='owner', lazy='dynamic', foreign_keys='BankAccount.user_id')
    transactions = db.relationship('Transaction', backref='owner', lazy='dynamic', foreign_keys='Transaction.user_id')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic', foreign_keys='Notification.user_id')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password, method='pbkdf2:sha256')
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def is_admin(self):
        return self.role in ('admin', 'superadmin')
    
    def is_superadmin(self):
        return self.role == 'superadmin'
    
    def __repr__(self):
        return f'<User {self.username}>'


class BankAccount(db.Model):
    __tablename__ = 'bank_accounts'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    bank_name = db.Column(db.String(100), nullable=False)
    account_holder = db.Column(db.String(100), nullable=False)
    account_number = db.Column(db.String(50), nullable=False)
    ifsc_code = db.Column(db.String(20))
    branch_name = db.Column(db.String(100))
    opening_balance = db.Column(db.Numeric(15, 2), default=0.00)
    current_balance = db.Column(db.Numeric(15, 2), default=0.00)
    is_active = db.Column(db.Boolean, default=True)
    is_cash = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utc_now)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    transactions = db.relationship('Transaction', backref='bank', lazy='dynamic')
    
    def masked_account_number(self):
        if not self.account_number or len(self.account_number) < 4:
            return '****'
        return 'XXXX' + self.account_number[-4:]
    
    def __repr__(self):
        return f'<BankAccount {self.bank_name} - {self.masked_account_number()}>'


class Transaction(db.Model):
    __tablename__ = 'transactions'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    transaction_id = db.Column(db.String(30), unique=True, nullable=False, index=True)
    transaction_date = db.Column(db.Date, nullable=False, index=True)
    payment_mode = db.Column(db.String(20), nullable=False)
    bank_account_id = db.Column(db.Integer, db.ForeignKey('bank_accounts.id'), nullable=False)
    utr_number = db.Column(db.String(50), index=True)
    cheque_number = db.Column(db.String(50))
    credit_amount = db.Column(db.Numeric(15, 2), default=0.00)
    debit_amount = db.Column(db.Numeric(15, 2), default=0.00)
    description = db.Column(db.Text)
    customer_name = db.Column(db.String(100))
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'))
    transaction_reference = db.Column(db.String(100))
    notes = db.Column(db.Text)
    running_balance = db.Column(db.Numeric(15, 2), default=0.00)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=utc_now)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    creator = db.relationship('User', foreign_keys=[created_by], backref='created_transactions')
    
    @staticmethod
    def generate_transaction_id():
        today = datetime.now().strftime('%Y%m%d')
        unique = uuid.uuid4().hex[:6].upper()
        return f'TXN-{today}-{unique}'
    
    def net_amount(self):
        return float(self.credit_amount or 0) - float(self.debit_amount or 0)
    
    def __repr__(self):
        return f'<Transaction {self.transaction_id}>'


class Settings(db.Model):
    """Per-user settings"""
    __tablename__ = 'settings'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True)
    company_name = db.Column(db.String(150), default='My Business')
    currency_symbol = db.Column(db.String(5), default='₹')
    currency_code = db.Column(db.String(10), default='INR')
    date_format = db.Column(db.String(20), default='DD-MM-YYYY')
    default_payment_mode = db.Column(db.String(20), default='UPI')
    theme = db.Column(db.String(20), default='light')
    address = db.Column(db.Text)
    phone = db.Column(db.String(20))
    email = db.Column(db.String(100))
    logo_path = db.Column(db.String(255))
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    @staticmethod
    def get_for_user(user_id):
        s = Settings.query.filter_by(user_id=user_id).first()
        if not s:
            s = Settings(user_id=user_id)
            db.session.add(s)
            db.session.commit()
        return s


class WebsiteConfig(db.Model):
    """Global website configuration (admin controlled)"""
    __tablename__ = 'website_config'
    
    id = db.Column(db.Integer, primary_key=True)
    website_name = db.Column(db.String(150), default='Payment Entry Pro')
    website_title = db.Column(db.String(200), default='Professional Payment Management')
    website_description = db.Column(db.Text, default='Premium Financial Management Platform')
    footer_text = db.Column(db.String(255), default='All rights reserved.')
    copyright_text = db.Column(db.String(255), default='© 2026 Payment Entry Pro')
    primary_color = db.Column(db.String(20), default='#242044')
    secondary_color = db.Column(db.String(20), default='#9481ef')
    accent_color = db.Column(db.String(20), default='#6046db')
    background_color = db.Column(db.String(20), default='#0f172a')
    font_family = db.Column(db.String(100), default='DM Sans')
    logo_path = db.Column(db.String(255))
    favicon_path = db.Column(db.String(255))
    login_logo_path = db.Column(db.String(255))
    background_image = db.Column(db.String(255))
    background_video = db.Column(db.String(255))
    background_blur = db.Column(db.Integer, default=0)
    background_opacity = db.Column(db.Float, default=1.0)
    gradient_enabled = db.Column(db.Boolean, default=True)
    maintenance_mode = db.Column(db.Boolean, default=False)
    maintenance_message = db.Column(db.Text, default='We are under maintenance. Please check back soon.')
    allow_registration = db.Column(db.Boolean, default=True)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    @staticmethod
    def get():
        cfg = WebsiteConfig.query.first()
        if not cfg:
            cfg = WebsiteConfig()
            db.session.add(cfg)
            db.session.commit()
        return cfg


class ParticleSettings(db.Model):
    """Particle background settings (admin controlled)"""
    __tablename__ = 'particle_settings'
    
    id = db.Column(db.Integer, primary_key=True)
    enabled = db.Column(db.Boolean, default=True)
    falling_enabled = db.Column(db.Boolean, default=True)
    connecting_lines = db.Column(db.Boolean, default=True)
    mouse_interaction = db.Column(db.Boolean, default=True)
    particle_color = db.Column(db.String(30), default='#63b3ed')
    particle_color2 = db.Column(db.String(30), default='#9481ef')
    line_color = db.Column(db.String(30), default='#6046db')
    speed = db.Column(db.Float, default=1.0)          # 0.1 - 5.0
    density = db.Column(db.Integer, default=60)        # particle count
    size_min = db.Column(db.Float, default=1.0)
    size_max = db.Column(db.Float, default=3.5)
    opacity = db.Column(db.Float, default=0.6)
    direction = db.Column(db.String(20), default='down')  # down, up, random
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    @staticmethod
    def get():
        s = ParticleSettings.query.first()
        if not s:
            s = ParticleSettings()
            db.session.add(s)
            db.session.commit()
        return s
    
    def to_dict(self):
        return {
            'enabled': self.enabled,
            'falling_enabled': self.falling_enabled,
            'connecting_lines': self.connecting_lines,
            'mouse_interaction': self.mouse_interaction,
            'particle_color': self.particle_color,
            'particle_color2': self.particle_color2,
            'line_color': self.line_color,
            'speed': self.speed,
            'density': self.density,
            'size_min': self.size_min,
            'size_max': self.size_max,
            'opacity': self.opacity,
            'direction': self.direction
        }


class AnimationSettings(db.Model):
    """Global animation control (admin)"""
    __tablename__ = 'animation_settings'
    
    id = db.Column(db.Integer, primary_key=True)
    all_animations = db.Column(db.Boolean, default=True)
    page_transitions = db.Column(db.Boolean, default=True)
    card_animations = db.Column(db.Boolean, default=True)
    button_animations = db.Column(db.Boolean, default=True)
    sidebar_animations = db.Column(db.Boolean, default=True)
    background_animations = db.Column(db.Boolean, default=True)
    login_animations = db.Column(db.Boolean, default=True)
    dashboard_animations = db.Column(db.Boolean, default=True)
    loading_animations = db.Column(db.Boolean, default=True)
    animation_speed = db.Column(db.Float, default=1.0)  # 0.5 - 2.0
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    @staticmethod
    def get():
        s = AnimationSettings.query.first()
        if not s:
            s = AnimationSettings()
            db.session.add(s)
            db.session.commit()
        return s
    
    def to_dict(self):
        return {
            'all_animations': self.all_animations,
            'page_transitions': self.page_transitions,
            'card_animations': self.card_animations,
            'button_animations': self.button_animations,
            'sidebar_animations': self.sidebar_animations,
            'background_animations': self.background_animations,
            'login_animations': self.login_animations,
            'dashboard_animations': self.dashboard_animations,
            'loading_animations': self.loading_animations,
            'animation_speed': self.animation_speed
        }


class Notification(db.Model):
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)  # null = all users
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text)
    type = db.Column(db.String(30), default='info')  # info, success, warning, danger, announcement
    is_read = db.Column(db.Boolean, default=False)
    link = db.Column(db.String(255))
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=utc_now)
    
    def __repr__(self):
        return f'<Notification {self.title}>'


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    action = db.Column(db.String(50), nullable=False)
    entity_type = db.Column(db.String(50))
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, default=utc_now)
    
    user = db.relationship('User', backref='audit_logs')


class LoginHistory(db.Model):
    __tablename__ = 'login_history'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.String(255))
    success = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=utc_now)
    
    user = db.relationship('User', backref='login_history')


class VideoBackground(db.Model):
    """Uploaded video files for website backgrounds"""
    __tablename__ = 'video_backgrounds'
    
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    filename = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255))
    file_size = db.Column(db.Integer, default=0)
    duration = db.Column(db.Float, default=0)
    thumbnail = db.Column(db.String(255))
    mime_type = db.Column(db.String(50), default='video/mp4')
    is_published = db.Column(db.Boolean, default=False)
    section = db.Column(db.String(50), default='homepage')  # homepage, login, register, dashboard, payment, history, global
    loop_enabled = db.Column(db.Boolean, default=True)
    autoplay = db.Column(db.Boolean, default=True)
    muted = db.Column(db.Boolean, default=True)
    show_controls = db.Column(db.Boolean, default=False)
    opacity = db.Column(db.Float, default=0.4)
    blur = db.Column(db.Integer, default=0)
    overlay_color = db.Column(db.String(20), default='#000000')
    overlay_opacity = db.Column(db.Float, default=0.5)
    playback_speed = db.Column(db.Float, default=1.0)
    start_time = db.Column(db.Float, default=0)
    end_time = db.Column(db.Float, default=0)  # 0 = full
    mobile_enabled = db.Column(db.Boolean, default=True)
    desktop_enabled = db.Column(db.Boolean, default=True)
    sort_order = db.Column(db.Integer, default=0)
    playlist_id = db.Column(db.Integer, db.ForeignKey('video_playlists.id'))
    created_at = db.Column(db.DateTime, default=utc_now)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    def __repr__(self):
        return f'<VideoBackground {self.title}>'


class VideoPlaylist(db.Model):
    """Playlists of videos"""
    __tablename__ = 'video_playlists'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    section = db.Column(db.String(50), default='homepage')
    is_active = db.Column(db.Boolean, default=False)
    playback_mode = db.Column(db.String(20), default='sequential')  # sequential, random, repeat_one, repeat_all
    created_at = db.Column(db.DateTime, default=utc_now)
    
    videos = db.relationship('VideoBackground', backref='playlist', lazy='dynamic')
    
    def __repr__(self):
        return f'<VideoPlaylist {self.name}>'


class Customer(db.Model):
    __tablename__ = 'customers'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    mobile = db.Column(db.String(20))
    email = db.Column(db.String(120))
    address = db.Column(db.Text)
    notes = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=utc_now)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    
    def __repr__(self):
        return f'<Customer {self.name}>'


class Reconciliation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    bank_id = db.Column(db.Integer, nullable=False)
    bank_name = db.Column(db.String(100), nullable=False)
    statement = db.Column(db.Numeric(15,2), nullable=False)
    recorded = db.Column(db.Numeric(15,2), nullable=False)
    checked_on = db.Column(db.Date, nullable=False)

class PaymentReminder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    due = db.Column(db.Date, nullable=False)
    completed = db.Column(db.Boolean, nullable=False, default=False)

class EnterpriseInvoice(db.Model):
    __tablename__ = 'enterprise_invoices'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    customer = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(250), nullable=False)
    total = db.Column(db.Numeric(15,2), nullable=False)
    due = db.Column(db.Date, nullable=False)


class NotificationRead(db.Model):
    __tablename__ = 'notification_reads'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    notification_id = db.Column(db.Integer, db.ForeignKey('notifications.id'), primary_key=True)


class EntrySubmission(db.Model):
    __tablename__ = 'entry_submissions'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    token = db.Column(db.String(32), primary_key=True)
