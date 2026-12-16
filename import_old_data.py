"""Copy an existing local Payment Entry Pro installation into a fresh folder."""
import os
from pathlib import Path
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory
import shutil


def import_data(old_folder, new_folder):
    old, new = Path(old_folder).resolve(), Path(new_folder).resolve()
    source = old / 'instance' / 'payment_system.db'
    target = new / 'instance' / 'payment_system.db'
    uploads = old / 'app' / 'static' / 'uploads'
    assets = new / 'app' / 'static' / 'uploads'
    if os.environ.get('DATABASE_URL'):
        raise ValueError('Use this importer only with the default local SQLite database.')
    if old == new or new.is_relative_to(old) or old.is_relative_to(new):
        raise ValueError('Keep the old and new projects in separate folders.')
    if not source.is_file():
        raise ValueError('Cannot find instance/payment_system.db in the old folder.')
    if target.exists() or (assets.exists() and any(p.is_file() for p in assets.rglob('*'))):
        raise ValueError('Destination has data already. Extract V14 into a fresh folder and retry.')
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as work:
        snapshot = Path(work) / 'data.db'
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(snapshot)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('The source database failed the SQLite check.')
            tables={row[0] for row in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'users','bank_accounts','transactions'} <= tables:
                raise ValueError('Choose a Payment Entry Pro database.')
            total=dst.execute('SELECT COUNT(*) FROM transactions').fetchone()[0]
        if uploads.is_dir() and not uploads.is_symlink():
            for path in uploads.rglob('*'):
                if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(uploads):
                    continue
                if path.suffix.lower() not in {'.png','.webp','.jpg','.jpeg','.ico','.mp4','.mov','.webm','.ogg'}:
                    continue
                out=assets / path.relative_to(uploads)
                out.parent.mkdir(parents=True,exist_ok=True)
                with path.open('rb') as src, out.open('xb') as dst:
                    shutil.copyfileobj(src,dst)
        with snapshot.open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src,dst)
    return total


if __name__ == '__main__':
    old=input('Old project folder: ').strip().strip('"')
    try:
        total=import_data(old,Path(__file__).resolve().parent)
        print(f'Copied the database with {total} payment entries. Start the new app and verify balances.')
    except (ValueError, OSError, sqlite3.Error) as exc:
        raise SystemExit(f'Import stopped: {exc}')
