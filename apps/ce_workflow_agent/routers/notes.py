"""Ghi chú cá nhân (/notes)."""
from fastapi import APIRouter
from urllib.parse import urlencode
from fastapi import Request, Depends, Form
from fastapi.responses import RedirectResponse
from services import service_notes as notesvc
from web_core import (
    flash,
    render,
    require_login,
)
router = APIRouter()


@router.get("/notes")
async def notes_page(
    request: Request,
    q: str = "",
    note_id: str = "",
    user: str = Depends(require_login),
):
    notes = []
    note = None
    try:
        notes = notesvc.search_notes(user, q)
        if note_id:
            note = notesvc.get_note(user, note_id)
            if not note:
                flash(request, "Không tìm thấy note cần mở.", "error")
    except notesvc.NotesError as exc:
        flash(request, str(exc), "error")
    return render(
        request,
        "notes.html",
        section="notes",
        q=q,
        notes=notes,
        note=note,
    )

@router.post("/notes/save")
async def notes_save(
    request: Request,
    title: str = Form(...),
    body: str = Form(""),
    note_id: str = Form(""),
    q: str = Form(""),
    user: str = Depends(require_login),
):
    try:
        note = notesvc.save_note(user, title, body, note_id or None)
        flash(request, "Đã lưu note.")
        params = {"note_id": note["id"]}
        if q.strip():
            params["q"] = q.strip()
        return RedirectResponse(url=f"/notes?{urlencode(params)}", status_code=303)
    except notesvc.NotesError as exc:
        flash(request, str(exc), "error")
        params = {"note_id": note_id} if note_id else {}
        if q.strip():
            params["q"] = q.strip()
        query = f"?{urlencode(params)}" if params else ""
        return RedirectResponse(url=f"/notes{query}", status_code=303)
