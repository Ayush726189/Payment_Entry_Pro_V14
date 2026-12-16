from flask import Blueprint, render_template, request, Response
from flask_login import login_required, current_user
from app import db
from app.models import Transaction, BankAccount
from sqlalchemy import func
from datetime import date
import csv, io
bp = Blueprint('ultimate', __name__, url_prefix='/ultimate')

def records():
    today = date.today()
    start = date.fromisoformat(request.args.get('start', today.replace(day=1).isoformat()))
    end = date.fromisoformat(request.args.get('end', today.isoformat()))
    if start > end: raise ValueError('Invalid date range')
    return start,end,Transaction.query.filter(Transaction.user_id==current_user.id, Transaction.transaction_date.between(start,end))

@bp.get('/')
@login_required
def index():
    try: start,end,q=records()
    except ValueError: return 'Invalid date range',400
    rows=q.with_entities(Transaction.payment_mode,func.count(Transaction.id),func.sum(Transaction.credit_amount),func.sum(Transaction.debit_amount)).group_by(Transaction.payment_mode).all()
    duplicates=q.filter(Transaction.utr_number.isnot(None),Transaction.utr_number!='').with_entities(Transaction.utr_number,func.count(Transaction.id)).group_by(Transaction.utr_number).having(func.count(Transaction.id)>1).all()
    banks=BankAccount.query.filter_by(user_id=current_user.id).all()
    return render_template('ultimate.html',start=start,end=end,rows=rows,duplicates=duplicates,banks=banks)

@bp.get('/csv')
@login_required
def export():
    try: start,end,q=records()
    except ValueError: return 'Invalid date range',400
    out=io.StringIO(); w=csv.writer(out); w.writerow(['Date','Transaction ID','Mode','Credit INR','Debit INR'])
    def safe(v):
        s=str(v or ''); return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s
    for t in q.order_by(Transaction.transaction_date,Transaction.id).yield_per(500):
        w.writerow([t.transaction_date,safe(t.transaction_id),safe(t.payment_mode),t.credit_amount or 0,t.debit_amount or 0])
    return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=finance-review.csv'})
