from __future__ import annotations

import hashlib
import hmac
import time
from datetime import timedelta
from math import ceil

from flask import current_app, session

from database import db
from services.common_service import _utcnow
from utils.auth import login

LOGIN_MAX_FAILS = 5
LOGIN_LOCK_SECONDS = 300
_next_login_cleanup = 0.0


def authenticate(username, password, remote_addr):
    key_input = f"{remote_addr or ''}\0{username.casefold()}".encode()
    secret = current_app.secret_key
    key_hash = hmac.new(secret.encode() if isinstance(secret, str) else secret, key_input, hashlib.sha256).hexdigest()
    _prune_login_attempts()
    with db.transaction() as tx:
        lock = tx.scalar("""
            SET NOCOUNT ON;
            IF @@TRANCOUNT=0 BEGIN TRAN;
            DECLARE @resource nvarchar(255)=?, @result int;
            EXEC @result=sys.sp_getapplock @Resource=@resource,@LockMode='Exclusive',
                 @LockOwner='Transaction',@LockTimeout=5000,@DbPrincipal='public';
            SELECT @result;
        """, (f"login:{key_hash}",))
        if lock is None or lock < 0:
            return None, 1
        _, rows = tx.query(
            "SELECT Attempts,ExpiresAt FROM LoginThrottle WITH (UPDLOCK,ROWLOCK) WHERE KeyHash=?",
            (key_hash,),
        )
        now = _utcnow()
        live = bool(rows and rows[0][1] > now)
        attempts = rows[0][0] if live else 0
        if attempts >= LOGIN_MAX_FAILS:
            return None, ceil((rows[0][1] - now).total_seconds())
        user = login(username, password, database=tx)
        if user:
            if rows:
                tx.execute("DELETE FROM LoginThrottle WHERE KeyHash=?", (key_hash,))
            return user, 0
        expires_at = _utcnow() + timedelta(seconds=LOGIN_LOCK_SECONDS)
        if rows:
            tx.execute("UPDATE LoginThrottle SET Attempts=?,ExpiresAt=? WHERE KeyHash=?",
                       (attempts + 1, expires_at, key_hash))
        else:
            tx.execute("INSERT INTO LoginThrottle(KeyHash,Attempts,ExpiresAt) VALUES(?,?,?)",
                       (key_hash, 1, expires_at))
    return None, 0


def _prune_login_attempts():
    global _next_login_cleanup
    now = time.monotonic()
    if now < _next_login_cleanup:
        return
    _next_login_cleanup = now + 60
    try:
        db.execute("DELETE TOP (500) FROM LoginThrottle WHERE ExpiresAt<=SYSUTCDATETIME()")
    except Exception:
        current_app.logger.exception("Could not prune expired login attempts")


def _otp_hash(code, manv, requester):
    payload = f"{requester}:{manv}:{code}".encode()
    return hmac.new(current_app.secret_key.encode(), payload, hashlib.sha256).hexdigest()

def _otp_can_send(manv):
    return not db.scalar(
        "SELECT COUNT(*) FROM TaiKhoanOTP WHERE MaNV=? AND SentAt>DATEADD(second,-30,SYSUTCDATETIME())",
        (manv,),
    )

def _otp_put(manv, code, channel):
    requester = session["user"]["user"]
    sent_at = _utcnow()
    code_hash = _otp_hash(code, manv, requester)
    db.execute(
        "IF EXISTS(SELECT 1 FROM TaiKhoanOTP WHERE MaNV=?) UPDATE TaiKhoanOTP SET RequestedBy=?,Channel=?,CodeHash=?,SentAt=?,ExpiresAt=?,Attempts=0 WHERE MaNV=? ELSE INSERT INTO TaiKhoanOTP(MaNV,RequestedBy,Channel,CodeHash,SentAt,ExpiresAt,Attempts) VALUES(?,?,?,?,?,?,0)",
        (
            manv,
            requester,
            channel,
            code_hash,
            sent_at,
            sent_at + timedelta(minutes=5),
            manv,
            manv,
            requester,
            channel,
            code_hash,
            sent_at,
            sent_at + timedelta(minutes=5),
        ),
    )

def _otp_get(manv):
    rows = db.query(
        "SELECT RequestedBy,Channel,CodeHash,ExpiresAt,Attempts FROM TaiKhoanOTP WHERE MaNV=?",
        (manv,),
    )[1]
    if not rows or rows[0][0] != session["user"]["user"]:
        return None
    row = rows[0]
    return {
        "manv": str(manv),
        "channel": row[1],
        "hash": row[2].strip(),
        "expires": row[3],
        "attempts": row[4],
    }

def _otp_fail(manv):
    db.execute(
        "UPDATE TaiKhoanOTP SET Attempts=Attempts+1 WHERE MaNV=? AND RequestedBy=?",
        (manv, session["user"]["user"]),
    )

def _otp_clear(manv):
    db.execute(
        "DELETE FROM TaiKhoanOTP WHERE MaNV=? AND RequestedBy=?",
        (manv, session["user"]["user"]),
    )
