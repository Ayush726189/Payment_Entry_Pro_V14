"""Integration tests with disposable databases. Run python -m unittest discover -s tests."""
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import os, re, tempfile, unittest, zipfile, sqlite3
from unittest.mock import patch
from app import create_app, db
from app.models import BankAccount, Customer, Notification, User, Transaction, PaymentReminder, AuditLog
from config import Config


class Workflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        class TestConfig(Config):
            TESTING = True
            SQLALCHEMY_DATABASE_URI = 'sqlite:///' + str(root / 'sample.db')
            BACKUP_FOLDER = str(root / 'backups')
            SECRET_KEY = 'temporary-test-session'
            SESSION_COOKIE_SECURE = False
        cls.cfg=TestConfig
        with patch.dict(os.environ, INITIAL_ADMIN_PASSWORD='temp-for-testing-01'):
            cls.app = create_app(TestConfig)
        cls.today=date.today().isoformat()
        cls.pw='sample-pass-124'
        cls.admin=cls.app.test_client()
        cls.a=cls.app.test_client()
        cls.b=cls.app.test_client()
        cls.post(cls.admin,'/admin/login',dict(username='admin',password='temp-for-testing-01'))
        cls.post(cls.admin,'/change-password',dict(current_password='temp-for-testing-01',new_password=cls.pw,confirm_password=cls.pw))
        for client,name in [(cls.a,'testalpha'),(cls.b,'testbeta')]:
            cls.post(client,'/register',dict(username=name,full_name='Sample '+name,
                     email=name+'@example.test',password=cls.pw,confirm_password=cls.pw))
            cls.post(client,'/login',dict(username=name,password=cls.pw))
            cls.post(client,'/banks/add',dict(bank_name='HDFC Bank', account_holder=name,
                     account_number='1234567',opening_balance='1000.00'))
            cls.post(client,'/customers/add',dict(name='Test Customer '+name))
        with cls.app.app_context():
            user=User.query.filter_by(username='testalpha').one()
            cls.uid=user.id
            cls.bank=BankAccount.query.filter_by(user_id=user.id,is_cash=False).one().id
            cls.cash=BankAccount.query.filter_by(user_id=user.id,is_cash=True).one().id
            cls.customer=Customer.query.filter_by(user_id=user.id).one().id

    @classmethod
    def tearDownClass(cls):
        with cls.app.app_context():
            db.session.remove()
            db.engine.dispose()
        cls.temp.cleanup()

    @staticmethod
    def post(client,path,fields,source=None,follow=True):
        html=client.get(source or path).get_data(as_text=True)
        fields=dict(fields)
        fields['csrf_token']=re.search(r'name="csrf-token" content="([^"]+)"',html).group(1)
        if path=='/transactions/new':
            fields.setdefault('form_token',re.search(r'name="form_token" value="([^"]+)"',html).group(1))
        return client.post(path,data=fields,follow_redirects=follow)

    def values(self,**fields):
        data=dict(bank_account_id=self.bank,payment_mode='UPI',transaction_date=self.today,customer_id=self.customer,
                  amount='250.50',direction='credit',utr_number='test-utr',notes='private test note')
        data.update(fields)
        return data

    def test_01_payment_lifecycle(self):
        data=self.values(form_token='a'*32)
        self.assertIn(b'saved.',self.post(self.a,'/transactions/new',data).data)
        self.assertIn(b'already saved',self.post(self.a,'/transactions/new',data).data)
        with self.app.app_context():
            t=Transaction.query.one()
            self.assertEqual(t.running_balance,Decimal('1250.50'))
            self.assertEqual(t.customer_id,self.customer)
            self.assertEqual(t.notes,'private test note')
            tx=t.id
        self.post(self.a,'/transactions/new',self.values(transaction_date=(date.today()-timedelta(days=1)).isoformat(),
                  amount='10.25',direction='debit',payment_mode='Cheque',cheque_number='C123'))
        with self.app.app_context():
            self.assertEqual(db.session.get(Transaction,tx).running_balance,Decimal('1240.25'))
            other=Transaction.query.filter_by(cheque_number='C123').one().id
        path=f'/transactions/{tx}/edit'
        self.post(self.a,path,self.values(payment_mode='Cash',amount='100.60'))
        with self.app.app_context():
            self.assertEqual(db.session.get(BankAccount,self.bank).current_balance,Decimal('989.75'))
            self.assertEqual(db.session.get(BankAccount,self.cash).current_balance,Decimal('100.60'))
        for i in [other,tx]:
            self.post(self.a,f'/transactions/{i}/delete',{},'/transactions/')
        with self.app.app_context():
            self.assertEqual(db.session.get(BankAccount,self.bank).current_balance,1000)
            self.assertEqual(db.session.get(BankAccount,self.cash).current_balance,0)
        self.post(self.a,'/transactions/new',self.values(description='=sample',transaction_reference='Invoice-123'))
        self.post(self.a,'/transactions/new',self.values(direction='debit',amount='5.75',payment_mode='Paytm',utr_number='OTHER-UTR'))
        with self.app.app_context():
            Workflows.tx=Transaction.query.filter_by(utr_number='test-utr').one().id

    def test_02_roles_and_scope(self):
        for path in (f'/transactions/{self.tx}',f'/transactions/{self.tx}/edit',
                     f'/transactions/api/bank-balance/{self.bank}',f'/banks/{self.bank}',
                     f'/reports/bank-wise?bank_id={self.bank}',f'/enterprise/receipt/{self.tx}'):
            self.assertEqual(self.b.get(path).status_code,404,path)
        self.assertEqual(self.b.get('/api/find?q=Invoice-123').json,[])
        self.assertNotIn(b'testalpha',self.b.get('/inbox').data)
        self.assertIn(b'testalpha',self.admin.get('/inbox').data)
        for path in ('/admin/','/admin/transactions?export=excel','/settings/backup','/settings/users'):
            self.assertEqual(self.a.get(path).status_code,302,path)
        self.assertEqual(self.a.post('/transactions/new',data={}).status_code,400)
        self.assertEqual(self.app.test_client().get('/dashboard').status_code,302)
        self.assertEqual(self.app.test_client().get('/admin/').status_code,302)
        self.assertEqual(self.b.get('/reports/export/csv').data.count(b'test-utr'),0)

    def test_03_validation(self):
        for bad in [dict(amount='NaN'),dict(amount='-10'),dict(amount='0'),dict(amount='2.345'),
                    dict(payment_mode='Cheque'),dict(payment_mode='UPI',bank_account_id=self.cash),
                    dict(transaction_date='bad')]:
            self.assertIn(b'alert-danger',self.post(self.a,'/transactions/new',self.values(**bad)).data)
        with self.app.app_context():
            self.assertEqual(Transaction.query.count(),2)

    def test_04_exports(self):
        csv=self.a.get('/reports/export/csv?type=credit&search=Invoice').data
        self.assertIn(b'test-utr',csv)
        self.assertNotIn(b'OTHER-UTR',csv)
        self.assertIn(b"'=sample",csv)
        self.assertTrue(self.a.get('/reports/export/pdf').data.startswith(b'%PDF'))
        self.assertTrue(self.a.get(f'/enterprise/receipt/{self.tx}').data.startswith(b'%PDF'))
        for client,url in [(self.a,'/reports/export/excel?type=credit'),(self.admin,'/admin/transactions?export=excel&search=test-utr')]:
            with zipfile.ZipFile(BytesIO(client.get(url).data)) as f:
                strings=f.read('xl/sharedStrings.xml')
                self.assertIn(b'test-utr',strings)
                self.assertNotIn(b'OTHER-UTR',strings)
                self.assertNotIn(b'<f>',f.read('xl/worksheets/sheet1.xml'))
                if client is self.admin:self.assertIn(b'testalpha',strings)
        self.assertNotIn(b'OTHER-UTR', self.a.get('/reports/print?type=credit').data)

    def test_05_preferences_and_notifications(self):
        self.post(self.admin,'/admin/notifications',dict(title='Notice',message='Hello',target='all',type='announcement'))
        with self.app.app_context():
            through=Notification.query.order_by(Notification.id.desc()).first().id
        self.assertIn(b'0 unread',self.post(self.a,'/inbox',dict(through=through)).data)
        self.assertIn(b'1 unread',self.b.get('/inbox').data)
        self.post(self.a,'/preferences/theme',dict(theme='dark'),'/dashboard')
        self.assertIn(b'data-bs-theme="dark"',self.a.get('/dashboard').data)
        self.assertIn(b'data-bs-theme="light"',self.b.get('/dashboard').data)
        self.post(self.a,'/finance-tools/',dict(action='reminder',title='Due now',due=self.today))
        self.assertIn(b'Due now',self.a.get('/dashboard').data)

    def test_06_navigation(self):
        for path in ('/','/login','/register','/admin/login'):
            self.assertEqual(self.app.test_client().get(path).status_code,200)
        for path in ('/dashboard?days=7','/dashboard?days=90','/inbox','/change-password','/settings/',
                     '/banks/','/banks/add','/banks/cash',f'/banks/{self.bank}',f'/banks/{self.bank}/edit',
                     '/customers/','/customers/add',f'/customers/{self.customer}',f'/customers/{self.customer}/edit',
                     '/transactions/','/transactions/new', f'/transactions/{self.tx}',f'/transactions/{self.tx}/edit',
                     '/reports/monthly','/reports/daily',f'/reports/bank-wise?bank_id={self.bank}',
                     '/ultimate/','/enterprise/','/v8/','/v9/','/v10/','/finance-tools/','/api/dashboard-stats',
                     '/api/find?q=Test','/admin/api/particles','/admin/api/animations','/admin/api/video-for-section/dashboard'):
            self.assertEqual(self.a.get(path).status_code,200,path)
        for path in ('/admin/','/admin/users',f'/admin/users/{self.uid}','/admin/transactions','/admin/backup',
                     '/admin/videos','/admin/videos/upload','/admin/playlists','/admin/notifications',
                     '/admin/animations','/admin/logs','/admin/customization','/admin/particles',
                     '/settings/users','/settings/backup','/api/find?q=test&area=admin'):
            self.assertEqual(self.admin.get(path).status_code,200,path)
        with self.app.app_context():
            for template in self.app.jinja_env.list_templates():
                self.app.jinja_env.get_template(template)

    def test_07_backup_and_restart(self):
        self.post(self.admin,'/admin/backup/create',{},'/admin/backup')
        backup=next(Path(self.cfg.BACKUP_FOLDER).glob('payment*.db'))
        with sqlite3.connect(backup) as conn:
            self.assertEqual(conn.execute('select count(*) from transactions').fetchone()[0],2)
        response=self.admin.get('/settings/backup/download/'+backup.name)
        self.assertTrue(response.data.startswith(b'SQLite'))
        response.close()
        second=create_app(self.cfg)
        with second.app_context():
            self.assertEqual(Transaction.query.count(),2)
            self.assertEqual(db.session.get(BankAccount,self.bank).current_balance,Decimal('1244.75'))
            db.session.remove()
            db.engine.dispose()

    def test_08_admin_controls(self):
        from app.models import VideoBackground, VideoPlaylist, WebsiteConfig
        self.post(self.admin,'/admin/playlists/create',dict(name='Test',section='homepage',playback_mode='repeat_all'),'/admin/playlists')
        with self.app.app_context():
            p=VideoPlaylist.query.filter_by(name='Test').one()
            vid=VideoBackground(title='test',filename='example.webm',is_published=True)
            db.session.add(vid)
            db.session.commit()
            pid,vid=p.id,vid.id
        self.post(self.admin,f'/admin/videos/{vid}/edit',dict(title='test',section='homepage',
                  playlist_id=pid,is_published='on',mobile_enabled='on',desktop_enabled='on'))
        self.post(self.admin,f'/admin/playlists/{pid}/toggle',{},'/admin/playlists')
        data=self.a.get('/admin/api/video-for-section/homepage').json
        self.assertEqual(data['mode'],'repeat_all')
        self.assertEqual(data['items'][0]['url'],'/static/uploads/videos/example.webm')
        with self.app.app_context():
            cfg=WebsiteConfig.get()
            cfg.maintenance_mode=True
            db.session.commit()
        self.assertEqual(self.a.get('/dashboard').status_code,503)
        self.assertEqual(self.admin.get('/admin/').status_code,200)
        with self.app.app_context():
            cfg=WebsiteConfig.get()
            cfg.maintenance_mode=False
            db.session.commit()
        self.post(self.admin,f'/admin/users/{self.uid}/toggle-block',{},'/admin/users')
        self.assertEqual(self.a.get('/dashboard').status_code,302)
        self.post(self.admin,f'/admin/users/{self.uid}/toggle-block',{},'/admin/users')
        self.assertEqual(self.a.get('/dashboard').status_code,200)

    def test_09_restore(self):
        self.post(self.admin,'/admin/backup/create',{},'/admin/backup')
        saved=sorted(Path(self.cfg.BACKUP_FOLDER).glob('payment*.db'))[-1]
        self.post(self.a,'/finance-tools/',dict(action='reminder',title='After backup',due=self.today))
        self.assertIn(b'After backup',self.a.get('/dashboard').data)
        result=self.post(self.admin,'/admin/backup/restore/'+saved.name,{},'/admin/backup')
        self.assertIn(b'Restored from',result.data)
        self.assertNotIn(b'After backup',self.a.get('/dashboard').data)
        self.assertIn(b'Due now',self.a.get('/dashboard').data)
