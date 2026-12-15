import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import hashes


MAX_SIGNATURE_SIZE = 512 * 1024


def verify_document(data, signature):
    trust = os.environ.get('CONTRACT_SIGNATURE_CA_FILE')
    if not trust or not Path(trust).is_file():
        raise ValueError('Máy chủ chưa cấu hình bộ chứng thư tin cậy để xác minh chữ ký số.')
    if not signature or len(signature) > MAX_SIGNATURE_SIZE:
        raise ValueError('Tệp chữ ký CMS .p7s phải có dung lượng tối đa 512 KB.')
    with TemporaryDirectory() as directory:
        root = Path(directory)
        original, envelope, verified, signers = (root / name for name in ('data', 'signature', 'verified', 'certs'))
        original.write_bytes(data)
        envelope.write_bytes(signature)
        try:
            result = subprocess.run([
                os.environ.get('CONTRACT_OPENSSL', 'openssl'), 'cms', '-verify', '-binary',
                '-inform', 'DER', '-in', str(envelope), '-content', str(original),
                '-CAfile', str(Path(trust).resolve()), '-no-CApath', '-no-CAstore', '-auth_level', '2',
                '-purpose', 'any', '-signer', str(signers), '-out', str(verified),
            ], capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError('Không chạy được OpenSSL 3 trên máy chủ.') from error
        if result.returncode or verified.read_bytes() != data:
            raise ValueError('Chữ ký không khớp tài liệu hoặc chứng thư không được tin cậy.')
        certs = x509.load_pem_x509_certificates(signers.read_bytes())
    details = []
    for cert in certs:
        try:
            usage = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        except x509.ExtensionNotFound as error:
            raise ValueError('Chứng thư không khai báo mục đích ký tài liệu.') from error
        if not (usage.digital_signature or usage.content_commitment):
            raise ValueError('Chứng thư không cho phép ký tài liệu.')
        details.append(f'{cert.subject.rfc4514_string()} · SHA-256 {cert.fingerprint(hashes.SHA256()).hex()}')
    if not details:
        raise ValueError('Không tìm thấy chứng thư của người ký.')
    return hashlib.sha256(data).hexdigest(), '\n'.join(details)


def save_verification(tx, file_id, signature, verification, actor):
    digest, certs = verification
    tx.execute("""UPDATE XacMinhTepHopDong SET ChuKy=?,MaBam=?,ChungThu=?,NguoiXacMinh=?,
                  XacMinhLuc=SYSUTCDATETIME() WHERE MaTep=?;
                  IF @@ROWCOUNT=0 INSERT INTO XacMinhTepHopDong(MaTep,ChuKy,MaBam,ChungThu,NguoiXacMinh)
                  VALUES(?,?,?,?,?)""", (signature,digest,certs,actor,file_id,file_id,signature,digest,certs,actor))
