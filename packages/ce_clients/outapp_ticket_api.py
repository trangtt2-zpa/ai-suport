#!/usr/bin/env python3
"""Out-App Ticket API CLI — Zalopay CE Team.

Wraps two services:
- owl-out-app-ticket-core (CS-facing, base path /out-app-ticket-core): Session cookie auth
  via master-tool. Used to create tickets, read detail, and approve/reject.
- owl-out-app-ticket (BFF, base path /submit): no application-layer auth (network-protected
  only) — used only to check hash-link status from the "user" side. Everything else on this
  BFF (verify-phone/send-otp/verify-otp/upload-file/submit-ticket) is deliberately NOT wrapped
  here; that step stays a manual human action (see CLAUDE.md).

This is the direct-API automation mode for TC-07 — no visible window, fastest, but opaque.
The alternative "browser" mode (browser_outapp.py) drives a real visible Chromium window
instead. Both modes coexist; the UI lets the operator pick which one to run each time.
"""

import os
import sys
import json
import argparse
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path


def load_env():
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip()
                if key not in os.environ:
                    os.environ[key] = value


load_env()

OUTAPP_TICKET_CORE_URL = os.getenv("OUTAPP_TICKET_CORE_URL", "").rstrip("/")
OUTAPP_TICKET_BFF_URL = os.getenv("OUTAPP_TICKET_BFF_URL", "").rstrip("/")
OUTAPP_TICKET_SESSION_TOKEN = os.getenv("OUTAPP_TICKET_SESSION_TOKEN", "")


class OutAppTicketError(Exception):
    pass


def _call(base_url, method, path, params=None, body=None, session=False):
    url = f"{base_url}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if session:
        headers["Cookie"] = f"user_token={OUTAPP_TICKET_SESSION_TOKEN}"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise OutAppTicketError(f"HTTP {e.code}: {detail[:500]}") from None


# ── Core operations (owl-out-app-ticket-core, Session cookie) ──────────────

def create_ticket(user_id, request_type, notes=""):
    body = {"userId": user_id, "requestType": request_type, "notes": notes}
    return _call(OUTAPP_TICKET_CORE_URL, "POST", "/out-app-ticket-core/api/ticket/create",
                 body=body, session=True)


def get_detail(ticket_id):
    return _call(OUTAPP_TICKET_CORE_URL, "GET", "/out-app-ticket-core/api/ticket/detail",
                 params={"ticketId": ticket_id}, session=True)


def approve_ticket(ticket_id):
    body = {"ticketId": ticket_id, "action": "approve"}
    return _call(OUTAPP_TICKET_CORE_URL, "POST", "/out-app-ticket-core/api/ticket/update",
                 body=body, session=True)


# ── BFF operation (owl-out-app-ticket, no auth) ─────────────────────────────

def check_link(hash_link):
    return _call(OUTAPP_TICKET_BFF_URL, "GET", "/submit/api/check-link",
                 params={"id": hash_link})


# ── CLI ─────────────────────────────────────────────────────────────────────

def ok(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def err(msg):
    print(json.dumps({"error": msg}, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)


def cmd_create_ticket(args):
    try:
        ok(create_ticket(args.user_id, args.request_type, notes=args.notes))
    except OutAppTicketError as e:
        err(str(e))


def cmd_get_detail(args):
    try:
        ok(get_detail(args.ticket_id))
    except OutAppTicketError as e:
        err(str(e))


def cmd_approve(args):
    try:
        ok(approve_ticket(args.ticket_id))
    except OutAppTicketError as e:
        err(str(e))


def cmd_check_link(args):
    try:
        ok(check_link(args.hash_link))
    except OutAppTicketError as e:
        err(str(e))


def main():
    if not OUTAPP_TICKET_SESSION_TOKEN:
        err("OUTAPP_TICKET_SESSION_TOKEN chưa được set. Thêm vào file .env.")

    p = argparse.ArgumentParser(description="Out-App Ticket API CLI — Zalopay CE")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("create-ticket")
    sp.add_argument("--user-id", required=True)
    sp.add_argument("--request-type", required=True,
                     help="RESET_PIN, PHONE_RECYCLING, ACCOUNT_REGISTER, LIQUIDATE_BALANCE, "
                          "CLOSE_ACCOUNT, TRUST_CARD, IDENTITY_VERIFICATION")
    sp.add_argument("--notes", default="")

    sp = sub.add_parser("get-detail")
    sp.add_argument("--ticket-id", required=True)

    sp = sub.add_parser("approve")
    sp.add_argument("--ticket-id", required=True)

    sp = sub.add_parser("check-link")
    sp.add_argument("--hash-link", required=True)

    args = p.parse_args()

    {
        "create-ticket": cmd_create_ticket,
        "get-detail": cmd_get_detail,
        "approve": cmd_approve,
        "check-link": cmd_check_link,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
