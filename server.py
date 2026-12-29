#!/usr/bin/env python3
"""
FLICKSIDE (SoccerStars) Online Multiplayer Server
FastAPI + WebSocket relay, matchmaking (Quick Match), and Room Code lobby.

Run locally:
    pip install -r requirements.txt
    python server.py

Environment variables:
    HOST (default: 0.0.0.0)
    PORT (default: 8000)
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
import uvicorn

BASE_DIR = Path(__file__).resolve().parent
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
MAX_MSG_BYTES = 128_000  # allows compressed custom disc thumbnails (~40-60KB)
VALID_FORMS = {"diamond", "standard", "wall"}
VALID_TARGETS = {2, 3, 5}
RELAY_TYPES = {"go", "sh", "aim", "snap", "goal", "over", "emote", "profile", "rq", "bye"}

app = FastAPI(title="FLICKSIDE SoccerStars Multiplayer Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def clean_name(raw: Any, fallback: str = "Oyuncu") -> str:
    s = str(raw or "").strip()
    s = "".join(ch for ch in s if ch.isprintable())
    return (s[:18] or fallback)


def clean_look(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    if kind not in ("pattern", "flag", "image"):
        return None
    out: dict[str, Any] = {"kind": kind, "id": str(raw.get("id") or "")[:24]}
    if kind == "image":
        img = raw.get("img")
        if isinstance(img, str) and img.startswith("data:image/") and len(img) <= 95_000:
            out["img"] = img
        else:
            out["kind"] = "pattern"
            out["id"] = "crest"
    return out


def gen_code(existing: set[str], length: int = 5) -> str:
    for _ in range(100):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))
        if code not in existing:
            return code
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length + 1))


@dataclass
class Client:
    cid: str
    ws: WebSocket
    name: str = "Oyuncu"
    look: Optional[dict[str, Any]] = None
    room_code: Optional[str] = None
    role: Optional[str] = None  # "host" | "guest"
    form: str = "standard"
    target: int = 3
    connected_at: float = field(default_factory=time.time)

    async def send(self, payload: dict[str, Any]) -> bool:
        try:
            await self.ws.send_text(json.dumps(payload, separators=(",", ":")))
            return True
        except Exception:
            return False


@dataclass
class Room:
    code: str
    host: Client
    guest: Optional[Client] = None
    form: str = "standard"
    target: int = 3
    public: bool = True
    created_at: float = field(default_factory=time.time)

    def peer_of(self, client: Client) -> Optional[Client]:
        if client is self.host:
            return self.guest
        if client is self.guest:
            return self.host
        return None


class LobbyManager:
    def __init__(self) -> None:
        self.clients: dict[str, Client] = {}
        self.rooms: dict[str, Room] = {}
        self.quick_queue: list[Client] = []
        self.lock = asyncio.Lock()

    def public_rooms(self) -> list[dict[str, Any]]:
        now = time.time()
        items = []
        for r in self.rooms.values():
            if r.public and r.guest is None and r.host.cid in self.clients:
                items.append({
                    "code": r.code,
                    "host": r.host.name,
                    "form": r.form,
                    "target": r.target,
                    "age": int(max(0, now - r.created_at)),
                })
        items.sort(key=lambda x: x["age"])
        return items[:30]

    async def register(self, ws: WebSocket) -> Client:
        await ws.accept()
        cid = secrets.token_hex(8)
        client = Client(cid=cid, ws=ws)
        async with self.lock:
            self.clients[cid] = client
        await client.send({
            "t": "welcome",
            "online": len(self.clients),
            "rooms": self.public_rooms(),
        })
        return client

    async def detach(self, client: Client, notify_peer: bool = True, reason: str = "peer_left") -> None:
        peer_to_notify: Optional[Client] = None
        async with self.lock:
            self.quick_queue = [c for c in self.quick_queue if c.cid != client.cid]
            code = client.room_code
            if code and code in self.rooms:
                room = self.rooms[code]
                peer = room.peer_of(client)
                del self.rooms[code]
                if peer is not None:
                    peer.room_code = None
                    peer.role = None
                    if notify_peer:
                        peer_to_notify = peer
            client.room_code = None
            client.role = None
        if peer_to_notify is not None:
            await peer_to_notify.send({"t": reason})

    async def unregister(self, client: Client) -> None:
        await self.detach(client, notify_peer=True, reason="peer_left")
        async with self.lock:
            self.clients.pop(client.cid, None)

    async def create_room(self, client: Client, msg: dict[str, Any]) -> None:
        await self.detach(client, notify_peer=True, reason="peer_left")
        client.name = clean_name(msg.get("name"), "Mavi")
        client.look = clean_look(msg.get("look"))
        form = msg.get("form") if msg.get("form") in VALID_FORMS else "standard"
        target = int(msg.get("target") or 3)
        if target not in VALID_TARGETS:
            target = 3
        is_public = bool(msg.get("public", True))

        async with self.lock:
            code = gen_code(set(self.rooms.keys()))
            room = Room(code=code, host=client, form=form, target=target, public=is_public)
            self.rooms[code] = room
            client.room_code = code
            client.role = "host"
            client.form = form
            client.target = target

        await client.send({
            "t": "created",
            "code": code,
            "role": "host",
            "public": is_public,
            "online": len(self.clients),
        })

    async def join_room(self, client: Client, msg: dict[str, Any]) -> None:
        code = str(msg.get("code") or "").strip().upper()
        if not code:
            await client.send({"t": "err", "k": "onRoomNotFound"})
            return
        await self.detach(client, notify_peer=True, reason="peer_left")
        client.name = clean_name(msg.get("name"), "Kırmızı")
        client.look = clean_look(msg.get("look"))

        host_to_notify: Optional[Client] = None
        room_info: Optional[Room] = None
        err_key: Optional[str] = None

        async with self.lock:
            room = self.rooms.get(code)
            if room is None:
                err_key = "onRoomNotFound"
            elif room.guest is not None:
                err_key = "onRoomFull"
            elif room.host.cid == client.cid:
                err_key = "onRoomNotFound"
            else:
                room.guest = client
                client.room_code = code
                client.role = "guest"
                host_to_notify = room.host
                room_info = room

        if err_key:
            await client.send({"t": "err", "k": err_key})
            return

        assert host_to_notify is not None and room_info is not None
        await asyncio.gather(
            host_to_notify.send({
                "t": "paired",
                "code": room_info.code,
                "role": "host",
                "rivalName": client.name,
                "rivalLook": client.look,
                "form": room_info.form,
                "target": room_info.target,
            }),
            client.send({
                "t": "paired",
                "code": room_info.code,
                "role": "guest",
                "rivalName": host_to_notify.name,
                "rivalLook": host_to_notify.look,
                "form": room_info.form,
                "target": room_info.target,
            }),
        )

    async def quick_match(self, client: Client, msg: dict[str, Any]) -> None:
        await self.detach(client, notify_peer=True, reason="peer_left")
        client.name = clean_name(msg.get("name"), "Oyuncu")
        client.look = clean_look(msg.get("look"))
        form = msg.get("form") if msg.get("form") in VALID_FORMS else "standard"
        target = int(msg.get("target") or 3)
        if target not in VALID_TARGETS:
            target = 3
        client.form = form
        client.target = target

        paired_host: Optional[Client] = None
        paired_room: Optional[Room] = None

        async with self.lock:
            # Remove stale entries from queue
            self.quick_queue = [
                c for c in self.quick_queue
                if c.cid in self.clients and c.cid != client.cid and c.room_code is None
            ]
            if self.quick_queue:
                host = self.quick_queue.pop(0)
                code = gen_code(set(self.rooms.keys()))
                room = Room(code=code, host=host, guest=client, form=host.form, target=host.target, public=False)
                self.rooms[code] = room
                host.room_code = code
                host.role = "host"
                client.room_code = code
                client.role = "guest"
                paired_host = host
                paired_room = room
            else:
                # Also check if there is an open public waiting room
                open_pub = next(
                    (r for r in self.rooms.values()
                     if r.public and r.guest is None and r.host.cid in self.clients and r.host.cid != client.cid),
                    None,
                )
                if open_pub is not None:
                    open_pub.guest = client
                    client.room_code = open_pub.code
                    client.role = "guest"
                    paired_host = open_pub.host
                    paired_room = open_pub
                else:
                    self.quick_queue.append(client)

        if paired_host is not None and paired_room is not None:
            await asyncio.gather(
                paired_host.send({
                    "t": "paired",
                    "code": paired_room.code,
                    "role": "host",
                    "rivalName": client.name,
                    "rivalLook": client.look,
                    "form": paired_room.form,
                    "target": paired_room.target,
                }),
                client.send({
                    "t": "paired",
                    "code": paired_room.code,
                    "role": "guest",
                    "rivalName": paired_host.name,
                    "rivalLook": paired_host.look,
                    "form": paired_room.form,
                    "target": paired_room.target,
                }),
            )
        else:
            await client.send({
                "t": "queued",
                "online": len(self.clients),
                "waiting": len(self.quick_queue),
            })

    async def relay(self, client: Client, msg: dict[str, Any]) -> None:
        mtype = msg.get("t")
        if mtype == "bye":
            await self.detach(client, notify_peer=True, reason="bye")
            return
        peer: Optional[Client] = None
        async with self.lock:
            code = client.room_code
            if code and code in self.rooms:
                peer = self.rooms[code].peer_of(client)
        if peer is not None:
            await peer.send(msg)

    async def handle_message(self, client: Client, raw: str) -> None:
        if len(raw.encode("utf-8", errors="ignore")) > MAX_MSG_BYTES:
            return
        try:
            msg = json.loads(raw)
        except Exception:
            return
        if not isinstance(msg, dict):
            return
        t = msg.get("t")
        if not isinstance(t, str):
            return

        if t == "ping":
            await client.send({"t": "pong", "ts": msg.get("ts"), "online": len(self.clients)})
        elif t == "list":
            await client.send({"t": "rooms", "rooms": self.public_rooms(), "online": len(self.clients)})
        elif t == "create":
            await self.create_room(client, msg)
        elif t == "join":
            await self.join_room(client, msg)
        elif t == "quick":
            await self.quick_match(client, msg)
        elif t == "cancel":
            await self.detach(client, notify_peer=True, reason="peer_left")
            await client.send({"t": "cancelled", "rooms": self.public_rooms(), "online": len(self.clients)})
        elif t in RELAY_TYPES:
            await self.relay(client, msg)


lobby = LobbyManager()


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(
        BASE_DIR / "index.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/manifest.json")
async def serve_manifest() -> FileResponse:
    return FileResponse(
        BASE_DIR / "manifest.json",
        media_type="application/manifest+json; charset=utf-8",
    )


@app.get("/api/health")
async def api_health() -> JSONResponse:
    return JSONResponse({
        "ok": True,
        "mode": "ws",
        "online": len(lobby.clients),
        "rooms": len(lobby.public_rooms()),
    })


@app.get("/api/rooms")
async def api_rooms() -> JSONResponse:
    return JSONResponse({
        "online": len(lobby.clients),
        "rooms": lobby.public_rooms(),
    })


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    client = await lobby.register(ws)
    try:
        while True:
            raw = await ws.receive_text()
            await lobby.handle_message(client, raw)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await lobby.unregister(client)


if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    print(f"FLICKSIDE SoccerStars Multiplayer Server -> http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")
