"""CLI operacional: bootstrap (admin + seeds), importação de clientes.

Uso:
  python -m app.cli bootstrap [--clients caminho/Clientes.xlsx]
  python -m app.cli import-clients caminho/Clientes.xlsx
  python -m app.cli create-user email
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.logging import setup_logging
from app.core.security import hash_password
from app.models import User
from app.services import import_service, seed_service


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nfse")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap")
    b.add_argument("--clients", type=Path)
    i = sub.add_parser("import-clients")
    i.add_argument("path", type=Path)
    u = sub.add_parser("create-user")
    u.add_argument("email")
    rp = sub.add_parser("reset-password", help="redefine a senha de um usuário (interativo)")
    rp.add_argument("email")
    args = parser.parse_args(argv)
    setup_logging(get_settings().log_dir)

    with SessionLocal() as db:
        if args.cmd == "bootstrap":
            seed_service.ensure_admin(db)
            issuer = seed_service.ensure_default_issuer(db)
            if args.clients and args.clients.is_file():
                print(
                    json.dumps(
                        import_service.import_clients(db, args.clients.read_bytes(), issuer=issuer).as_dict(),
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            print(json.dumps(seed_service.seed_reference(db), ensure_ascii=False))
        elif args.cmd == "import-clients":
            issuer = seed_service.ensure_default_issuer(db)
            print(
                json.dumps(
                    import_service.import_clients(db, args.path.read_bytes(), issuer=issuer).as_dict(),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            seed_service.seed_reference(db)
        elif args.cmd == "reset-password":
            user = db.query(User).filter_by(email=args.email.lower().strip()).first()
            if user is None:
                print("Usuário não encontrado.", file=sys.stderr)
                return 1
            pwd = getpass.getpass("Nova senha (mín. 10 caracteres): ")
            if pwd != getpass.getpass("Confirme a nova senha: "):
                print("As senhas não conferem.", file=sys.stderr)
                return 1
            if len(pwd) < 10:
                print("Senha muito curta (mínimo 10 caracteres).", file=sys.stderr)
                return 1
            user.password_hash = hash_password(pwd)
            db.commit()
            print("Senha redefinida.")
        elif args.cmd == "create-user":
            pwd = getpass.getpass("Senha (mín. 10 caracteres): ")
            if len(pwd) < 10:
                print("Senha muito curta.", file=sys.stderr)
                return 1
            db.add(User(email=args.email.lower().strip(), password_hash=hash_password(pwd)))
            db.commit()
            print("Usuário criado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
