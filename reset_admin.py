"""Run locally with the server stopped to rotate a lost admin password."""
from getpass import getpass
from app import create_app, db
from app.models import User
if __name__ == '__main__':
    with create_app().app_context():
        admin = User.query.filter_by(username='admin', role='superadmin').one()
        secret = getpass('New admin password (12 or more characters): ')
        if len(secret) < 12 or secret != getpass('Confirm: '):
            raise SystemExit('Check length and confirmation. No changes made.')
        admin.set_password(secret)
        admin.must_change_password = False
        db.session.commit()
        print('Password changed. Sign in at /admin/login.')
