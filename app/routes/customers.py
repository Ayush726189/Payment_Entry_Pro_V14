from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import db
from app.models import Customer, Transaction
from app.utils.helpers import get_settings, log_audit
from sqlalchemy import func, or_

customers_bp = Blueprint('customers', __name__, url_prefix='/customers')

@customers_bp.route('/')
@login_required
def index():
    search = request.args.get('search', '').strip()
    query = Customer.query.filter_by(user_id=current_user.id, is_active=True)
    if search:
        query = query.filter(or_(
            Customer.name.ilike(f'%{search}%'),
            Customer.mobile.ilike(f'%{search}%'),
            Customer.email.ilike(f'%{search}%')
        ))
    customers = query.order_by(Customer.name).all()
    
    # Enrich with totals
    for c in customers:
        totals = db.session.query(
            func.coalesce(func.sum(Transaction.credit_amount), 0),
            func.coalesce(func.sum(Transaction.debit_amount), 0),
            func.count(Transaction.id)
        ).filter(
            Transaction.user_id == current_user.id,
            or_(Transaction.customer_id == c.id, db.and_(Transaction.customer_id.is_(None), Transaction.customer_name == c.name))
        ).first()
        c.total_credit = float(totals[0] or 0)
        c.total_debit = float(totals[1] or 0)
        c.txn_count = totals[2] or 0
    
    settings = get_settings()
    return render_template('customers/index.html', customers=customers, settings=settings, search=search)

@customers_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    settings = get_settings()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Customer name is required.', 'danger')
            return render_template('customers/form.html', settings=settings, form_data=request.form, mode='add')
        
        c = Customer(
            user_id=current_user.id,
            name=name,
            mobile=request.form.get('mobile', '').strip() or None,
            email=request.form.get('email', '').strip() or None,
            address=request.form.get('address', '').strip() or None,
            notes=request.form.get('notes', '').strip() or None
        )
        db.session.add(c)
        db.session.commit()
        log_audit('CREATE', 'Customer', c.id, f'Added customer {name}')
        flash(f'Customer "{name}" added!', 'success')
        return redirect(url_for('customers.index'))
    
    return render_template('customers/form.html', settings=settings, form_data={}, mode='add')

@customers_bp.route('/<int:cid>/edit', methods=['GET', 'POST'])
@login_required
def edit(cid):
    c = db.get_or_404(Customer, cid)
    if c.user_id != current_user.id:
        flash('Access denied.', 'danger')
        return redirect(url_for('customers.index'))
    settings = get_settings()
    
    if request.method == 'POST':
        c.name = request.form.get('name', '').strip() or c.name
        c.mobile = request.form.get('mobile', '').strip() or None
        c.email = request.form.get('email', '').strip() or None
        c.address = request.form.get('address', '').strip() or None
        c.notes = request.form.get('notes', '').strip() or None
        db.session.commit()
        log_audit('UPDATE', 'Customer', c.id, f'Updated customer {c.name}')
        flash('Customer updated!', 'success')
        return redirect(url_for('customers.index'))
    
    form_data = {
        'name': c.name, 'mobile': c.mobile or '', 'email': c.email or '',
        'address': c.address or '', 'notes': c.notes or ''
    }
    return render_template('customers/form.html', settings=settings, form_data=form_data, mode='edit', customer=c)

@customers_bp.route('/<int:cid>/delete', methods=['POST'])
@login_required
def delete(cid):
    c = db.get_or_404(Customer, cid)
    if c.user_id != current_user.id:
        flash('Access denied.', 'danger')
        return redirect(url_for('customers.index'))
    name = c.name
    c.is_active = False
    db.session.commit()
    log_audit('DELETE', 'Customer', cid, f'Deleted customer {name}')
    flash(f'Customer "{name}" removed.', 'success')
    return redirect(url_for('customers.index'))

@customers_bp.route('/<int:cid>')
@login_required
def view(cid):
    c = db.get_or_404(Customer, cid)
    if c.user_id != current_user.id:
        flash('Access denied.', 'danger')
        return redirect(url_for('customers.index'))
    settings = get_settings()
    txns = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        or_(Transaction.customer_id == c.id, db.and_(Transaction.customer_id.is_(None), Transaction.customer_name == c.name))
    ).order_by(Transaction.transaction_date.desc()).limit(50).all()
    
    totals = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0)
    ).filter(Transaction.user_id == current_user.id, or_(Transaction.customer_id == c.id, db.and_(Transaction.customer_id.is_(None), Transaction.customer_name == c.name))).first()
    
    return render_template('customers/view.html', customer=c, transactions=txns, settings=settings,
                           total_credit=float(totals[0] or 0), total_debit=float(totals[1] or 0))
