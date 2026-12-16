from app.models import utc_now
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app
from flask_login import login_required, current_user
from functools import wraps
from app import db
from app.models import (
    User, Transaction, BankAccount, WebsiteConfig, ParticleSettings,
    AnimationSettings, Notification, AuditLog, LoginHistory, Settings,
    VideoBackground, VideoPlaylist
)
from flask_login import login_user, logout_user
from werkzeug.utils import secure_filename
import uuid
from app.utils.helpers import (
    get_admin_stats, log_audit, create_notification, get_website_config,
    get_particle_settings, get_animation_settings, create_backup, restore_backup
)
from datetime import datetime
from sqlalchemy import or_, func
from werkzeug.utils import secure_filename
import os
import re
from PIL import Image, ImageOps

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('admin.login'))
        if not current_user.is_admin():
            flash('Admin access required.', 'danger')
            return redirect(url_for('dashboard.index'))
        return f(*args, **kwargs)
    return decorated


@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Separate admin login page"""
    if current_user.is_authenticated and current_user.is_admin():
        return redirect(url_for('admin.index'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        user = User.query.filter(
            ((User.username == username) | (User.email == username)),
            User.role.in_(['admin', 'superadmin'])
        ).first()
        
        if user and user.check_password(password) and user.is_active and not user.is_blocked:
            login_user(user, remember=False)
            user.last_login = utc_now()
            user.last_ip = request.remote_addr
            db.session.commit()
            log_audit('ADMIN_LOGIN', details=f'Admin {user.username} logged in')
            
            if user.must_change_password:
                flash('Please change your password.', 'warning')
                return redirect(url_for('auth.change_password'))
            
            flash(f'Welcome, {user.username}!', 'success')
            return redirect(url_for('admin.index'))
        
        flash('Invalid admin credentials.', 'danger')
    
    return render_template('admin/login.html')

@admin_bp.route('/logout')
@login_required
def logout():
    if current_user.is_authenticated:
        log_audit('ADMIN_LOGOUT', details=f'Admin {current_user.username} logged out')
    logout_user()
    flash('Logged out from Admin Panel.', 'info')
    return redirect(url_for('admin.login'))


@admin_bp.route('/')
@admin_bp.route('/dashboard')
@admin_required
def index():
    stats = get_admin_stats()
    from app.routes.dashboard import activity
    folder = current_app.config['BACKUP_FOLDER']
    latest = max((os.path.getmtime(os.path.join(folder, b)) for b in os.listdir(folder)
                  if b.endswith('.db')), default=None)
    return render_template('admin/index.html', stats=stats, flow=activity(),
                           latest=datetime.fromtimestamp(latest) if latest else None)

# ─── User Management ───
@admin_bp.route('/users')
@admin_required
def users():
    search = request.args.get('search', '').strip()
    status = request.args.get('status', '')
    page = request.args.get('page', 1, type=int)
    
    query = User.query.filter(User.role != 'superadmin')
    if search:
        query = query.filter(or_(
            User.username.ilike(f'%{search}%'),
            User.email.ilike(f'%{search}%'),
            User.full_name.ilike(f'%{search}%')
        ))
    if status == 'active':
        query = query.filter(User.is_active == True, User.is_blocked == False)
    elif status == 'blocked':
        query = query.filter(User.is_blocked == True)
    elif status == 'inactive':
        query = query.filter(User.is_active == False)
    
    pagination = query.order_by(User.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template('admin/users.html', users=pagination.items, pagination=pagination,
                           search=search, status=status)

@admin_bp.route('/users/<int:user_id>')
@admin_required
def user_detail(user_id):
    user = db.get_or_404(User, user_id)
    if user.is_superadmin():
        flash('Cannot view superadmin.', 'danger')
        return redirect(url_for('admin.users'))
    
    banks = BankAccount.query.filter_by(user_id=user.id).all()
    txns = Transaction.query.filter_by(user_id=user.id).order_by(Transaction.created_at.desc()).limit(20).all()
    total_credit = db.session.query(func.coalesce(func.sum(Transaction.credit_amount), 0)).filter_by(user_id=user.id).scalar()
    total_debit = db.session.query(func.coalesce(func.sum(Transaction.debit_amount), 0)).filter_by(user_id=user.id).scalar()
    
    return render_template('admin/user_detail.html', user=user, banks=banks, transactions=txns,
                           total_credit=float(total_credit or 0), total_debit=float(total_debit or 0))

@admin_bp.route('/users/<int:user_id>/toggle-active', methods=['POST'])
@admin_required
def toggle_active(user_id):
    user = db.get_or_404(User, user_id)
    if user.is_superadmin() or user.id == current_user.id or (user.is_admin() and not current_user.is_superadmin()):
        flash('Cannot modify this user.', 'danger')
        return redirect(url_for('admin.users'))
    user.is_active = not user.is_active
    db.session.commit()
    log_audit('TOGGLE_ACTIVE', 'User', user.id, f'{"Activated" if user.is_active else "Deactivated"} {user.username}')
    flash(f'User {user.username} {"activated" if user.is_active else "deactivated"}.', 'success')
    return redirect(url_for('admin.users'))

@admin_bp.route('/users/<int:user_id>/toggle-block', methods=['POST'])
@admin_required
def toggle_block(user_id):
    user = db.get_or_404(User, user_id)
    if user.is_superadmin() or user.id == current_user.id or (user.is_admin() and not current_user.is_superadmin()):
        flash('Cannot modify this user.', 'danger')
        return redirect(url_for('admin.users'))
    user.is_blocked = not user.is_blocked
    db.session.commit()
    log_audit('TOGGLE_BLOCK', 'User', user.id, f'{"Blocked" if user.is_blocked else "Unblocked"} {user.username}')
    flash(f'User {user.username} {"blocked" if user.is_blocked else "unblocked"}.', 'success')
    return redirect(url_for('admin.users'))

@admin_bp.route('/users/<int:user_id>/reset-password', methods=['POST'])
@admin_required
def reset_password(user_id):
    user = db.get_or_404(User, user_id)
    if user.is_superadmin() or (user.is_admin() and not current_user.is_superadmin()):
        flash('Cannot reset administrator password this way.', 'danger')
        return redirect(url_for('admin.users'))
    new_pass = request.form.get('new_password', '')
    if len(new_pass) < 12:
        flash('Use at least 12 characters.', 'danger')
        return redirect(url_for('admin.user_detail', user_id=user_id))
    user.set_password(new_pass)
    user.must_change_password = True
    db.session.commit()
    log_audit('RESET_PASSWORD', 'User', user.id, f'Reset password for {user.username}')
    flash(f'Password reset for {user.username}.', 'success')
    return redirect(url_for('admin.user_detail', user_id=user_id))

@admin_bp.route('/users/<int:user_id>/delete', methods=['POST'])
@admin_required
def delete_user(user_id):
    user = db.get_or_404(User, user_id)
    if user.is_superadmin() or user.id == current_user.id or (user.is_admin() and not current_user.is_superadmin()):
        flash('Cannot delete this user.', 'danger')
        return redirect(url_for('admin.users'))
    username = user.username
    user.is_active = False
    user.is_blocked = True
    db.session.commit()
    log_audit('ARCHIVE', 'User', user_id, f'Archived user {username}; financial records retained')
    flash('Account archived; financial records retained.', 'success')
    return redirect(url_for('admin.users'))

# ─── Website Customization ───
@admin_bp.route('/customization', methods=['GET', 'POST'])
@admin_bp.route('/appearance', methods=['GET', 'POST'])
@admin_bp.route('/settings', methods=['GET', 'POST'])
@admin_required
def customization():
    cfg = get_website_config()
    if request.method == 'POST':
        # Validate and normalize uploaded branding images before saving settings.
        assets = {}
        try:
            for field in ('logo_path', 'login_logo_path', 'favicon_path', 'background_image'):
                upload = request.files.get(field)
                if upload and upload.filename:
                    upload.stream.seek(0, 2)
                    if upload.stream.tell() > 5 * 1024 * 1024:
                        raise ValueError('Image must be under 5 MB.')
                    upload.stream.seek(0)
                    with Image.open(upload.stream) as im:
                        if im.format not in ('PNG', 'JPEG', 'WEBP') or im.width * im.height > 12000000:
                            raise ValueError('Use PNG, JPEG or WebP under 12 megapixels.')
                        im = ImageOps.exif_transpose(im).convert('RGBA')
                        im.thumbnail((1920, 1080) if field == 'background_image' else (512, 512))
                        rel = 'uploads/branding/' + uuid.uuid4().hex + '.png'
                        target = os.path.join(current_app.static_folder, rel)
                        os.makedirs(os.path.dirname(target), exist_ok=True)
                        im.save(target, 'PNG')
                        assets[field] = rel
            for field in ('primary_color', 'secondary_color', 'accent_color', 'background_color'):
                if not re.fullmatch(r'#[0-9a-fA-F]{6}', request.form.get(field, '')):
                    raise ValueError('Invalid color.')
        except (ValueError, OSError, Image.DecompressionBombError) as exc:
            flash('Invalid branding settings: ' + str(exc), 'danger')
            return redirect(url_for('admin.customization'))
        for field in ('logo_path', 'login_logo_path', 'favicon_path', 'background_image'):
            if field in assets:
                setattr(cfg, field, assets[field])
            elif request.form.get('remove_' + field):
                setattr(cfg, field, None)
        cfg.gradient_enabled = request.form.get('gradient_enabled') == 'on'
        cfg.background_opacity = min(1, max(0, request.form.get('background_opacity', 0.4, type=float)))
        cfg.background_blur = min(30, max(0, request.form.get('background_blur', 0, type=int)))
        cfg.website_name = request.form.get('website_name', cfg.website_name)
        cfg.website_title = request.form.get('website_title', cfg.website_title)
        cfg.website_description = request.form.get('website_description', '')
        cfg.footer_text = request.form.get('footer_text', '')
        cfg.copyright_text = request.form.get('copyright_text', '')
        cfg.primary_color = request.form.get('primary_color', '#1a365d')
        cfg.secondary_color = request.form.get('secondary_color', '#805ad5')
        cfg.accent_color = request.form.get('accent_color', '#3182ce')
        cfg.background_color = request.form.get('background_color', '#0f172a')
        cfg.font_family = request.form.get('font_family') if request.form.get('font_family') in ('DM Sans','Inter','Poppins','Roboto') else 'Inter'
        cfg.maintenance_mode = request.form.get('maintenance_mode') == 'on'
        cfg.maintenance_message = request.form.get('maintenance_message', '')
        cfg.allow_registration = request.form.get('allow_registration') == 'on'
        cfg.updated_at = utc_now()
        db.session.commit()
        log_audit('UPDATE', 'WebsiteConfig', cfg.id, 'Website customization updated')
        flash('Website settings updated successfully!', 'success')
        return redirect(url_for('admin.customization'))
    return render_template('admin/customization.html', cfg=cfg)

# ─── Particle Settings ───
@admin_bp.route('/particles', methods=['GET', 'POST'])
@admin_required
def particles():
    ps = get_particle_settings()
    if request.method == 'POST':
        ps.enabled = request.form.get('enabled') == 'on'
        ps.falling_enabled = request.form.get('falling_enabled') == 'on'
        ps.connecting_lines = request.form.get('connecting_lines') == 'on'
        ps.mouse_interaction = request.form.get('mouse_interaction') == 'on'
        ps.particle_color = request.form.get('particle_color', '#63b3ed')
        ps.particle_color2 = request.form.get('particle_color2', '#805ad5')
        ps.line_color = request.form.get('line_color', '#3182ce')
        ps.speed = float(request.form.get('speed', 1.0))
        ps.density = int(request.form.get('density', 60))
        ps.size_min = float(request.form.get('size_min', 1.0))
        ps.size_max = float(request.form.get('size_max', 3.5))
        ps.opacity = float(request.form.get('opacity', 0.6))
        ps.direction = request.form.get('direction', 'down')
        ps.updated_at = utc_now()
        db.session.commit()
        log_audit('UPDATE', 'ParticleSettings', ps.id, 'Particle settings updated')
        flash('Particle settings saved! Changes apply immediately.', 'success')
        return redirect(url_for('admin.particles'))
    return render_template('admin/particles.html', ps=ps)

@admin_bp.route('/api/particles')
def api_particles():
    """Public API for particle config (used by frontend)"""
    ps = get_particle_settings()
    return jsonify(ps.to_dict())

# ─── Animation Settings ───
@admin_bp.route('/animations', methods=['GET', 'POST'])
@admin_required
def animations():
    anim = get_animation_settings()
    if request.method == 'POST':
        anim.all_animations = request.form.get('all_animations') == 'on'
        anim.page_transitions = request.form.get('page_transitions') == 'on'
        anim.card_animations = request.form.get('card_animations') == 'on'
        anim.button_animations = request.form.get('button_animations') == 'on'
        anim.sidebar_animations = request.form.get('sidebar_animations') == 'on'
        anim.background_animations = request.form.get('background_animations') == 'on'
        anim.login_animations = request.form.get('login_animations') == 'on'
        anim.dashboard_animations = request.form.get('dashboard_animations') == 'on'
        anim.loading_animations = request.form.get('loading_animations') == 'on'
        anim.animation_speed = float(request.form.get('animation_speed', 1.0))
        anim.updated_at = utc_now()
        db.session.commit()
        log_audit('UPDATE', 'AnimationSettings', anim.id, 'Animation settings updated')
        flash('Animation settings saved!', 'success')
        return redirect(url_for('admin.animations'))
    return render_template('admin/animations.html', anim=anim)

@admin_bp.route('/api/animations')
def api_animations():
    anim = get_animation_settings()
    return jsonify(anim.to_dict())

# ─── Platform Transactions ───
@admin_bp.route('/transactions')
@admin_required
def transactions():
    search = request.args.get('search', '').strip()
    user_id = request.args.get('user_id', type=int)
    page = request.args.get('page', 1, type=int)
    
    query = Transaction.query
    if search:
        query = query.filter(or_(
            Transaction.transaction_id.ilike(f'%{search}%'),
            Transaction.utr_number.ilike(f'%{search}%'),
            Transaction.customer_name.ilike(f'%{search}%'),
            Transaction.cheque_number.ilike(f'%{search}%'),
            Transaction.transaction_reference.ilike(f'%{search}%'),
            Transaction.description.ilike(f'%{search}%')
        ))
    if user_id:
        query = query.filter(Transaction.user_id == user_id)
    
    if request.args.get('export') == 'excel':
        from app.routes.reports import export_excel
        from app.utils.helpers import get_settings
        log_audit('EXPORT', 'Transaction', details='Platform Excel export')
        return export_excel(query.order_by(Transaction.created_at.desc()).all(), get_settings(), platform=True)
    pagination = query.order_by(Transaction.created_at.desc()).paginate(page=page, per_page=25, error_out=False)
    users_list = User.query.filter(User.role != 'superadmin').order_by(User.username).all()
    return render_template('admin/transactions.html', transactions=pagination.items,
                           pagination=pagination, users=users_list, search=search, user_id=user_id)

# ─── Notifications / Announcements ───
@admin_bp.route('/notifications', methods=['GET', 'POST'])
@admin_required
def notifications():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        message = request.form.get('message', '').strip()
        target = request.form.get('target', 'all')
        ntype = request.form.get('type', 'announcement')
        
        if not title:
            flash('Title is required.', 'danger')
            return redirect(url_for('admin.notifications'))
        
        if target == 'all':
            create_notification(title, message, user_id=None, type=ntype, created_by=current_user.id)
            flash('Announcement sent to all users!', 'success')
        else:
            uid = request.form.get('user_id', type=int)
            if uid:
                create_notification(title, message, user_id=uid, type=ntype, created_by=current_user.id)
                flash('Notification sent!', 'success')
        
        log_audit('CREATE', 'Notification', details=f'Sent: {title}')
        return redirect(url_for('admin.notifications'))
    
    notifs = Notification.query.order_by(Notification.created_at.desc()).limit(50).all()
    users_list = User.query.filter(User.role != 'superadmin').order_by(User.username).all()
    return render_template('admin/notifications.html', notifications=notifs, users=users_list)

# ─── Activity Logs ───
@admin_bp.route('/logs')
@admin_required
def logs():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '').strip()[:100]
    query = AuditLog.query
    if search:
        query = query.outerjoin(User, User.id == AuditLog.user_id).filter(or_(
            User.username.icontains(search,autoescape=True),
            AuditLog.action.icontains(search,autoescape=True),
            AuditLog.details.icontains(search,autoescape=True)))
    pagination = query.order_by(AuditLog.created_at.desc()).paginate(page=page, per_page=50, error_out=False)
    return render_template('admin/logs.html', logs=pagination.items, pagination=pagination)

# ─── Backup ───
@admin_bp.route('/backup')
@admin_required
def backup():
    backup_dir = current_app.config['BACKUP_FOLDER']
    backups = []
    if os.path.exists(backup_dir):
        for f in sorted(os.listdir(backup_dir), reverse=True):
            if f.endswith('.db'):
                path = os.path.join(backup_dir, f)
                backups.append({
                    'name': f,
                    'size': os.path.getsize(path),
                    'date': datetime.fromtimestamp(os.path.getmtime(path))
                })
    return render_template('admin/backup.html', backups=backups)

@admin_bp.route('/backup/create', methods=['POST'])
@admin_required
def backup_create():
    try:
        path, name = create_backup()
        log_audit('BACKUP', details=f'Created {name}')
        flash(f'Backup created: {name}', 'success')
    except Exception as e:
        flash(f'Backup failed: {e}', 'danger')
    return redirect(url_for('admin.backup'))

@admin_bp.route('/backup/restore/<filename>', methods=['POST'])
@admin_required
def backup_restore(filename):
    try:
        restore_backup(filename)
        log_audit('RESTORE', details=f'Restored {filename}')
        flash(f'Restored from {filename}. Restart recommended.', 'success')
    except Exception as e:
        flash(f'Restore failed: {e}', 'danger')
    return redirect(url_for('admin.backup'))


# ─── Video Background Management ───
ALLOWED_VIDEO_EXT = {'mp4', 'webm', 'ogg', 'mov'}
MAX_VIDEO_SIZE = 100 * 1024 * 1024  # 100MB

def allowed_video(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_VIDEO_EXT

@admin_bp.route('/videos')
@admin_bp.route('/media')
@admin_required
def videos():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '').strip()
    section = request.args.get('section', '')
    status = request.args.get('status', '')
    
    query = VideoBackground.query
    if search:
        query = query.filter(VideoBackground.title.ilike(f'%{search}%'))
    if section:
        query = query.filter(VideoBackground.section == section)
    if status == 'published':
        query = query.filter(VideoBackground.is_published == True)
    elif status == 'draft':
        query = query.filter(VideoBackground.is_published == False)
    
    pagination = query.order_by(VideoBackground.created_at.desc()).paginate(page=page, per_page=12, error_out=False)
    return render_template('admin/videos.html', videos=pagination.items, pagination=pagination,
                           search=search, section=section, status=status)

@admin_bp.route('/videos/upload', methods=['GET', 'POST'])
@admin_required
def video_upload():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        section = request.form.get('section', 'homepage')
        file = request.files.get('video_file')
        
        if not title:
            flash('Title is required.', 'danger')
            return redirect(url_for('admin.video_upload'))
        
        if not file or not file.filename:
            flash('Please select a video file.', 'danger')
            return redirect(url_for('admin.video_upload'))
        
        if not allowed_video(file.filename):
            flash('Only MP4, WebM, OGG, MOV videos allowed.', 'danger')
            return redirect(url_for('admin.video_upload'))
        
        # Save file
        ext = file.filename.rsplit('.', 1)[1].lower()
        unique_name = f'{uuid.uuid4().hex}.{ext}'
        upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'videos')
        os.makedirs(upload_dir, exist_ok=True)
        filepath = os.path.join(upload_dir, unique_name)
        file.save(filepath)
        file_size = os.path.getsize(filepath)
        
        if file_size > MAX_VIDEO_SIZE:
            os.remove(filepath)
            flash('Video file too large (max 100MB).', 'danger')
            return redirect(url_for('admin.video_upload'))
        
        video = VideoBackground(
            title=title,
            description=description or None,
            filename=unique_name,
            original_filename=secure_filename(file.filename),
            file_size=file_size,
            mime_type=f'video/{ext}' if ext != 'mov' else 'video/quicktime',
            section=section,
            loop_enabled=request.form.get('loop_enabled') == 'on',
            autoplay=request.form.get('autoplay') == 'on',
            muted=request.form.get('muted') == 'on',
            opacity=float(request.form.get('opacity', 0.4)),
            blur=int(request.form.get('blur', 0)),
            overlay_color=request.form.get('overlay_color', '#000000'),
            overlay_opacity=float(request.form.get('overlay_opacity', 0.5)),
            is_published=request.form.get('publish') == 'on'
        )
        db.session.add(video)
        db.session.commit()
        log_audit('CREATE', 'VideoBackground', video.id, f'Uploaded video: {title}')
        flash(f'Video "{title}" uploaded successfully!', 'success')
        return redirect(url_for('admin.videos'))
    
    return render_template('admin/video_upload.html')

@admin_bp.route('/videos/<int:video_id>/edit', methods=['GET', 'POST'])
@admin_required
def video_edit(video_id):
    video = db.get_or_404(VideoBackground, video_id)
    
    if request.method == 'POST':
        video.title = request.form.get('title', video.title).strip()
        video.description = request.form.get('description', '').strip() or None
        video.section = request.form.get('section', video.section)
        video.loop_enabled = request.form.get('loop_enabled') == 'on'
        video.autoplay = request.form.get('autoplay') == 'on'
        video.muted = request.form.get('muted') == 'on'
        video.show_controls = request.form.get('show_controls') == 'on'
        video.opacity = float(request.form.get('opacity', 0.4))
        video.blur = int(request.form.get('blur', 0))
        video.overlay_color = request.form.get('overlay_color', '#000000')
        video.overlay_opacity = float(request.form.get('overlay_opacity', 0.5))
        video.playback_speed = float(request.form.get('playback_speed', 1.0))
        video.mobile_enabled = request.form.get('mobile_enabled') == 'on'
        video.desktop_enabled = request.form.get('desktop_enabled') == 'on'
        video.is_published = request.form.get('is_published') == 'on'
        video.sort_order = request.form.get('sort_order',0,type=int)
        video.playlist_id = request.form.get('playlist_id',type=int)
        if video.playlist_id:
            playlist = db.get_or_404(VideoPlaylist,video.playlist_id)
            video.section = playlist.section
        video.updated_at = utc_now()
        db.session.commit()
        log_audit('UPDATE', 'VideoBackground', video.id, f'Updated video: {video.title}')
        flash('Video settings updated!', 'success')
        return redirect(url_for('admin.videos'))
    
    return render_template('admin/video_edit.html', video=video, lists=VideoPlaylist.query.order_by(VideoPlaylist.name).all())

@admin_bp.route('/videos/<int:video_id>/delete', methods=['POST'])
@admin_required
def video_delete(video_id):
    video = db.get_or_404(VideoBackground, video_id)
    # Delete file
    filepath = os.path.join(current_app.root_path, 'static', 'uploads', 'videos', video.filename)
    if os.path.exists(filepath):
        os.remove(filepath)
    title = video.title
    db.session.delete(video)
    db.session.commit()
    log_audit('DELETE', 'VideoBackground', video_id, f'Deleted video: {title}')
    flash(f'Video "{title}" deleted.', 'success')
    return redirect(url_for('admin.videos'))

@admin_bp.route('/videos/<int:video_id>/toggle-publish', methods=['POST'])
@admin_required
def video_toggle_publish(video_id):
    video = db.get_or_404(VideoBackground, video_id)
    video.is_published = not video.is_published
    db.session.commit()
    status = 'published' if video.is_published else 'unpublished'
    flash(f'Video {status}.', 'success')
    return redirect(url_for('admin.videos'))

@admin_bp.route('/playlists')
@admin_required
def playlists():
    playlists_list = VideoPlaylist.query.order_by(VideoPlaylist.created_at.desc()).all()
    return render_template('admin/playlists.html', playlists=playlists_list)

@admin_bp.route('/playlists/create', methods=['POST'])
@admin_required
def playlist_create():
    name = request.form.get('name', '').strip()
    section = request.form.get('section', 'homepage')
    if not name:
        flash('Playlist name required.', 'danger')
        return redirect(url_for('admin.playlists'))
    pl = VideoPlaylist(name=name, section=section, playback_mode=request.form.get('playback_mode', 'sequential'))
    db.session.add(pl)
    db.session.commit()
    flash(f'Playlist "{name}" created.', 'success')
    return redirect(url_for('admin.playlists'))

@admin_bp.post('/playlists/<int:pid>/toggle')
@admin_required
def toggle_playlist(pid):
    playlist = db.get_or_404(VideoPlaylist, pid)
    active = playlist.is_active
    VideoPlaylist.query.filter_by(section=playlist.section).update({'is_active':False})
    playlist.is_active = not active
    db.session.commit()
    log_audit('PLAYLIST','VideoPlaylist',pid,'Updated playlist status')
    return redirect(url_for('admin.playlists'))


def video_config(video):
    return dict(url=url_for('static', filename='uploads/videos/'+video.filename),
                loop=video.loop_enabled, autoplay=video.autoplay, muted=video.muted,
                controls=video.show_controls, opacity=video.opacity, blur=video.blur,
                overlay_color=video.overlay_color,overlay_opacity=video.overlay_opacity,
                playback_speed=video.playback_speed, mobile_enabled=video.mobile_enabled,
                desktop_enabled=video.desktop_enabled)


@admin_bp.get('/api/video-for-section/<section>')
def api_video_for_section(section):
    for target in dict.fromkeys([section,'global']):
        playlist = VideoPlaylist.query.filter_by(section=target,is_active=True).first()
        if playlist:
            videos = playlist.videos.filter_by(is_published=True).order_by(
                VideoBackground.sort_order,VideoBackground.id).all()
            if videos:
                items = [video_config(v) for v in videos]
                return jsonify(enabled=True,items=items,mode=playlist.playback_mode,**items[0])
        video = VideoBackground.query.filter_by(section=target,is_published=True,
                playlist_id=None).order_by(VideoBackground.sort_order,VideoBackground.id).first()
        if video:
            return jsonify(enabled=True,**video_config(video))
    return jsonify(enabled=False)
