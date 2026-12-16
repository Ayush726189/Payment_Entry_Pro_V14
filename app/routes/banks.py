from app.models import utc_now
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app import db
from app.models import BankAccount, Transaction
from app.utils.helpers import log_audit, recalculate_bank_balance, get_settings, ensure_cash_account
from datetime import datetime
from decimal import Decimal, InvalidOperation
from sqlalchemy import func

banks_bp = Blueprint('banks', __name__, url_prefix='/banks')

@banks_bp.route('/')
@login_required
def index():
    ensure_cash_account(current_user.id)
    banks = BankAccount.query.filter_by(user_id=current_user.id).order_by(BankAccount.is_cash.desc(), BankAccount.bank_name).all()
    settings = get_settings()
    
    # Enrich with transaction counts
    for bank in banks:
        bank.txn_count = Transaction.query.filter_by(user_id=current_user.id,bank_account_id=bank.id).count()
    
    return render_template('banks/index.html', banks=banks, settings=settings)

@banks_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    settings = get_settings()
    
    if request.method == 'POST':
        bank_name = request.form.get('bank_name', '').strip()
        account_holder = request.form.get('account_holder', '').strip()
        account_number = request.form.get('account_number', '').strip()
        ifsc = request.form.get('ifsc_code', '').strip()
        branch = request.form.get('branch_name', '').strip()
        opening_str = request.form.get('opening_balance', '0').strip() or '0'
        
        errors = []
        if not bank_name:
            errors.append('Bank Name is required.')
        if not account_holder:
            errors.append('Account Holder Name is required.')
        if not account_number:
            errors.append('Account Number is required.')
        
        try:
            opening = Decimal(opening_str)
            if not opening.is_finite() or abs(opening) >= 10**13 or opening.as_tuple().exponent < -2:
                raise ValueError()
            if opening < 0:
                errors.append('Opening balance cannot be negative.')
        except:
            errors.append('Invalid opening balance.')
            opening = Decimal('0')
        
        # Check duplicate account number
        existing = BankAccount.query.filter_by(account_number=account_number, user_id=current_user.id).first()
        if existing:
            errors.append('An account with this number already exists.')
        
        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('banks/form.html', settings=settings, form_data=request.form, mode='add')
        
        bank = BankAccount(
            user_id=current_user.id,
            bank_name=bank_name,
            account_holder=account_holder,
            account_number=account_number,
            ifsc_code=ifsc or None,
            branch_name=branch or None,
            opening_balance=opening,
            current_balance=opening,
            is_cash=False,
            is_active=True
        )
        db.session.add(bank)
        db.session.commit()
        
        log_audit('CREATE', 'BankAccount', bank.id, f'Added bank {bank_name}')
        flash(f'Bank account "{bank_name}" added successfully!', 'success')
        return redirect(url_for('banks.index'))
    
    return render_template('banks/form.html', settings=settings, form_data={}, mode='add')

@banks_bp.route('/<int:bank_id>/edit', methods=['GET', 'POST'])
@login_required
def edit(bank_id):
    bank = BankAccount.query.filter_by(id=bank_id, user_id=current_user.id).first_or_404()
    if bank.user_id != current_user.id and not current_user.is_admin():
        flash('Access denied.', 'danger')
        return redirect(url_for('banks.index'))
    settings = get_settings()
    
    if bank.is_cash:
        flash('Cash account cannot be edited this way.', 'warning')
        return redirect(url_for('banks.index'))
    
    if request.method == 'POST':
        bank_name = request.form.get('bank_name', '').strip()
        account_holder = request.form.get('account_holder', '').strip()
        account_number = request.form.get('account_number', '').strip()
        ifsc = request.form.get('ifsc_code', '').strip()
        branch = request.form.get('branch_name', '').strip()
        is_active = request.form.get('is_active') == 'on'
        
        if not bank_name or not account_holder or not account_number:
            flash('Bank Name, Account Holder and Account Number are required.', 'danger')
            return render_template('banks/form.html', settings=settings, form_data=request.form, mode='edit', bank=bank)
        
        # Check duplicate
        existing = BankAccount.query.filter(
            BankAccount.user_id == current_user.id, BankAccount.account_number == account_number,
            BankAccount.id != bank_id
        ).first()
        if existing:
            flash('Another account with this number already exists.', 'danger')
            return render_template('banks/form.html', settings=settings, form_data=request.form, mode='edit', bank=bank)
        
        bank.bank_name = bank_name
        bank.account_holder = account_holder
        bank.account_number = account_number
        bank.ifsc_code = ifsc or None
        bank.branch_name = branch or None
        bank.is_active = is_active
        bank.updated_at = utc_now()
        
        db.session.commit()
        log_audit('UPDATE', 'BankAccount', bank.id, f'Updated bank {bank_name}')
        flash(f'Bank account "{bank_name}" updated successfully!', 'success')
        return redirect(url_for('banks.index'))
    
    form_data = {
        'bank_name': bank.bank_name,
        'account_holder': bank.account_holder,
        'account_number': bank.account_number,
        'ifsc_code': bank.ifsc_code or '',
        'branch_name': bank.branch_name or '',
        'opening_balance': float(bank.opening_balance or 0),
        'is_active': bank.is_active
    }
    return render_template('banks/form.html', settings=settings, form_data=form_data, mode='edit', bank=bank)

@banks_bp.route('/<int:bank_id>/delete', methods=['POST'])
@login_required
def delete(bank_id):
    bank = BankAccount.query.filter_by(id=bank_id, user_id=current_user.id).first_or_404()
    if bank.user_id != current_user.id and not current_user.is_admin():
        flash('Access denied.', 'danger')
        return redirect(url_for('banks.index'))
    
    if bank.is_cash:
        flash('Cash account cannot be deleted.', 'danger')
        return redirect(url_for('banks.index'))
    
    txn_count = Transaction.query.filter_by(user_id=current_user.id,bank_account_id=bank_id).count()
    if txn_count > 0:
        flash(f'Cannot delete bank with {txn_count} transactions. Deactivate it instead.', 'danger')
        return redirect(url_for('banks.index'))
    
    name = bank.bank_name
    db.session.delete(bank)
    db.session.commit()
    
    log_audit('DELETE', 'BankAccount', bank_id, f'Deleted bank {name}')
    flash(f'Bank account "{name}" deleted successfully.', 'success')
    return redirect(url_for('banks.index'))

@banks_bp.route('/<int:bank_id>')
@login_required
def view(bank_id):
    bank = BankAccount.query.filter_by(id=bank_id, user_id=current_user.id).first_or_404()
    if bank.user_id != current_user.id and not current_user.is_admin():
        flash('Access denied.', 'danger')
        return redirect(url_for('banks.index'))
    settings = get_settings()
    
    page = request.args.get('page', 1, type=int)
    transactions = Transaction.query.filter_by(user_id=current_user.id,bank_account_id=bank_id)\
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())\
        .paginate(page=page, per_page=20, error_out=False)
    
    # Stats
    stats = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0),
        func.count(Transaction.id)
    ).filter(Transaction.user_id==current_user.id,Transaction.bank_account_id == bank_id).first()
    
    return render_template(
        'banks/view.html',
        bank=bank,
        transactions=transactions,
        settings=settings,
        total_credit=float(stats[0] or 0),
        total_debit=float(stats[1] or 0),
        txn_count=stats[2] or 0
    )

@banks_bp.route('/cash')
@login_required
def cash_management():
    ensure_cash_account(current_user.id)
    cash = BankAccount.query.filter_by(user_id=current_user.id, is_cash=True).first()
    settings = get_settings()
    
    page = request.args.get('page', 1, type=int)
    transactions = Transaction.query.filter_by(user_id=current_user.id,bank_account_id=cash.id)\
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())\
        .paginate(page=page, per_page=20, error_out=False)
    
    stats = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0),
        func.count(Transaction.id)
    ).filter(Transaction.user_id==current_user.id,Transaction.bank_account_id == cash.id).first()
    
    return render_template(
        'banks/cash.html',
        bank=cash,
        transactions=transactions,
        settings=settings,
        total_credit=float(stats[0] or 0),
        total_debit=float(stats[1] or 0),
        txn_count=stats[2] or 0
    )