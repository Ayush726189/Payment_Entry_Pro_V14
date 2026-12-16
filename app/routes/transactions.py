from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app, abort
from flask_login import login_required, current_user
from sqlalchemy import or_, func
from sqlalchemy.exc import IntegrityError
from app import db
from app.models import Transaction, BankAccount, Customer, EntrySubmission
from app.utils.helpers import (log_audit, update_running_balances, get_settings,
                               ensure_cash_account, create_notification)

transactions_bp = Blueprint('transactions', __name__, url_prefix='/transactions')
MODES = ('UPI', 'Paytm', 'Cash', 'Cheque')


def search_clause(search):
    fields = (Transaction.transaction_id, Transaction.utr_number,
              Transaction.cheque_number, Transaction.description, Transaction.customer_name,
              Transaction.transaction_reference, Transaction.notes)
    return or_(*(field.icontains(search, autoescape=True) for field in fields))


def filtered_transactions():
    query = Transaction.query.filter_by(user_id=current_user.id)
    f = {k: request.args.get(k, '').strip() for k in
         ('search', 'payment_mode', 'type', 'date_from', 'date_to')}
    f['bank_id'] = request.args.get('bank_id', type=int)
    if f['search']:
        query = query.filter(search_clause(f['search']))
    if f['bank_id']:
        query = query.filter_by(bank_account_id=f['bank_id'])
    if f['payment_mode']:
        query = query.filter_by(payment_mode=f['payment_mode'])
    if f['type'] == 'credit':
        query = query.filter(Transaction.credit_amount > 0)
    elif f['type'] == 'debit':
        query = query.filter(Transaction.debit_amount > 0)
    try:
        if f['date_from']:
            query = query.filter(Transaction.transaction_date >= date.fromisoformat(f['date_from']))
        if f['date_to']:
            query = query.filter(Transaction.transaction_date <= date.fromisoformat(f['date_to']))
    except ValueError:
        abort(400, 'Use a valid date range.')
    return query, f


@transactions_bp.get('/')
@login_required
def history():
    query, filters = filtered_transactions()
    totals = query.with_entities(func.sum(Transaction.credit_amount),
                                 func.sum(Transaction.debit_amount)).one()
    pagination = query.order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).paginate(
        per_page=20, error_out=False)
    banks = BankAccount.query.filter_by(user_id=current_user.id).order_by(BankAccount.bank_name).all()
    return render_template('transactions/history.html', transactions=pagination.items, pagination=pagination,
                           banks=banks, totals=totals, filters=filters, modes=MODES)


def parse_entry(form, banks, customers):
    try:
        day = date.fromisoformat(form.get('transaction_date', ''))
    except ValueError:
        raise ValueError('Select a valid transaction date.')
    mode = form.get('payment_mode')
    if mode not in MODES:
        raise ValueError('Choose a payment mode.')
    if mode == 'Cash':
        bank = next((b for b in banks if b.is_cash), None)
    else:
        bank = next((b for b in banks if b.id == form.get('bank_account_id', type=int) and not b.is_cash), None)
    if not bank:
        raise ValueError('Choose an active bank account for this payment.')
    try:
        credit, debit = (Decimal(form.get(k, '').strip() or '0') for k in ('credit_amount','debit_amount'))
        if 'amount' in form:
            if form.get('direction') not in ('credit','debit'):
                raise ValueError('Select credit or debit.')
            amount = Decimal(form.get('amount', ''))
            credit, debit = (amount, Decimal(0)) if form['direction']=='credit' else (Decimal(0), amount)
        if any(not x.is_finite() or x < 0 or x >= 10**13 or x.as_tuple().exponent < -2 for x in (credit,debit)):
            raise InvalidOperation()
    except InvalidOperation:
        raise ValueError('Enter a positive amount with up to two decimal places.')
    if bool(credit) == bool(debit):
        raise ValueError('Enter one amount, either credit or debit.')
    def field(k, limit):
        value = form.get(k, '').strip()
        if len(value) > limit:
            raise ValueError(f'{k.replace("_"," ").title()} must be {limit} characters or fewer.')
        return value or None
    cheque = field('cheque_number', 50) if mode == 'Cheque' else None
    if mode == 'Cheque' and not cheque:
        raise ValueError('Enter the cheque number.')
    customer = None
    if form.get('customer_id'):
        customer = next((c for c in customers if c.id == form.get('customer_id', type=int)), None)
        if not customer:
            raise ValueError('Select a valid customer.')
    return dict(transaction_date=day, bank_account_id=bank.id, payment_mode=mode,
                utr_number=field('utr_number',50) if mode != 'Cash' else None,
                cheque_number=cheque, credit_amount=credit, debit_amount=debit,
                description=field('description', 2000), notes=field('notes', 2000),
                customer_id=customer.id if customer else None,
                customer_name=customer.name if customer else field('customer_name',100),
                transaction_reference=field('transaction_reference',100))


def entry(txn=None):
    uid = current_user.id
    ensure_cash_account(uid)
    banks = BankAccount.query.filter_by(user_id=uid, is_active=True).order_by(BankAccount.bank_name).all()
    customers = Customer.query.filter_by(user_id=uid).filter(or_(Customer.is_active.is_(True),
        Customer.id == (txn.customer_id if txn else None))).order_by(Customer.name).all()
    is_new = txn is None
    form = {}
    if is_new:
        mode = request.args.get('mode',get_settings().default_payment_mode)
        form['payment_mode'] = mode if len(banks) > 1 and mode in MODES else 'Cash'
        form['transaction_date'] = date.today()
        cid = request.args.get('customer_id',type=int)
        if any(c.id == cid for c in customers):
            form['customer_id'] = cid
        form['bank_account_id'] = request.args.get('bank_id', type=int)
    else:
        form = {k: getattr(txn,k) or '' for k in ('bank_account_id','payment_mode','transaction_date',
            'utr_number','cheque_number','credit_amount','debit_amount','customer_name','customer_id',
            'transaction_reference','description','notes')}
    if request.method == 'POST':
        form = request.form
        token = form.get('form_token', '')
        if is_new and (len(token) != 32 or not token.isalnum()):
            abort(400, 'Refresh the entry form and try again.')
        try:
            values = parse_entry(form, banks, customers)
            old_id = txn.bank_account_id if txn else None
            if is_new:
                db.session.add(EntrySubmission(user_id=uid, token=token))
                db.session.flush()
                txn = Transaction(user_id=uid, created_by=uid, transaction_id=Transaction.generate_transaction_id())
                db.session.add(txn)
            for k, v in values.items():
                setattr(txn, k, v)
            db.session.flush()
            for bank_id in sorted({txn.bank_account_id, old_id} - {None}):
                update_running_balances(bank_id)
            db.session.commit()
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
        except IntegrityError:
            db.session.rollback()
            if is_new and db.session.get(EntrySubmission,(uid,token)):
                flash('That payment was already saved.', 'info')
                return redirect(url_for('transactions.history'))
            flash('Could not save the entry. Review its details and try again.', 'danger')
        except Exception:
            db.session.rollback()
            current_app.logger.exception('Payment entry failed')
            flash('Payment could not be saved. Please try again.', 'danger')
        else:
            action = 'CREATE' if is_new else 'UPDATE'
            log_audit(action,'Transaction',txn.id, f'{action.title()} · {txn.transaction_id}')
            if is_new:
                create_notification('Payment recorded',f'{txn.transaction_id} saved.',user_id=uid,type='success')
            flash(f'{txn.transaction_id} saved.', 'success')
            return redirect(url_for('transactions.new_entry' if form.get('action')=='save_new' else 'transactions.history'))
    return render_template('transactions/form.html', banks=banks, customers=customers, form_data=form,
                           mode='new' if is_new else 'edit', txn=txn, token=uuid4().hex, modes=MODES)


@transactions_bp.route('/new',methods=['GET','POST'])
@login_required
def new_entry():
    return entry()


def owned(txn_id):
    return Transaction.query.filter_by(id=txn_id,user_id=current_user.id).first_or_404()


@transactions_bp.get('/<int:txn_id>')
@login_required
def view(txn_id):
    return render_template('transactions/view.html',txn=owned(txn_id))


@transactions_bp.route('/<int:txn_id>/edit',methods=['GET','POST'])
@login_required
def edit(txn_id):
    return entry(owned(txn_id))


@transactions_bp.post('/<int:txn_id>/delete')
@login_required
def delete(txn_id):
    txn = owned(txn_id)
    bank_id, code = txn.bank_account_id, txn.transaction_id
    db.session.delete(txn)
    db.session.flush()
    update_running_balances(bank_id)
    db.session.commit()
    log_audit('DELETE','Transaction',txn_id, f'Deleted {code}')
    flash(f'{code} deleted.', 'success')
    return redirect(url_for('transactions.history'))


@transactions_bp.get('/api/bank-balance/<int:bank_id>')
@login_required
def api_bank_balance(bank_id):
    bank = BankAccount.query.filter_by(id=bank_id,user_id=current_user.id).first_or_404()
    return jsonify(balance=float(bank.current_balance or 0), name=bank.bank_name, masked=bank.masked_account_number())
