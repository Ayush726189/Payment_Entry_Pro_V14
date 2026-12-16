from datetime import date, timedelta
from decimal import Decimal
from flask import Blueprint, render_template, jsonify, redirect, url_for, request, abort
from flask_login import login_required, current_user
from sqlalchemy import func, or_
from app import db
from app.utils.helpers import get_dashboard_stats, get_monthly_overview, ensure_cash_account, get_settings
from app.models import (Transaction, BankAccount, PaymentReminder, Notification,
                        NotificationRead, Customer, User)

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.get('/')
def home():
    if current_user.is_authenticated:
        return redirect(url_for('admin.index' if current_user.is_admin() else 'dashboard.index'))
    return render_template('home.html')


def activity(user_id=None):
    """Use one grouped query and fill dates with no activity, including today."""
    days = request.args.get('days', 30, type=int)
    if days not in (7, 30, 90):
        days = 30
    today = date.today()
    start = today - timedelta(days=days-1)
    query = db.session.query(
        Transaction.transaction_date, func.sum(Transaction.credit_amount),
        func.sum(Transaction.debit_amount), func.count(Transaction.id)
    ).filter(Transaction.transaction_date.between(start, today))
    if user_id is not None:
        query = query.filter(Transaction.user_id == user_id)
    by_date = {d: (c or 0, b or 0, n) for d, c, b, n in query.group_by(Transaction.transaction_date)}
    labels, incoming, outgoing, counts = [], [], [], []
    for i in range(days):
        day = start + timedelta(days=i)
        c, b, n = by_date.get(day, (0, 0, 0))
        labels.append(day.strftime('%d %b'))
        incoming.append(c)
        outgoing.append(b)
        counts.append(n)
    return dict(days=days, start=start, today=today, incoming=sum(incoming,Decimal(0)),
                outgoing=sum(outgoing,Decimal(0)), count=sum(counts),
                chart=dict(labels=labels, credit=list(map(float,incoming)),
                           debit=list(map(float,outgoing)), counts=counts))


@dashboard_bp.get('/dashboard')
@login_required
def index():
    uid = current_user.id
    ensure_cash_account(uid)
    recent = Transaction.query.filter_by(user_id=uid).order_by(
        Transaction.transaction_date.desc(), Transaction.id.desc()).limit(6).all()
    banks = BankAccount.query.filter_by(user_id=uid, is_active=True).order_by(
        BankAccount.is_cash, BankAccount.bank_name).all()
    reminders = PaymentReminder.query.filter_by(user_id=uid, completed=False).order_by(
        PaymentReminder.due).limit(4).all()
    return render_template('dashboard/index.html', recent=recent, banks=banks,
                           balance=sum(b.current_balance or 0 for b in banks),
                           reminders=reminders, flow=activity(uid))


@dashboard_bp.get('/api/dashboard-stats')
@login_required
def api_stats():
    return jsonify(stats=get_dashboard_stats(current_user.id),
                   monthly=get_monthly_overview(current_user.id))


def inbox():
    uid = current_user.id
    # Older versions recorded registration events as global announcements.
    return Notification.query.filter(or_(
        Notification.user_id == uid,
        db.and_(Notification.user_id.is_(None),
                ~Notification.title.startswith('New User Registered:'))
    ))


def unread_query():
    seen = db.session.query(NotificationRead.notification_id).filter_by(user_id=current_user.id)
    return inbox().filter(Notification.is_read.is_(False), ~Notification.id.in_(seen))


@dashboard_bp.route('/inbox', methods=['GET','POST'])
@login_required
def notifications():
    uid = current_user.id
    if request.method == 'POST':
        through = request.form.get('through', type=int)
        if through is None:
            abort(400)
        for n in unread_query().filter(Notification.id <= through).all():
            db.session.add(NotificationRead(user_id=uid, notification_id=n.id))
        try:
            db.session.commit()
        except db.exc.IntegrityError:
            db.session.rollback()
        return redirect(url_for('dashboard.notifications'))
    rows = inbox().order_by(Notification.id.desc()).paginate(per_page=25, error_out=False)
    ids = {n.id for n in unread_query().filter(Notification.id.in_([n.id for n in rows.items]))}
    return render_template('inbox.html', pagination=rows, unread_ids=ids)


@dashboard_bp.post('/preferences/theme')
@login_required
def theme():
    value = request.form.get('theme')
    if value not in ('dark', 'light'):
        abort(400)
    get_settings().theme = value
    db.session.commit()
    return jsonify(theme=value)


@dashboard_bp.get('/api/find')
@login_required
def find():
    term = request.args.get('q','').strip()[:80]
    if len(term) < 2:
        return jsonify([])
    pattern = '%' + term + '%'
    results = []
    def add(title, kind, endpoint, **kwargs):
        results.append(dict(title=title, kind=kind, url=url_for(endpoint, **kwargs)))
    if request.args.get('area') == 'admin' and current_user.is_admin():
        rows = User.query.filter(User.role != 'superadmin', or_(User.username.ilike(pattern),
            User.full_name.ilike(pattern), User.email.ilike(pattern))).limit(6)
        for u in rows:
            add(u.username,'User','admin.user_detail',user_id=u.id)
    else:
        uid = current_user.id
        for c in Customer.query.filter_by(user_id=uid,is_active=True).filter(
                Customer.name.ilike(pattern)).limit(4):
            add(c.name,'Customer','customers.view',cid=c.id)
        for b in BankAccount.query.filter_by(user_id=uid).filter(BankAccount.bank_name.ilike(pattern)).limit(4):
            add(b.bank_name + ' ' + b.masked_account_number(),'Account','banks.view',bank_id=b.id)
        from app.routes.transactions import search_clause
        for t in Transaction.query.filter_by(user_id=uid).filter(search_clause(term)).order_by(Transaction.id.desc()).limit(6):
            add((t.customer_name or t.payment_mode)+' · '+t.transaction_id,'Entry','transactions.view',txn_id=t.id)
    return jsonify(results)
