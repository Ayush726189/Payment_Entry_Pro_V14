from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from datetime import date
from decimal import Decimal, InvalidOperation
bp=Blueprint('v10',__name__,url_prefix='/v10')
ACCOUNTS={'Cash':'Asset','Bank':'Asset','Receivables':'Asset','Inventory':'Asset','Payables':'Liability','Capital':'Equity','Sales':'Income','Other income':'Income','Expenses':'Expense','Cost of sales':'Expense'}
class Journal(db.Model):
    __tablename__='v10_journal'
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,nullable=False,index=True)
    day=db.Column(db.Date,nullable=False)
    debit=db.Column(db.String(40),nullable=False)
    credit=db.Column(db.String(40),nullable=False)
    amount=db.Column(db.Numeric(15,2),nullable=False)
    memo=db.Column(db.String(200),nullable=False)
    reversal_of=db.Column(db.Integer,unique=True)
class PeriodLock(db.Model):
    __tablename__='v10_period_lock'
    user_id=db.Column(db.Integer,primary_key=True)
    through=db.Column(db.Date,nullable=False)
def check_day(day):
    lock=db.session.get(PeriodLock,current_user.id)
    if lock and day<=lock.through: raise ValueError('Accounting period is locked')
def totals(rows):
    balances={a:Decimal(0) for a in ACCOUNTS}
    for r in rows:
        balances[r.debit]+=r.amount; balances[r.credit]-=r.amount
    return balances
@bp.route('/',methods=['GET','POST'])
@login_required
def index():
    if request.method=='POST':
        try:
            day=date.fromisoformat(request.form['day']); check_day(day)
            debit=request.form['debit']; credit=request.form['credit']; amount=Decimal(request.form['amount']); memo=request.form['memo'].strip()
            if debit not in ACCOUNTS or credit not in ACCOUNTS or debit==credit or not amount.is_finite() or not 0<amount<10**12 or amount!=amount.quantize(Decimal('.01')) or not memo or len(memo)>200: raise ValueError('Invalid journal entry')
            db.session.add(Journal(user_id=current_user.id,day=day,debit=debit,credit=credit,amount=amount,memo=memo)); db.session.commit(); flash('Balanced journal saved','success')
        except (ValueError,InvalidOperation,KeyError) as e: db.session.rollback(); flash(str(e),'danger')
        return redirect(url_for('v10.index'))
    rows=Journal.query.filter_by(user_id=current_user.id).order_by(Journal.day.desc(),Journal.id.desc()).all(); b=totals(rows)
    return render_template('v10.html',rows=rows,accounts=ACCOUNTS,b=b,today=date.today(),lock=db.session.get(PeriodLock,current_user.id),income=-sum(b[a] for a in b if ACCOUNTS[a]=='Income'),expense=sum(b[a] for a in b if ACCOUNTS[a]=='Expense'))
@bp.post('/reverse/<int:id>')
@login_required
def reverse(id):
    r=Journal.query.filter_by(id=id,user_id=current_user.id).first_or_404()
    try:
        check_day(date.today())
        if Journal.query.filter_by(reversal_of=r.id).first(): raise ValueError('Already reversed')
        db.session.add(Journal(user_id=current_user.id,day=date.today(),debit=r.credit,credit=r.debit,amount=r.amount,memo=f'Reversal #{r.id}',reversal_of=r.id)); db.session.commit()
    except ValueError as e: db.session.rollback(); flash(str(e),'danger')
    except Exception: db.session.rollback(); flash('Reversal could not be saved','danger')
    return redirect(url_for('v10.index'))
@bp.post('/lock')
@login_required
def lock():
    try:
        day=date.fromisoformat(request.form['through']); old=db.session.get(PeriodLock,current_user.id)
        if day>date.today() or (old and day<old.through): raise ValueError('Invalid lock date')
        if old: old.through=day
        else: db.session.add(PeriodLock(user_id=current_user.id,through=day))
        db.session.commit()
    except (ValueError,KeyError): db.session.rollback(); flash('Invalid lock date','danger')
    return redirect(url_for('v10.index'))
@bp.get('/api/trial-balance')
@login_required
def api():
    b=totals(Journal.query.filter_by(user_id=current_user.id).all()); return jsonify({a:str(v) for a,v in b.items()})
