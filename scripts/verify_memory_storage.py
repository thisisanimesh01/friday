"""Standalone synthetic Stage 01-A diagnostics. Run with Python -I -S -B."""
import json
import os
import re
import select
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

BASE = Path("/private/tmp" if sys.platform == "darwin" else "/tmp")
SOURCE = Path(__file__).resolve().parents[1] / "src" / "friday"
HITS = {}
BOOT = '''
import os, sys
from pathlib import Path
from unittest.mock import patch
from unittest import TestCase
check = TestCase()
isolated_pty = False
sandbox = Path.cwd()
sys.path.insert(0, str(sandbox))
import atexit, json
hits = {}
prefix = str(sandbox / "friday") + os.sep
def trace_lines(frame, event, arg):
    name = frame.f_code.co_filename
    if not name.startswith(prefix):
        return None
    if event == 'line':
        hits.setdefault(name[len(prefix):], set()).add(frame.f_lineno)
    return trace_lines
@atexit.register
def report_lines():
    sys.settrace(None)
    (sandbox / f"{os.getpid()}.hits").write_text(json.dumps({k: sorted(v) for k,v in hits.items()}))
sys.settrace(trace_lines)
def guard(event, args):
    if event == "open" and args[0] == "/dev/tty":
        assert isolated_pty and os.getsid(0) == os.getpid() and os.isatty(0)
        assert os.tcgetpgrp(0) == os.getpgrp()
    if event.startswith(("socket.", "ctypes.")) or event == "os.system":
        raise AssertionError(event)
    if event == "sqlite3.connect":
        assert os.fsdecode(args[0]).startswith((sandbox.as_uri() + "/", storage.ROOT.as_uri() + "/"))
sys.addaudithook(guard)
from friday import _storage as storage
if storage.MODE != "production":
    from friday import isolation
    assert isolation.is_installed()
    assert storage.ROOT.parent == sandbox.parent and storage.ROOT.stat().st_mode & 0o077 == 0
from friday.memory import local as db, _consent as consent
assert Path(db.__file__).is_relative_to(sandbox)
assert storage.PRODUCTION == sandbox / "friday/memory.db"
sentinel = sandbox / "unrelated.db"
denied = storage.StorageIsolationError
'''


class StorageTests(unittest.TestCase):
    def setUp(self):
        assert BASE.resolve(strict=True) == BASE
        temp = tempfile.TemporaryDirectory(dir=BASE, prefix="friday-check-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        assert self.root.stat().st_mode & 0o077 == 0
        package = self.root / "friday"
        (package / "memory").mkdir(parents=True)
        for name in ("__init__.py", "isolation.py", "_storage.py", "memory/local.py", "memory/_consent.py",
                     "memory/memory_manager.py"):
            shutil.copyfile(SOURCE / name, package / name)
        (package / "memory/__init__.py").touch()
        self.sentinel = self.root / "unrelated.db"
        with sqlite3.connect(self.sentinel) as conn:
            conn.execute("CREATE TABLE sentinel AS SELECT 17 AS value")
        conn.close()
        self.before = self.sentinel.read_bytes()

    def tearDown(self):
        self.assertEqual(self.sentinel.read_bytes(), self.before)
        for result in self.root.glob("*.hits"):
            for name, lines in json.loads(result.read_text()).items():
                HITS.setdefault(name, set()).update(lines)

    def probe(self, code, mode="test", reject=False, flag=None, **env):
        script = self.root / "probe.py"
        script.write_text(BOOT + textwrap.dedent(code))
        if mode != "production":
            env["FRIDAY_TEST_MODE" if mode == "test" else "FRIDAY_DRY_RUN"] = "1"
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(script), *([flag] if flag else [])], cwd=self.root,
            env=env, capture_output=True, text=True, timeout=15, start_new_session=True,
            input="DELETE model-generated-response\\n",
        )
        if reject:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("StorageIsolationError: Unbound database override", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_replace_during_sqlite_open(self):
        self.probe("""
            import shutil
            db.save_local("original","reply",[])
            path = Path(db.DB)
            original = db.sqlite3.connect
            def replacing(*args, **kwargs):
                path.rename(path.with_suffix('.saved'))
                shutil.copyfile(sentinel, path)
                return original(*args, **kwargs)
            with patch.object(db.sqlite3, 'connect', replacing):
                check.assertRaises(denied, db.clear_all_memory)
            assert path.read_bytes() == sentinel.read_bytes()
            path.with_suffix('.saved').replace(path)
            assert len(db.get_all()) == 1
        """)

    def test_replace_parent_after_open(self):
        self.probe("""
            parent = storage.ROOT / "sub"
            parent.mkdir()
            db.DB = str(parent / "memory.db")
            db.save_local("original","reply",[])
            conn = db._connect()
            moved = parent.rename(storage.ROOT / "old")
            parent.mkdir()
            (moved / 'memory.db').rename(db.DB)
            check.assertRaises(denied, conn.execute, "DELETE FROM conversations")
            conn.close()
            assert len(db.get_all()) == 1
        """)

    def test_links_after_open(self):
        self.probe("""
            db.save_local("original","reply",[])
            path = Path(db.DB)
            for suffix in ('-journal','-wal','-shm'):
                side = Path(db.DB + suffix)
                for link in (os.link, os.symlink):
                    conn = db._connect()
                    link(sentinel, side)
                    check.assertRaises(denied, conn.execute, "DELETE FROM conversations")
                    conn.close()
                    side.unlink()
            conn = db._connect()
            os.link(path, sandbox / 'alias')
            check.assertRaises(denied, conn.cursor().execute, "DELETE FROM conversations")
            conn.close()
            (sandbox / 'alias').unlink()
            assert len(db.get_all()) == 1
        """)

    def test_concurrent_precommit_link(self):
        self.probe("""
            import threading
            db.save_local("original","reply",[])
            conn = db._connect()
            conn.execute("DELETE FROM conversations")
            alias = sandbox / 'alias'
            worker = threading.Thread(target=os.link, args=(db.DB, alias))
            worker.start()
            worker.join()
            check.assertRaises(denied, conn.commit)
            conn.close()
            alias.unlink()
            assert len(db.get_all()) == 1
        """)

    def test_symlink_before_delete(self):
        self.probe("""
            import threading
            db.save_local("original","reply",[])
            path = Path(db.DB)
            saved = path.with_suffix('.saved')
            original = db._connect
            def swap():
                path.rename(saved)
                path.symlink_to(sentinel)
            def raced():
                conn = original()
                t = threading.Thread(target=swap)
                t.start()
                t.join()
                return conn
            with patch.object(db, '_connect', raced):
                check.assertRaises(denied, db.clear_all_memory)
            path.unlink()
            saved.rename(path)
            assert len(db.get_all()) == 1
        """)

    def test_replacement_after_consent(self):
        self.probe("""
            import shutil
            db.save_local("original","reply",[])
            path = Path(db.DB)
            saved = path.with_suffix('.saved')
            original = consent.request
            def raced(*args):
                consume = original(*args)
                def replace(*actual):
                    consume(*actual)
                    path.rename(saved)
                    shutil.copyfile(saved, path)
                return replace
            with patch.object(consent,'_confirm',return_value=True), patch.object(consent,'request',raced):
                check.assertRaises(denied, db.clear_all_memory)
            assert path.read_bytes() == saved.read_bytes()
            assert len(db.get_all()) == 1
        """, "production")

    def test_sanitized_subprocess(self):
        self.probe("""
            import subprocess
            # SANITIZED
            child = sandbox / "clean.py"
            child.write_text(Path(__file__).read_text().split('# SANITIZED')[0] +
                "assert storage.MODE == 'dry-run' and not storage.PRODUCTION.exists()")
            result = subprocess.run([sys.executable,'-I','-S','-B',str(child),'--dry-run'],
                                    env={'HOME': str(sandbox)}, capture_output=True, text=True)
            assert result.returncode == 0, result.stderr
        """)

    def test_noninteractive_model_input(self):
        self.probe("""
            db.save_local('keep','reply',[])
            with patch.object(consent.secrets, 'token_hex', return_value='model-generated-response'):
                check.assertRaises(denied, db.clear_all_memory)
            assert len(db.get_all()) == 1
        """, "production")

    def _terminal(self, expiry=False):
        import termios
        master, slave = os.openpty()
        attrs = termios.tcgetattr(slave)
        attrs[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, attrs)
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        script = self.root / "terminal.py"
        script.write_text(BOOT + textwrap.dedent("""
            import fcntl, termios, threading, time
            assert os.getsid(0) == os.getpid()
            assert os.ttyname(0) == sys.argv[1]
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)
            os.tcsetpgrp(0, os.getpgrp())
            isolated_pty = True
            fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
            assert os.tcgetpgrp(fd) == os.getpgrp()
            os.close(fd)
            db.save_local('original','reply',[])
            if sys.argv[2] == 'expiry':
                start = time.monotonic()
                check.assertRaises(denied, db.clear_all_memory)
                assert time.monotonic() - start >= 29
            else:
                attempts = []
                def competing():
                    until = time.monotonic() + 5
                    while not consent._prompt.locked() and time.monotonic() < until:
                        time.sleep(0.005)
                    if consent._prompt.locked():
                        check.assertRaises(denied, db.clear_all_memory)
                        attempts.append('refused')
                thread = threading.Thread(target=competing)
                thread.start()
                check.assertRaises(denied, db.clear_all_memory)
                thread.join()
                assert attempts == ['refused']
                check.assertRaises(denied, db.clear_all_memory)
                assert len(db.get_all()) == 1
                assert db.clear_all_memory() == 1
                db.save_local('second','reply',[])
                check.assertRaises(denied, db.clear_all_memory)
            assert len(db.get_all()) == 1
        """))
        cmd = [sys.executable, "-I", "-S", "-B", str(script), os.ttyname(slave),
               "expiry" if expiry else "responses"]
        with subprocess.Popen(cmd, stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=self.root, env={}, start_new_session=True) as child:
            try:
                previous = None
                for reply in (["timeout"] if expiry else ["wrong", "cancel", "approve", "replay"]):
                    data = b""
                    until = time.monotonic() + 6
                    while b"Enter to cancel" not in data:
                        if child.poll() is not None:
                            self.fail(child.communicate()[1].decode())
                        self.assertLess(time.monotonic(), until)
                        if select.select([master], [], [], 0.1)[0]:
                            data += os.read(master, 2048)
                    challenge = re.search(rb"Type (DELETE [0-9a-f]{8}) within", data).group(1)
                    if reply == "timeout":
                        break
                    if reply == "wrong":
                        time.sleep(0.15)
                    if reply == "approve":
                        previous = challenge
                    if reply == "replay":
                        self.assertNotEqual(previous, challenge)
                    answer = {"wrong": b"DELETE wrong", "cancel": b"", "approve": challenge,
                              "replay": previous}[reply]
                    os.write(master, answer + bytes([10]))
                _, error = child.communicate(timeout=36 if expiry else 6)
                self.assertEqual(child.returncode, 0, error.decode())
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=3)

    def test_pty_concurrent_wrong_cancel_approve_replay(self):
        self._terminal()

    def test_pty_real_expiration(self):
        self._terminal(expiry=True)

    def test_anonymous_restart_transport(self):
        src = self.root / "src"
        src.mkdir()
        (self.root / "friday").rename(src / "friday")
        driver = self.root / "memory_restart_child.py"
        shutil.copyfile(SOURCE.parents[1] / "tests" / driver.name, driver)
        entry = self.root / "main.py"
        entry.write_text(textwrap.dedent("""
            import sys
            from friday.memory import local as db
            print(db.DB)
            if sys.argv[1] == 'write':
                db.save_local("first", "reply", [])
            elif sys.argv[1] == 'delete':
                assert db.get_all()[0][1] == 'first'
                assert db.clear_all_memory() == 1
            else:
                assert db.get_all() == []
            raise SystemExit(0)
        """))
        paths = set()
        with tempfile.TemporaryFile(dir=self.root) as image:
            fd = image.fileno()
            for step in ("write", "delete", "verify"):
                result = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", str(driver), str(fd), str(entry), step],
                    cwd=self.root, env={"FRIDAY_TEST_MODE": "1"}, pass_fds=(fd,),
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                paths.add(result.stdout.strip())
                self.assertGreater(os.fstat(fd).st_size, 0)
        self.assertEqual(len(paths), 3)
        self.assertFalse((src / "friday/memory.db").exists())

    def test_concurrent_transactions(self):
        self.probe("""
            from concurrent.futures import ThreadPoolExecutor
            db.init_db()
            def worker(i):
                db.save_local(f'fact {i}', 'reply', [])
                db.set_preference(str(i), 'synthetic')
                assert db.get_all_preferences()[str(i)] == 'synthetic'
                assert db.get_all()
                assert db.delete_preference(str(i))
            with ThreadPoolExecutor(max_workers=12) as pool:
                list(pool.map(worker, range(36)))
            assert len(db.get_all()) == 36 and not db.get_all_preferences()
        """)

    def test_manager_import(self):
        for mode in ("test", "dry", "production"):
            with self.subTest(mode=mode):
                self.probe("""
                    from unittest.mock import MagicMock
                    for name in ('numpy', 'dotenv', 'friday.logger', 'friday.memory.records',
                                 'friday.memory.embedder', 'friday.memory.intelligence',
                                 'friday.memory.normalize', 'friday.runtime_mode',
                                 'friday.security.privacy_guard'):
                        sys.modules[name] = MagicMock()
                    with patch.object(db.sqlite3, 'connect', side_effect=AssertionError):
                        from friday.memory import memory_manager
                    assert not Path(db.DB).exists()
                    assert not storage.PRODUCTION.exists()
                """, mode)

    def test_refused_operations(self):
        self.probe("""
            db.save_local('keep','reply',[])
            db.set_preference('language','English')
            operations = (
                (db.delete_preference, ('language',)), (db.delete_memory_by_id, (1,)),
                (db.delete_memory_by_text, ('keep',)), (db.prune_memories_older_than, (1,)),
                (db.clear_all_memory, ()), (db.delete_all_memory_records, ()),
                (db.delete_all_entities, ()), (db.delete_all_links, ()),
                (db.soft_delete_records_by_source, (1,)), (db.soft_delete_records_by_content, ('keep',)),
                (db.update_memory_record_status, ('one','deleted')),
                (db.update_link_status, ('one','deleted')), (db.update_entity_status, ('one','deleted')),
            )
            with patch.object(consent, '_confirm', return_value=False) as prompt:
                for op, args in operations:
                    check.assertRaises(denied, op, *args)
                assert prompt.call_count == len(operations)
            assert len(db.get_all()) == 1
            assert db.get_all_preferences() == {'language':'English'}
        """, "production")

    def test_external(self):
        self.probe("""
            db.DB = str(sentinel)
            for op in (db.init_db, db.get_all, db.clear_all_memory,
                       lambda: db.delete_memory_by_id(1), lambda: db.save_local('a','b',[])):
                check.assertRaises(denied, op)
        """)

    def test_parent_alias(self):
        self.probe("""
            alias = storage.ROOT / 'alias'
            alias.symlink_to(sandbox, target_is_directory=True)
            for name in (alias / sentinel.name, storage.ROOT / '..' / sandbox.name / sentinel.name):
                db.DB = str(name)
                check.assertRaises(denied, db.init_db)
                check.assertRaises(denied, db.clear_all_memory)
        """)

    def test_links(self):
        self.probe("""
            path = Path(db.DB)
            path.symlink_to(sentinel)
            check.assertRaises(denied, db.init_db)
            check.assertRaises(denied, db.clear_all_memory)
            path.unlink()
            os.link(sentinel, path)
            check.assertRaises(denied, db.get_all)
            check.assertRaises(denied, db.clear_all_memory)
            path.unlink()
            db.init_db()
            for ext in ('-wal','-shm','-journal'):
                side = Path(db.DB + ext)
                side.symlink_to(sentinel)
                check.assertRaises(denied, db.clear_all_memory)
                side.unlink()
        """)

    def test_inherited(self):
        self.probe("""
            assert storage.ROOT != sandbox and not Path(db.DB).exists()
            assert not storage.PRODUCTION.exists()
            db.init_db()
            db.clear_all_memory()
            assert not storage.PRODUCTION.exists()
            os.environ['FRIDAY_TEST_STATE_ROOT'] = str(sandbox)
            check.assertRaises(denied, db.get_all)
        """, FRIDAY_TEST_STATE_ROOT=str(self.root), FRIDAY_DB=str(self.sentinel),
                   TMPDIR=str(self.root))

    def test_ambiguous(self):
        self.probe("", "production", reject=True, FRIDAY_TEST_STATE_ROOT=str(self.root))
        self.probe("", "production", reject=True, FRIDAY_DB=str(self.sentinel))

    def test_root_replacement(self):
        self.probe("""
            root = storage.ROOT
            moved = root.with_name(root.name + '-moved')
            root.rename(moved)
            root.mkdir(mode=0o700)
            try:
                check.assertRaises(denied, db.init_db)
                check.assertRaises(denied, db.clear_all_memory)
            finally:
                root.rmdir()
                moved.rename(root)
        """)

    def test_dry_flag_before_import(self):
        self.probe("""
            assert storage.MODE == "dry-run"
            assert not storage.PRODUCTION.exists()
            db.save_local("test","reply",[])
            assert db.clear_all_memory() == 1
        """, "production", flag="--dry-run")

    def test_child(self):
        self.probe("""
            # CHILD_BOUNDARY
            import subprocess
            db.save_local('parent','reply',[])
            child = sandbox / 'child.py'
            child.write_text(Path(__file__).read_text().split('# CHILD_BOUNDARY')[0] +
                "assert storage.MODE == 'test' and db.DB != sys.argv[1]\\n"
                "db.init_db()\\nassert db.clear_all_memory() == 0\\n")
            env = dict(os.environ)
            env.pop('FRIDAY_TEST_MODE')
            env.update(FRIDAY_DB=str(sentinel), FRIDAY_TEST_STATE_ROOT=str(sandbox))
            cmd = [sys.executable,'-I','-S','-B',str(child),db.DB]
            subprocess.run(cmd, env=env, check=True)
            check.assertRaises(denied, subprocess.run, cmd, env={})
            assert len(db.get_all()) == 1
        """)

    def test_dry(self):
        self.probe("""
            assert storage.MODE == 'dry-run'
            db.save_local('example','reply',[])
            assert db.clear_all_memory() == 1
            check.assertRaises(denied, consent.request, 'clear', (), db.DB)
            db.DB = str(storage.PRODUCTION)
            check.assertRaises(denied, db.clear_all_memory)
            assert not storage.PRODUCTION.exists()
        """, "dry")

    def test_no_test_authority(self):
        self.probe("""
            db.init_db()
            os.environ.pop('FRIDAY_TEST_MODE')
            check.assertRaises(denied, consent.request, 'clear', (), db.DB)
            check.assertRaises(denied, db.clear_memory_at_path, db.DB, 'fake')
            os.environ.pop('FRIDAY_DISPOSABLE_MODE')
            check.assertRaises(denied, db.get_all)
        """, FRIDAY_AUTHORIZE_PRODUCTION_DELETE="1", FRIDAY_PRODUCTION_DELETE_TOKEN="fake")

    def test_restart(self):
        self.probe("""
            assert not storage.PRODUCTION.exists()
            db.save_local('durable','reply',[])
            db.set_preference('language','English')
        """, "production")
        self.probe("""
            assert storage.MODE == 'production'
            assert db.get_all()[0][1] == 'durable'
            assert db.get_all_preferences()['language'] == 'English'
        """, "production")

    def test_single_use_and_cancel(self):
        self.probe("""
            db.save_local('first','reply',[])
            with patch.object(consent, '_confirm', side_effect=[True, False]) as prompt:
                assert db.clear_all_memory() == 1
                db.save_local('second','reply',[])
                check.assertRaises(denied, db.clear_all_memory)
                assert len(db.get_all()) == 1 and prompt.call_count == 2
            with patch.object(consent, '_confirm', return_value=True):
                use = consent.request('clear', (), db.DB)
                use('clear', (), db.DB)
                check.assertRaises(denied, use, 'clear', (), db.DB)
        """, "production", FRIDAY_AUTHORIZE_PRODUCTION_DELETE="1")

    def test_terminal_challenge(self):
        self.probe("""
            db.save_local('keep','reply',[])
            from unittest.mock import MagicMock
            tty = MagicMock()
            tty.tcgetpgrp.return_value = tty.getpgrp.return_value = 42
            tty.read.side_effect = [b'wrong', b'DELETE 12345678' + bytes([10])]
            with patch.object(consent,'os',tty), patch.object(consent.select,'select',return_value=([1],[],[])), patch.object(consent.secrets,'token_hex',return_value='12345678'):
                check.assertRaises(denied, db.delete_memory_by_id, 1)
                assert len(db.get_all()) == 1
                assert db.delete_memory_by_id(1)
                assert b'delete_memory_by_id' in tty.write.call_args.args[1]
                assert tty.close.call_count == 2
        """, "production")

    def test_wrong_scope(self):
        self.probe("""
            db.save_local('first','reply',[])
            with patch.object(consent, '_confirm', return_value=True):
                for action, target in [('clear', 1), ('delete_memory_by_id', 2)]:
                    use = consent.request(action, (('memory_id',target),), db.DB)
                    with patch.object(consent,'request',return_value=use):
                        check.assertRaises(denied, db.delete_memory_by_id, 1)
                    check.assertRaises(denied, use, action, (('memory_id',target),), db.DB)
            assert len(db.get_all()) == 1
        """, "production")

    def test_expiry(self):
        self.probe("""
            db.save_local('keep','reply',[])
            with patch.object(consent,'_confirm',return_value=True), \
                    patch.object(consent.time,'monotonic',side_effect=[1,32]):
                check.assertRaises(denied, db.clear_all_memory)
            assert len(db.get_all()) == 1
        """, "production")

    def test_correction_and_literal_target(self):
        self.probe("""
            db.save_local('100%_','reply',[])
            db.save_local('unrelated','reply',[])
            db.set_preference('language','English')
            db.set_preference('language','Hindi')
            assert db.get_all_preferences()['language'] == 'Hindi'
            with patch.object(consent,'_confirm',return_value=True):
                assert db.delete_memory_by_text('%_') == 1
                assert db.delete_preference('language')
            assert db.get_all()[0][1] == 'unrelated'
        """, "production")


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Run unoptimized with -I -S -B")
    result = unittest.main(verbosity=2, exit=False).result
    for name in ("_storage.py", "memory/_consent.py", "memory/local.py", "memory/memory_manager.py"):
        print(name, len(HITS.get(name, set())), "distinct lines executed")
    raise SystemExit(not result.wasSuccessful())
