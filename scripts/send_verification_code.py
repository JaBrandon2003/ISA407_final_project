#!/usr/bin/env python3
"""独立脚本：通过 QQ 邮箱 SMTP 发送 6 位邮箱验证码。

用法（在项目根目录执行）：
    python3 scripts/send_verification_code.py --to someone@example.com --from 123456@qq.com

发件邮箱与授权码也可以通过环境变量提供：
    QQ_EMAIL=123456@qq.com QQ_AUTH_CODE=xxxxxxxx python3 scripts/send_verification_code.py --to ...

注意：QQ 邮箱授权码不是登录密码，需要在 QQ 邮箱“设置 → 账户 → POP3/SMTP 服务”中生成。
"""

from __future__ import annotations

import argparse
import os
import secrets
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUTH_CODE_FILE = ROOT / "qq邮箱授权码.txt"
DEFAULT_SENDER = "2659827073@qq.com"


def read_auth_code(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"授权码文件不存在: {path}")
    code = path.read_text(encoding="utf-8").strip()
    if not code:
        raise SystemExit(f"授权码文件为空: {path}")
    return code


def generate_code(length: int = 6) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def build_message(sender: str, sender_name: str, to: str, code: str, minutes: int) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"校园助手验证码：{code}"
    msg["From"] = formataddr((sender_name, sender))
    msg["To"] = to
    msg.set_content(
        f"你的验证码是：{code}\n\n"
        f"该验证码 {minutes} 分钟内有效，请勿转发给他人。\n"
        "如果这不是你本人的操作，请忽略本邮件。"
    )
    msg.add_alternative(
        f"""\
<html>
  <body style="font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif; color: #1f2328;">
    <p>你的验证码是：</p>
    <p style="font-size: 28px; font-weight: 700; letter-spacing: 6px; color: #2563eb;">{code}</p>
    <p style="color: #57606a;">该验证码 {minutes} 分钟内有效，请勿转发给他人。</p>
    <p style="color: #8b949e; font-size: 12px;">如果这不是你本人的操作，请忽略本邮件。</p>
  </body>
</html>""",
        subtype="html",
    )
    return msg


def send_mail(
    sender: str,
    auth_code: str,
    to: str,
    code: str,
    *,
    host: str,
    port: int,
    sender_name: str,
    minutes: int,
) -> None:
    msg = build_message(sender, sender_name, to, code, minutes)
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(host, port, context=context, timeout=25) as server:
        server.login(sender, auth_code)
        server.send_message(msg)


def main() -> int:
    parser = argparse.ArgumentParser(description="通过 QQ 邮箱发送 6 位验证码")
    parser.add_argument("--to", required=True, help="收件人邮箱")
    parser.add_argument(
        "--from",
        dest="sender",
        default=os.getenv("QQ_EMAIL", DEFAULT_SENDER),
        help=f"发件 QQ 邮箱（默认 {DEFAULT_SENDER}），也可用 QQ_EMAIL 环境变量",
    )
    parser.add_argument(
        "--auth-code",
        default=os.getenv("QQ_AUTH_CODE", ""),
        help="QQ 邮箱授权码，默认读取项目根目录的 qq邮箱授权码.txt",
    )
    parser.add_argument(
        "--auth-code-file",
        default=str(DEFAULT_AUTH_CODE_FILE),
        help=f"授权码文件路径（默认 {DEFAULT_AUTH_CODE_FILE}）",
    )
    parser.add_argument("--sender-name", default="校园助手", help="发件人显示名称")
    parser.add_argument("--minutes", type=int, default=10, help="验证码有效期（分钟）")
    parser.add_argument("--host", default="smtp.qq.com", help="SMTP 服务器")
    parser.add_argument("--port", type=int, default=465, help="SMTP SSL 端口")
    parser.add_argument("--code", default="", help="指定验证码（便于本地联调，默认随机生成）")
    args = parser.parse_args()

    if not args.sender:
        parser.error("缺少发件邮箱：请用 --from 或环境变量 QQ_EMAIL 指定完整 QQ 邮箱地址")

    auth_code = args.auth_code or read_auth_code(Path(args.auth_code_file))
    code = args.code or generate_code(6)

    try:
        send_mail(
            args.sender,
            auth_code,
            args.to,
            code,
            host=args.host,
            port=args.port,
            sender_name=args.sender_name,
            minutes=args.minutes,
        )
    except smtplib.SMTPAuthenticationError as exc:
        print(f"发送失败：SMTP 认证未通过（检查授权码与发件邮箱是否匹配）：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - 脚本需要把失败原因打印出来
        print(f"发送失败：{exc}", file=sys.stderr)
        return 1

    print(f"已发送验证码 {code} 至 {args.to}（发件人 {args.sender}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
