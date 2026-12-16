from flask import Flask, render_template, redirect, url_for, flash, request
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, current_user
from flask_migrate import Migrate
from config import Config
import os

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config['BACKUP_FOLDER'], exist_ok=True)
    os.makedirs(os.path.join(app.root_path, 'static', 'uploads'), exist_ok=True)
    
    if not app.secret_key:
        import secrets
        keyfile = os.path.join(app.instance_path, 'session.key')
        try:
            with open(keyfile, 'x') as f:
                f.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        with open(keyfile) as f:
            app.secret_key = f.read().strip()
    from flask_wtf.csrf import CSRFProtect
    CSRFProtect(app)
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please log in to access this page.'
    login_manager.login_message_category = 'warning'
    
    from app.models import User
    
    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user and user.is_active and not user.is_blocked else None
    
    # Register blueprints
    from app.routes.auth import auth_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.transactions import transactions_bp
    from app.routes.banks import banks_bp
    from app.routes.reports import reports_bp
    from app.routes.settings import settings_bp
    from app.routes.admin import admin_bp
    from app.routes.customers import customers_bp
    
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(banks_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(customers_bp)
    from app.routes.tools import tools_bp
    app.register_blueprint(tools_bp)
    from app.routes.enterprise import bp as enterprise_bp
    app.register_blueprint(enterprise_bp)
    from app.routes.ultimate import bp as ultimate_bp
    app.register_blueprint(ultimate_bp)
    from app.routes.v8 import bp as v8_bp
    app.register_blueprint(v8_bp)
    from app.routes.v9 import bp as v9_bp
    app.register_blueprint(v9_bp)
    from app.routes.v10 import bp as v10_bp
    app.register_blueprint(v10_bp)
    
    # Context processors for global template vars
    @app.context_processor
    def inject_globals():
        from app.utils.helpers import get_website_config, get_particle_settings, get_animation_settings, get_settings
        try:
            cfg = get_website_config()
            particles = get_particle_settings()
            animations = get_animation_settings()
            settings = get_settings() if current_user.is_authenticated else None
            unread = 0
            if current_user.is_authenticated:
                from app.routes.dashboard import unread_query
                unread = unread_query().count()
        except Exception:
            cfg = type('obj', (object,), {
                'website_name': 'Payment Entry Pro', 'primary_color': '#1a365d',
                'secondary_color': '#805ad5', 'accent_color': '#3182ce',
                'logo_path': None, 'favicon_path': None, 'maintenance_mode': False
            })()
            particles = type('obj', (object,), {'enabled': False})()
            animations = type('obj', (object,), {'all_animations': True, 'animation_speed': 1.0})()
            settings = None
            unread = 0
        return dict(
            website=cfg,
            particle_cfg=particles,
            anim_cfg=animations,
            settings=settings,
            unread_notifications=unread
        )
    
    @app.template_filter('display_date')
    def display_date(day, settings):
        formats = {'MM-DD-YYYY':'%m-%d-%Y', 'YYYY-MM-DD':'%Y-%m-%d'}
        return day.strftime(formats.get(getattr(settings,'date_format',None),'%d-%m-%Y')) if day else '—'

    @app.template_filter('money')
    def format_money(value):
        from decimal import Decimal
        x = Decimal(str(value or 0))
        whole, cents = format(abs(x), '.2f').split('.')
        left, right = whole[:-3], whole[-3:]
        while left:
            right = left[-2:] + ',' + right
            left = left[:-2]
        return ('−' if x < 0 else '') + '₹' + right + '.' + cents

    @app.template_global('page_link')
    def page_link(page):
        params = request.args.to_dict()
        params.pop('page', None)
        from urllib.parse import urlencode
        return '?' + urlencode(dict(params, page=page))

    @app.after_request
    def response_headers(response):
        if request.endpoint != 'static':
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Referrer-Policy'] = 'same-origin'
        return response

    # Maintenance mode check
    @app.before_request
    def check_maintenance():
        from app.utils.helpers import get_website_config
        if request.endpoint and request.endpoint.startswith('static'):
            return
        try:
            cfg = get_website_config()
            if cfg.maintenance_mode and (not current_user.is_authenticated or not current_user.is_admin()):
                if request.endpoint not in ('auth.logout', 'admin.login', 'admin.logout', 'auth.login', 'admin.api_video_for_section', 'admin.api_particles'):
                    return render_template('maintenance.html', message=cfg.maintenance_message), 503
        except Exception:
            pass
    
    # Force password change
    @app.before_request
    def force_password_change():
        if current_user.is_authenticated and getattr(current_user, 'must_change_password', False):
            if request.endpoint not in ('auth.change_password', 'auth.logout', 'admin.logout', 'static', 'admin.api_particles', 'admin.api_video_for_section'):
                flash('You must change your password before continuing.', 'warning')
                return redirect(url_for('auth.change_password'))
    
    with app.app_context():
        # Safe schema migration: add missing columns without destroying data
        try:
            from app.utils.migrate import safe_migrate
            safe_migrate()
        except Exception as migrate_err:
            raise RuntimeError('Database migration failed; original data was not reset') from migrate_err

        # For upgrade safety: create new tables, migrate existing data
        db.create_all()
        
        from app.models import User, Settings, WebsiteConfig, ParticleSettings, AnimationSettings, BankAccount, Transaction
        
        # Ensure superadmin exists
        admin = User.query.filter_by(username='admin').first()
        if not admin or (admin.must_change_password and admin.is_superadmin() and admin.check_password('admin')):
            import secrets
            first_password = os.environ.get('INITIAL_ADMIN_PASSWORD') or secrets.token_urlsafe(14)
            if len(first_password) < 12:
                raise RuntimeError('INITIAL_ADMIN_PASSWORD must have at least 12 characters')
            if not admin:
                admin = User(username='admin', email='admin@paymentpro.com',
                             full_name='Super Administrator', role='superadmin', must_change_password=True)
                db.session.add(admin)
            admin.set_password(first_password)
            db.session.commit()
            if not os.environ.get('INITIAL_ADMIN_PASSWORD'):
                print('First sign-in at /admin/login | Username: admin | Temporary password:', first_password, flush=True)
                print('Change it after sign-in. For a new temporary password, run reset_admin.py locally.', flush=True)

        # Migrate existing banks/transactions to admin user if they lack user_id
        try:
            # Check if old schema data needs migration
            for bank in BankAccount.query.filter(BankAccount.user_id.is_(None)).all():
                bank.user_id = admin.id
            for txn in Transaction.query.filter(Transaction.user_id.is_(None)).all():
                txn.user_id = admin.id
            db.session.commit()
        except Exception:
            pass
        
        # Init global configs
        WebsiteConfig.get()
        ParticleSettings.get()
        AnimationSettings.get()
        
        # Ensure admin has settings + cash
        Settings.get_for_user(admin.id)
        from app.utils.helpers import ensure_cash_account
        ensure_cash_account(admin.id)
        
        db.session.commit()
    
    return app
