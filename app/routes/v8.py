from flask import Blueprint, render_template, request, redirect, url_for, flash, Response
from flask_login import login_required, current_user
from app import db
from app.models import Transaction, BankAccount
from datetime import date
from decimal import Decimal, InvalidOperation
from sqlalchemy import func
import csv, io
bp=Blueprint('v8',__name__,url_prefix='/v8')
KINDS={'supplier':'Suppliers','inventory':'Inventory items','employee':'Employees','expense':'Expense register','purchase':'Purchases','sale':'Sales','quotation':'Quotations','salary':'Salary register','attendance':'Attendance','branch':'Branches','company':'Companies','cheque':'Cheque tracker','recurring':'Recurring payment plans'}
class BusinessRecord(db.Model):
    __tablename__='v8_business_records'
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('users.id'),nullable=False,index=True)
    kind=db.Column(db.String(30),nullable=False)
    name=db.Column(db.String(150),nullable=False)
    day=db.Column(db.Date,nullable=False)
    amount=db.Column(db.Numeric(15,2),nullable=False)
    notes=db.Column(db.String(500),nullable=False,default='')
    status=db.Column(db.String(20),nullable=False,default='open')
@bp.route('/',methods=['GET','POST'])
@login_required
def index():
    kind=request.args.get('kind','expense')
    if kind not in KINDS: return 'Unknown module',404
    if request.method=='POST':
        try:
            name=request.form['name'].strip(); day=date.fromisoformat(request.form['day']); amount=Decimal(request.form['amount']); notes=request.form.get('notes','').strip()
            if not name or len(name)>150 or len(notes)>500 or not amount.is_finite() or not 0<=amount<10**12 or amount!=amount.quantize(Decimal('.01')): raise ValueError()
            db.session.add(BusinessRecord(user_id=current_user.id,kind=kind,name=name,day=day,amount=amount,notes=notes)); db.session.commit(); flash('Record saved. No bank ledger posting was made.','success')
        except (ValueError,InvalidOperation,KeyError): db.session.rollback(); flash('Invalid record details.','danger')
        return redirect(url_for('v8.index',kind=kind))
    q=BusinessRecord.query.filter_by(user_id=current_user.id,kind=kind)
    return render_template('v8.html',kinds=KINDS,kind=kind,records=q.order_by(BusinessRecord.day.desc(),BusinessRecord.id.desc()).limit(200).all(),today=date.today(),total=q.with_entities(func.sum(BusinessRecord.amount)).scalar() or 0)
@bp.post('/status/<int:id>')
@login_required
def status(id):
    r=BusinessRecord.query.filter_by(id=id,user_id=current_user.id).first_or_404(); r.status='closed' if r.status=='open' else 'open'; db.session.commit(); return redirect(url_for('v8.index',kind=r.kind))
@bp.get('/export/<kind>')
@login_required
def export(kind):
    if kind not in KINDS: return 'Unknown module',404
    out=io.StringIO(); w=csv.writer(out); w.writerow(['ID','Date','Name','Amount INR','Notes','Status'])
    def safe(s): return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s
    for r in BusinessRecord.query.filter_by(user_id=current_user.id,kind=kind).order_by(BusinessRecord.id).yield_per(500): w.writerow([r.id,r.day,safe(r.name),r.amount,safe(r.notes),r.status])
    return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename={kind}.csv'})
