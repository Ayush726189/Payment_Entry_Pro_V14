from flask import Blueprint, render_template, request, send_file, abort, redirect, url_for, flash
from flask_login import login_required, current_user
from app import db
from app.models import Transaction, PaymentReminder, Settings
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.graphics import renderPDF
from sqlalchemy import func
from app.models import EnterpriseInvoice

bp = Blueprint('enterprise', __name__, url_prefix='/enterprise')

@bp.route('/', methods=['GET','POST'])
@login_required
def index():
    uid = current_user.id
    if request.method == 'POST':
        try:
            name = request.form['customer'].strip()
            description = request.form['description'].strip()
            total = Decimal(request.form['total'])
            due = date.fromisoformat(request.form['due'])
            if not name or len(name)>120 or not description or len(description)>250 or not total.is_finite() or not 0<total<Decimal('1000000000000') or total != total.quantize(Decimal('.01')):
                raise ValueError()
            db.session.add(EnterpriseInvoice(user_id=uid, customer=name, description=description, total=total, due=due))
            db.session.commit()
            flash('Invoice created. No ledger entry was posted.', 'success')
        except (ValueError, InvalidOperation, KeyError):
            db.session.rollback()
            flash('Invalid invoice details.', 'danger')
        return redirect(url_for('enterprise.index'))
    rows = db.session.query(Transaction.transaction_date,func.sum(Transaction.credit_amount),func.sum(Transaction.debit_amount)).filter_by(user_id=uid).group_by(Transaction.transaction_date).order_by(Transaction.transaction_date.desc()).limit(30).all()
    return render_template('enterprise.html', rows=rows, invoices=EnterpriseInvoice.query.filter_by(user_id=uid).order_by(EnterpriseInvoice.id.desc()).limit(100).all(), reminders=PaymentReminder.query.filter_by(user_id=uid,completed=False).order_by(PaymentReminder.due).limit(30).all(), recent=Transaction.query.filter_by(user_id=uid).order_by(Transaction.id.desc()).limit(20).all())

def document(title, lines, code):
    out=BytesIO(); c=canvas.Canvas(out); c.setTitle(title); c.setFont('Helvetica-Bold',22); c.drawString(45,790,title); c.setFont('Helvetica',12)
    for i,line in enumerate(lines): c.drawString(45,750-i*24,str(line)[:85])
    widget=qr.QrCodeWidget(code); x,y,w,h=widget.getBounds(); d=Drawing(100,100,transform=[100/(w-x),0,0,100/(h-y),0,0]); d.add(widget); renderPDF.draw(d,c,45,420); c.drawString(45,400,'QR contains record ID only; not payment verification.'); c.save(); out.seek(0)
    return send_file(out,mimetype='application/pdf',as_attachment=True,download_name=code+'.pdf')

@bp.get('/receipt/<int:id>')
@login_required
def receipt(id):
    t=Transaction.query.filter_by(id=id,user_id=current_user.id).first_or_404()
    return document('Transaction record',[t.transaction_id,t.transaction_date,'Mode: '+t.payment_mode,'Credit INR: '+str(t.credit_amount),'Debit INR: '+str(t.debit_amount),'UTR: '+(t.utr_number or '-')],t.transaction_id)

@bp.get('/invoice/<int:id>')
@login_required
def invoice(id):
    t=EnterpriseInvoice.query.filter_by(id=id,user_id=current_user.id).first_or_404()
    code='INV-'+str(t.id)
    return document('Invoice (non-GST)',[code,'Customer: '+t.customer,t.description,'Total INR: '+str(t.total),'Due: '+str(t.due)],code)
