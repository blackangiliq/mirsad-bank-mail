"""تخزين السجلات المشفرة وتجربة منفصلة لشرح سلامة البيانات."""

import ctypes
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def windows_key(data, protect):
    """Use Windows DPAPI under the current user account, with no prompts."""
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    output = Blob()
    api = ctypes.windll.crypt32
    operation = api.CryptProtectData if protect else api.CryptUnprotectData
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(output.ptr, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(output.ptr))


def load_key(path, database):
    if path.exists():
        saved = path.read_bytes()
        return windows_key(saved, False) if os.name == "nt" else saved
    if database.exists() and database.stat().st_size:
        raise RuntimeError("Missing data/secret.key. Restore it together with its original database.")
    key = AESGCM.generate_key(bit_length=256)
    saved = windows_key(key, True) if os.name == "nt" else key
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
        out.write(saved)
    return key


def encode(scan):
    return json.dumps(scan, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Vault:
    """Only the row ID, nonce and authenticated ciphertext go into SQLite."""
    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = folder / "mirsad.db"
        self.aes = AESGCM(load_key(folder / "secret.key", self.db))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS scans (
                          id INTEGER PRIMARY KEY AUTOINCREMENT,
                          nonce BLOB UNIQUE NOT NULL, ciphertext BLOB NOT NULL)""")

    @staticmethod
    def aad(number):
        # Bind every encrypted report to its own row.
        return f"mirsad-v1/{number}".encode("ascii")

    def save(self, report):
        scan = dict(report, created=datetime.now().strftime("%Y-%m-%d %H:%M"))
        nonce = os.urandom(12)
        with closing(sqlite3.connect(self.db)) as db, db:
            cursor = db.execute("INSERT INTO scans(nonce,ciphertext) VALUES (?,?)", (nonce, b""))
            number = cursor.lastrowid
            encrypted = self.aes.encrypt(nonce, encode(scan), self.aad(number))
            db.execute("UPDATE scans SET ciphertext=? WHERE id=?", (encrypted, number))
        return dict(scan, id=number, nonce=nonce.hex(), ciphertext=encrypted[:32].hex())

    def decrypt(self, row):
        number, nonce, encrypted = row
        if len(nonce) != 12:
            raise InvalidTag
        plain = self.aes.decrypt(nonce, encrypted, self.aad(number))
        return dict(json.loads(plain), id=number, nonce=nonce.hex(), ciphertext=encrypted[:32].hex())

    def get(self, number):
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT id,nonce,ciphertext FROM scans WHERE id=?", (number,)).fetchone()
        if not row:
            raise LookupError
        return self.decrypt(row)

    def history(self):
        items, damaged = [], 0
        with closing(sqlite3.connect(self.db)) as db:
            for row in db.execute("SELECT id,nonce,ciphertext FROM scans ORDER BY id DESC"):
                try:
                    scan = self.decrypt(row)
                except (InvalidTag, TypeError):
                    damaged += 1
                    continue
                items.append({k: scan[k] for k in ("id", "created", "subject", "sender", "score", "level")})
        return dict(items=items, damaged=damaged)

    def delete(self, number):
        with closing(sqlite3.connect(self.db)) as db, db:
            if not db.execute("DELETE FROM scans WHERE id=?", (number,)).rowcount:
                raise LookupError


def chaotic_mix(length):
    """تجربة بحثية فقط. نحتفظ بالترتيب والقناع داخل الذاكرة لعكس العملية."""
    order = list(range(length))
    # A fresh starting value in (0, 1). AES keys always come from AESGCM.
    x = (1 + secrets.randbelow(2**52 - 1)) / 2**52
    for i in range(length - 1, 0, -1):
        x = 3.99 * x * (1 - x)
        j = int(x * (i + 1))
        order[i], order[j] = order[j], order[i]
    mask = bytearray(length)
    for i in range(length):
        x = 3.99 * x * (1 - x)
        mask[i] = int(256 * x)
    return order, mask


def experiment(scan, chaos, tamper):
    """Use a disposable key and copy. The lab has no database write access."""
    original = encode({k: v for k, v in scan.items() if k not in ("id", "nonce", "ciphertext")})
    box = AESGCM(AESGCM.generate_key(bit_length=256))
    nonce = os.urandom(12)
    start = time.perf_counter()
    data = original
    if chaos:
        order, mask = chaotic_mix(len(data))
        data = bytes(original[position] ^ mask[i] for i, position in enumerate(order))
    sample = bytearray(box.encrypt(nonce, data, b"mirsad-lab"))
    if tamper:
        sample[0] ^= 1
    try:
        restored = box.decrypt(nonce, bytes(sample), b"mirsad-lab")
        if chaos:
            unmixed = bytearray(len(restored))
            for i, position in enumerate(order):
                unmixed[position] = restored[i] ^ mask[i]
            restored = bytes(unmixed)
        verified = restored == original
    except InvalidTag:
        verified = False
    elapsed = (time.perf_counter() - start) * 1000
    return dict(ciphertext=sample[:32].hex(), nonce=nonce.hex(), verified=verified,
                size=len(original), elapsed_ms=round(elapsed, 3),
                shuffled=data[:32].hex() if chaos else None)
