from flask import Blueprint, render_template, request, send_file, make_response, flash, redirect, url_for
from flask_login import login_required, current_user
from app import db
from app.models import Transaction, BankAccount
from app.utils.helpers import get_settings, format_currency, format_date
from datetime import datetime, date
from sqlalchemy import func
from io import BytesIO
import csv

reports_bp = Blueprint('reports', __name__, url_prefix='/reports')

@reports_bp.route('/bank-wise')
@login_required
def bank_wise():
    banks = BankAccount.query.filter_by(user_id=current_user.id, is_active=True).order_by(BankAccount.bank_name).all()
    settings = get_settings()
    
    selected_id = request.args.get('bank_id', type=int)
    selected_bank = None
    transactions = []
    stats = {}
    
    if selected_id:
        selected_bank = BankAccount.query.filter_by(id=selected_id, user_id=current_user.id).first_or_404()
        if selected_bank:
            transactions = Transaction.query.filter_by(user_id=current_user.id,bank_account_id=selected_id)\
                .order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).all()
            
            result = db.session.query(
                func.coalesce(func.sum(Transaction.credit_amount), 0),
                func.coalesce(func.sum(Transaction.debit_amount), 0),
                func.count(Transaction.id)
            ).filter(Transaction.user_id == current_user.id, Transaction.bank_account_id == selected_id).first()
            
            stats = {
                'total_credit': float(result[0] or 0),
                'total_debit': float(result[1] or 0),
                'txn_count': result[2] or 0,
                'current_balance': float(selected_bank.current_balance or 0),
                'opening_balance': float(selected_bank.opening_balance or 0)
            }
    
    # All banks summary
    bank_summaries = []
    for bank in banks:
        result = db.session.query(
            func.coalesce(func.sum(Transaction.credit_amount), 0),
            func.coalesce(func.sum(Transaction.debit_amount), 0),
            func.count(Transaction.id)
        ).filter(Transaction.user_id == current_user.id, Transaction.bank_account_id == bank.id).first()
        
        bank_summaries.append({
            'bank': bank,
            'total_credit': float(result[0] or 0),
            'total_debit': float(result[1] or 0),
            'txn_count': result[2] or 0
        })
    
    return render_template(
        'reports/bank_wise.html',
        banks=banks,
        bank_summaries=bank_summaries,
        selected_bank=selected_bank,
        transactions=transactions,
        stats=stats,
        settings=settings
    )

@reports_bp.route('/daily')
@login_required
def daily():
    settings = get_settings()
    report_date_str = request.args.get('date', date.today().isoformat())
    
    try:
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date()
    except:
        report_date = date.today()
    
    transactions = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date == report_date
    ).order_by(Transaction.id.desc()).all()
    
    result = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0),
        func.count(Transaction.id)
    ).filter(Transaction.user_id == current_user.id, Transaction.transaction_date == report_date).first()
    
    stats = {
        'total_credit': float(result[0] or 0),
        'total_debit': float(result[1] or 0),
        'txn_count': result[2] or 0,
        'net': float(result[0] or 0) - float(result[1] or 0)
    }
    
    return render_template(
        'reports/daily.html',
        transactions=transactions,
        stats=stats,
        report_date=report_date,
        settings=settings
    )

@reports_bp.route('/monthly')
@login_required
def monthly():
    settings = get_settings()
    year = request.args.get('year', date.today().year, type=int)
    month = request.args.get('month', date.today().month, type=int)
    
    if not 1 <= month <= 12 or not 1 <= year <= 9999:
        return 'Invalid report month', 400
    from calendar import monthrange
    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    
    transactions = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date >= start,
        Transaction.transaction_date <= end
    ).order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).all()
    
    result = db.session.query(
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0),
        func.count(Transaction.id)
    ).filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date >= start,
        Transaction.transaction_date <= end
    ).first()
    
    stats = {
        'total_credit': float(result[0] or 0),
        'total_debit': float(result[1] or 0),
        'txn_count': result[2] or 0,
        'net': float(result[0] or 0) - float(result[1] or 0)
    }
    
    # Daily breakdown
    daily_data = db.session.query(
        Transaction.transaction_date,
        func.coalesce(func.sum(Transaction.credit_amount), 0),
        func.coalesce(func.sum(Transaction.debit_amount), 0),
        func.count(Transaction.id)
    ).filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date >= start,
        Transaction.transaction_date <= end
    ).group_by(Transaction.transaction_date)\
     .order_by(Transaction.transaction_date).all()
    
    return render_template(
        'reports/monthly.html',
        transactions=transactions,
        stats=stats,
        daily_data=daily_data,
        year=year,
        month=month,
        start=start,
        end=end,
        settings=settings
    )

@reports_bp.route('/export/<format>')
@login_required
def export(format):
    from app.routes.transactions import filtered_transactions
    settings = get_settings()
    query, _ = filtered_transactions()
    transactions = query.order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).all()
    
    if format == 'csv':
        return export_csv(transactions, settings)
    elif format == 'excel':
        return export_excel(transactions, settings)
    elif format == 'pdf':
        return export_pdf(transactions, settings)
    else:
        flash('Invalid export format.', 'danger')
        return redirect(url_for('transactions.history'))

COLUMNS = ['Transaction ID','Date','Payment mode','Bank account','UTR number','Cheque number',
           'Credit (INR)','Debit (INR)','Description','Customer','Reference','Balance (INR)','Notes','Customer ID']


def record(t):
    return [t.transaction_id, format_date(t.transaction_date), t.payment_mode,
            t.bank.bank_name if t.bank else '', t.utr_number or '', t.cheque_number or '',
            t.credit_amount or 0, t.debit_amount or 0, t.description or '', t.customer_name or '',
            t.transaction_reference or '', t.running_balance or 0, t.notes or '', t.customer_id or '']


def export_csv(transactions, settings):
    from io import StringIO
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow(COLUMNS)
    for t in transactions:
        writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=', '+','-','@')) else v
                         for v in record(t)])
    return send_file(BytesIO(stream.getvalue().encode('utf-8-sig')), mimetype='text/csv',
                     as_attachment=True, download_name='transactions.csv')


def export_excel(transactions, settings, platform=False):
    import xlsxwriter
    stream = BytesIO()
    with xlsxwriter.Workbook(stream, {'in_memory': True, 'strings_to_formulas': False,
                                      'strings_to_urls': False}) as book:
        sheet = book.add_worksheet('Transactions')
        header = book.add_format({'bg_color':'#383069','font_color':'white','bold':True,'valign':'vcenter'})
        amount = book.add_format({'num_format':'#,##0.00;[Red]-#,##0.00;0.00'})
        columns = COLUMNS + (['User'] if platform else [])
        sheet.set_column(0,len(columns)-1,21)
        sheet.set_column(0,0,29)
        sheet.set_column(8,8,38)
        sheet.freeze_panes(1,1)
        sheet.set_row(0,27)
        sheet.write_row(0,0,columns,header)
        for i,t in enumerate(transactions,1):
            row = record(t) + ([t.owner.username if t.owner else ''] if platform else [])
            for j,value in enumerate(row):
                sheet.write(i,j,value,amount if j in (6,7,11) else None)
        sheet.autofilter(0,0,len(transactions),len(columns)-1)
    stream.seek(0)
    return send_file(stream,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True,download_name='platform.xlsx' if platform else 'transactions.xlsx')


def export_pdf(transactions, settings):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch, mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
    
    output = BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        rightMargin=15*mm,
        leftMargin=15*mm,
        topMargin=15*mm,
        bottomMargin=15*mm
    )
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=16,
        alignment=TA_CENTER,
        spaceAfter=6,
        textColor=colors.HexColor('#4938a5')
    )
    subtitle_style = ParagraphStyle(
        'Subtitle',
        parent=styles['Normal'],
        fontSize=10,
        alignment=TA_CENTER,
        spaceAfter=12,
        textColor=colors.HexColor('#4a5568')
    )
    
    from xml.sax.saxutils import escape
    elements = []
    elements.append(Paragraph(escape(settings.company_name or 'Payment Entry Pro'), title_style))
    elements.append(Paragraph(f'Transaction Report — Generated on {datetime.now().strftime("%d-%m-%Y %H:%M")}', subtitle_style))
    elements.append(Spacer(1, 8))
    
    # Table data
    header = ['Txn ID', 'Date', 'Mode', 'Bank', 'UTR/Cheque', 'Credit', 'Debit', 'Balance', 'Customer / remarks']
    data = [header]
    
    for t in transactions:
        utr_cheque = t.utr_number or t.cheque_number or '-'
        desc = ' / '.join(v for v in (t.customer_name,t.description) if v)[:60]
        data.append([
            t.transaction_id,
            format_date(t.transaction_date),
            t.payment_mode,
            (t.bank.bank_name[:48] if t.bank else '') ,
            utr_cheque[:50],
            f'{float(t.credit_amount or 0):,.2f}' if t.credit_amount else '-',
            f'{float(t.debit_amount or 0):,.2f}' if t.debit_amount else '-',
            f'{float(t.running_balance or 0):,.2f}',
            desc
        ])
    
    if len(data) == 1:
        data.append(['No transactions found'] + [''] * 8)
    
    col_widths = [101, 53, 42, 67, 73, 84, 84, 86, 120]
    
    cellstyle = ParagraphStyle('Cell',fontName='Helvetica',fontSize=7,leading=9,wordWrap='CJK')
    for row in data[1:]:
        for col in (0,3,4,8):
            row[col] = Paragraph(escape(row[col]),cellstyle)
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4938a5')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 8),
        ('FONTSIZE', (0, 1), (-1, -1), 7),
        ('ALIGN', (5, 0), (7, -1), 'RIGHT'),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e0')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f7fafc')]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    
    elements.append(table)
    
    # Summary
    total_credit = sum(t.credit_amount or 0 for t in transactions)
    total_debit = sum(t.debit_amount or 0 for t in transactions)
    
    elements.append(Spacer(1, 15))
    summary_data = [
        ['Total Transactions:', str(len(transactions)), 'Total Credit:', f'INR {total_credit:,.2f}', 'Total Debit:', f'INR {total_debit:,.2f}']
    ]
    summary_table = Table(summary_data, colWidths=[100, 60, 80, 135, 80, 135])
    summary_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TEXTCOLOR', (2, 0), (3, 0), colors.HexColor('#276749')),
        ('TEXTCOLOR', (4, 0), (5, 0), colors.HexColor('#c53030')),
        ('ALIGN', (1, 0), (1, 0), 'LEFT'),
        ('ALIGN', (3, 0), (3, 0), 'RIGHT'),
        ('ALIGN', (5, 0), (5, 0), 'RIGHT'),
    ]))
    elements.append(summary_table)
    
    doc.build(elements)
    output.seek(0)
    
    filename = f'transactions_{datetime.now().strftime("%Y%m%d_%H%M%S")}.pdf'
    return send_file(
        output,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=filename
    )

@reports_bp.route('/print')
@login_required
def print_history():
    from app.routes.transactions import filtered_transactions
    settings = get_settings()
    query, _ = filtered_transactions()
    transactions = query.order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).all()
    
    return render_template(
        'reports/print.html',
        transactions=transactions,
        settings=settings,
        generated_at=datetime.now()
    )