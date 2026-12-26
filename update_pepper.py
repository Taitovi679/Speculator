"""In-place update of an existing Windows Edge-SQLite installation."""
from pathlib import Path
from contextlib import closing
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent


def install(target):
    db=target/'observations.sqlite'
    if not db.is_file() or not (target/'SOURCES.bat').is_file() or target.resolve()==ROOT:
        raise ValueError('Выберите установленную папку с SOURCES.bat и observations.sqlite.')
    with socket.socket() as sock:
        sock.settimeout(2)
        if sock.connect_ex(('127.0.0.1',8731))==0:
            raise ValueError('Закройте старый SOURCES.bat через Ctrl+C и повторите запуск.')
    files=[Path(n) for n in ('finance.py','rates.example.json','signal_log.py','desk.py','dashboard.py','pepper_match.py','edge_import.py','edge_models.py','bridge.py')]
    files.extend(Path('edge-inspect')/n for n in (
        'manifest.json','history.js','inspect.js','matching.js','models.js','pepper.js',
        'popup.html','popup.js','rules.js','worker.js'))
    if any(not (ROOT/f).is_file() or not (target/f).resolve().is_relative_to(target.resolve()) for f in files):
        raise ValueError('Распакуйте архив полностью и проверьте папку установки.')
    (target/'private').mkdir(exist_ok=True)
    backup=Path(tempfile.mkdtemp(prefix='backup-',dir=target/'private'))
    with closing(sqlite3.connect(db)) as src, closing(sqlite3.connect(backup/db.name)) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            raise ValueError('Ошибка проверки базы.')
    print('Резервная копия:',backup)
    for f in files:
        if (target/f).exists():
            (backup/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(target/f,backup/f)
    changed=[]
    try:
        for f in files:
            (target/f).parent.mkdir(parents=True,exist_ok=True)
            changed.append(f)
            shutil.copy2(ROOT/f,target/f)
    except OSError:
        for f in reversed(changed):
            if (backup/f).exists():
                shutil.copy2(backup/f,target/f)
            else:
                (target/f).unlink(missing_ok=True)
        raise


if __name__=='__main__':
    target=Path.home()/'Downloads'/'Speculator-0.3.4-Edge-SQLite'/'Speculator'
    if not (target/'observations.sqlite').is_file():
        from tkinter.filedialog import askdirectory
        folder=askdirectory(title='Выберите папку с SOURCES.bat и observations.sqlite')
        if not folder:
            sys.exit(1)
        target=Path(folder)
    try:
        install(target)
    except (OSError,ValueError,sqlite3.Error) as exc:
        sys.exit(str(exc))
    print('Обновлено:',target,flush=True)
    sys.exit(subprocess.call([sys.executable,'-X','utf8','desk.py'],cwd=target))
