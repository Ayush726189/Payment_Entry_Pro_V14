from datetime import date
from decimal import Decimal, InvalidOperation
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from app import db
from app.models import BankAccount, Transaction, Reconciliation, PaymentReminder
from sqlalchemy import func

tools_bp = Blueprint('finance_tools', __name__, url_prefix='/finance-tools')

def amount(value):
    n = Decimal(value)
    if not n.is_finite() or abs(n) >= Decimal('10000000000000') or n != n.quantize(Decimal('.01')):
        raise ValueError('Invalid amount')
    return n

@tools_bp.route('/', methods=['GET','POST'])
@login_required
def index():
    uid = current_user.id
    banks = BankAccount.query.filter_by(user_id=uid, is_active=True).order_by(BankAccount.bank_name).all()
    if request.method == 'POST':
        try:
            action = request.form.get('action')
            if action == 'reconcile':
                bank = BankAccount.query.filter_by(id=request.form.get('bank_id', type=int), user_id=uid, is_active=True).first_or_404()
                statement = amount(request.form.get('amount',''))
                credit, debit = db.session.query(func.sum(Transaction.credit_amount), func.sum(Transaction.debit_amount)).filter_by(user_id=uid, bank_account_id=bank.id).one()
                recorded = (bank.opening_balance or Decimal(0)) + (credit or Decimal(0)) - (debit or Decimal(0))
                db.session.add(Reconciliation(user_id=uid, bank_id=bank.id, bank_name=bank.bank_name, statement=statement, recorded=recorded, checked_on=date.today()))
            elif action == 'reminder':
                title = request.form.get('title','').strip()
                due = date.fromisoformat(request.form.get('due',''))
                if not title or len(title)>120: raise ValueError('Invalid title')
                db.session.add(PaymentReminder(user_id=uid, title=title, due=due))
            elif action == 'complete':
                item = PaymentReminder.query.filter_by(id=request.form.get('id',type=int), user_id=uid).first_or_404()
                item.completed = True
            else: raise ValueError('Invalid action')
            db.session.commit()
            flash('Saved successfully.', 'success')
        except (ValueError, InvalidOperation, OverflowError):
            db.session.rollback()
            flash('Check the entered values.', 'danger')
        return redirect(url_for('finance_tools.index'))
    return render_template('finance_tools.html', banks=banks, checks=Reconciliation.query.filter_by(user_id=uid).order_by(Reconciliation.id.desc()).limit(50).all(), reminders=PaymentReminder.query.filter_by(user_id=uid).order_by(PaymentReminder.completed, PaymentReminder.due).all(), today=date.today())
