from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required,current_user
from app import db
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date
bp=Blueprint('v9',__name__,url_prefix='/v9')
class Invoice(db.Model):
    __tablename__='v9_invoices'
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,nullable=False,index=True)
    customer=db.Column(db.String(150),nullable=False)
    item=db.Column(db.String(150),nullable=False)
    hsn=db.Column(db.String(12),nullable=False)
    day=db.Column(db.Date,nullable=False)
    base=db.Column(db.Numeric(15,2),nullable=False)
    rate=db.Column(db.Numeric(5,2),nullable=False)
    interstate=db.Column(db.Boolean,nullable=False)
    @property
    def tax(self): return (self.base*self.rate/100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    @property
    def cgst(self): return Decimal(0) if self.interstate else (self.tax/2).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    @property
    def sgst(self): return Decimal(0) if self.interstate else self.tax-self.cgst
    @property
    def igst(self): return self.tax if self.interstate else Decimal(0)
@bp.route('/',methods=['GET','POST'])
@login_required
def index():
    if request.method=='POST':
        try:
            customer=request.form['customer'].strip(); item=request.form['item'].strip(); hsn=request.form['hsn'].strip(); base=Decimal(request.form['base']); rate=Decimal(request.form['rate']); day=date.fromisoformat(request.form['day'])
            if not customer or not item or max(len(customer),len(item))>150 or len(hsn)>12 or not hsn.isdigit() or not base.is_finite() or not rate.is_finite() or not 0<base<10**12 or not 0<=rate<=100 or base!=base.quantize(Decimal('.01')) or rate!=rate.quantize(Decimal('.01')): raise ValueError()
            db.session.add(Invoice(user_id=current_user.id,customer=customer,item=item,hsn=hsn,base=base,rate=rate,day=day,interstate=request.form.get('interstate')=='yes')); db.session.commit(); flash('Invoice worksheet saved; no ledger posting.','success')
        except (ValueError,InvalidOperation,KeyError): db.session.rollback(); flash('Invalid invoice details.','danger')
        return redirect(url_for('v9.index'))
    return render_template('v9.html',rows=Invoice.query.filter_by(user_id=current_user.id).order_by(Invoice.id.desc()).limit(200).all(),today=date.today())
@bp.get('/invoice/<int:id>')
@login_required
def invoice(id):
    return render_template('v9_invoice.html',r=Invoice.query.filter_by(id=id,user_id=current_user.id).first_or_404())
@bp.get('/api/invoices')
@login_required
def api():
    return jsonify([dict(id=r.id,customer=r.customer,base=str(r.base),tax=str(r.tax),total=str(r.base+r.tax)) for r in Invoice.query.filter_by(user_id=current_user.id).order_by(Invoice.id.desc()).limit(200)])
