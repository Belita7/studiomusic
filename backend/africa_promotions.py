"""Publicidade e promoções da Africa Music.

Os pedidos nunca ficam ativos por simples retorno do navegador: apenas a
aprovação administrativa ativa uma campanha. Os preços são definidos pelo admin.
"""
import os
import jwt
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from urllib.parse import urlparse
from database import get_connection, get_user_by_id

router = APIRouter(tags=["Africa Music - Promoções e publicidade"])

PROMO_DURATIONS = (7, 15, 30)
PROMO_KINDS = {"track", "album", "artist"}
PAYMENT_METHODS = {"bank_transfer", "multicaixa_express", "unifi_transfer", "usdc"}

def _user(authorization: Optional[str] = Header(default=None, alias="Authorization")):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Inicia sessão para continuar.")
    try:
        payload = jwt.decode(authorization[7:].strip(), os.getenv("JWT_SECRET_KEY", ""), algorithms=["HS256"])
        uid = int(payload.get("user_id") or payload.get("sub"))
    except Exception:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    user = get_user_by_id(uid)
    if not user or not user.get("is_active", 1):
        raise HTTPException(status_code=401, detail="Conta inativa ou inexistente.")
    return user

def _admin(user=Depends(_user)):
    if not bool(user.get("is_admin", 0)):
        raise HTTPException(status_code=403, detail="Acesso restrito ao administrador.")
    return user

def init_africa_promo_schema():
    with get_connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS africa_promo_prices (
            kind TEXT NOT NULL, duration_days INTEGER NOT NULL, price_aoa NUMERIC(14,2) NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL, PRIMARY KEY(kind, duration_days))""")
        db.execute("""CREATE TABLE IF NOT EXISTS africa_promo_orders (
            id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind TEXT NOT NULL, target_id TEXT NOT NULL, target_label TEXT NOT NULL,
            duration_days INTEGER NOT NULL, amount NUMERIC(14,2) NOT NULL,
            currency TEXT NOT NULL DEFAULT 'AOA', payment_method TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', starts_at TEXT, ends_at TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS africa_ads (
            id BIGSERIAL PRIMARY KEY, advertiser TEXT NOT NULL, title TEXT NOT NULL,
            image_url TEXT NOT NULL, target_url TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            starts_at TEXT, ends_at TEXT, impressions BIGINT NOT NULL DEFAULT 0,
            clicks BIGINT NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_africa_promo_active ON africa_promo_orders(status, ends_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_africa_ads_active ON africa_ads(status, ends_at)")
        db.execute("""CREATE TABLE IF NOT EXISTS site_promo_videos (
            id BIGSERIAL PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            video_url TEXT NOT NULL, sort_order INTEGER NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT TRUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_site_promo_videos_active ON site_promo_videos(is_active, sort_order, id)")
        now = datetime.utcnow().isoformat()
        for kind in PROMO_KINDS:
            for days in PROMO_DURATIONS:
                db.execute("""INSERT INTO africa_promo_prices(kind,duration_days,price_aoa,updated_at)
                    VALUES(?,?,0,?) ON CONFLICT(kind,duration_days) DO NOTHING""", (kind, days, now))

class PromoOrderCreate(BaseModel):
    kind: str
    target_id: str = Field(min_length=1, max_length=100)
    duration_days: int
    payment_method: str
class PromoPriceUpdate(BaseModel):
    prices: list[dict]
class PromoVideoCreate(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=600)
    video_url: str = Field(min_length=10, max_length=1000)
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True

class AdCreate(BaseModel):
    advertiser: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=2, max_length=180)
    image_url: str = Field(min_length=8, max_length=1000)
    target_url: str = Field(min_length=8, max_length=1000)

def _payment_methods():
    methods = []
    if os.getenv("P2P_BANK_DETAILS", "").strip():
        methods.append({"id":"bank_transfer","label":"Transferência bancária","details":os.getenv("P2P_BANK_DETAILS","").strip(),"currency":"AOA"})
    if os.getenv("P2P_MULTICAIXA_DETAILS", "").strip():
        methods.append({"id":"multicaixa_express","label":"Multicaixa Express","details":os.getenv("P2P_MULTICAIXA_DETAILS","").strip(),"currency":"AOA"})
    try: usd_rate = float(os.getenv("P2P_USD_AOA_RATE","0") or 0)
    except Exception: usd_rate = 0
    if os.getenv("P2P_UNIFI_DETAILS","").strip() and usd_rate > 0:
        methods.append({"id":"unifi_transfer","label":"Transferência UniFi","details":os.getenv("P2P_UNIFI_DETAILS","").strip(),"currency":"USD","aoa_per_usd":str(usd_rate)})
    try: usdc_rate = float(os.getenv("P2P_USDC_AOA_RATE","0") or 0)
    except Exception: usdc_rate = 0
    if os.getenv("P2P_USDC_WALLET_ADDRESS","").strip() and os.getenv("P2P_USDC_NETWORK","").strip() and usdc_rate > 0:
        methods.append({"id":"usdc","label":"USDC","details":"Enviar apenas USDC na rede configurada.","currency":"USDC","network":os.getenv("P2P_USDC_NETWORK","").strip(),"wallet_address":os.getenv("P2P_USDC_WALLET_ADDRESS","").strip(),"aoa_per_usdc":str(usdc_rate)})
    return methods

def _target_owned(db, user_id, kind, target_id):
    if kind == "artist":
        return db.execute("SELECT artist_name FROM artist_profiles WHERE user_id=?",(user_id,)).fetchone()
    if kind == "track":
        return db.execute("SELECT title AS label FROM artist_tracks WHERE id=? AND user_id=? AND status='approved'",(target_id,user_id)).fetchone()
    if kind == "album":
        return db.execute("SELECT album_title AS label FROM artist_albums WHERE id=? AND user_id=?",(target_id,user_id)).fetchone()
    return None

@router.get("/api/africa/promotions/prices")
def promo_prices():
    with get_connection() as db:
        rows=db.execute("SELECT kind,duration_days,price_aoa FROM africa_promo_prices ORDER BY kind,duration_days").fetchall()
    return {"success":True,"prices":[dict(r) for r in rows if float(r["price_aoa"] or 0)>0]}

@router.get("/api/africa/promotions/payment-methods")
def promo_payment_methods(user=Depends(_user)):
    return {"success":True,"methods":_payment_methods()}

@router.post("/api/artist/promotions/orders")
def create_promo_order(data: PromoOrderCreate, user=Depends(_user)):
    if data.kind not in PROMO_KINDS or data.duration_days not in PROMO_DURATIONS:
        raise HTTPException(status_code=422, detail="Tipo ou duração de promoção inválida.")
    if data.payment_method not in PAYMENT_METHODS or data.payment_method not in {m["id"] for m in _payment_methods()}:
        raise HTTPException(status_code=400, detail="Método de pagamento indisponível.")
    now=datetime.utcnow().isoformat()
    with get_connection() as db:
        target=_target_owned(db,user["id"],data.kind,data.target_id)
        if not target: raise HTTPException(status_code=404,detail="O conteúdo selecionado não pertence à tua conta ou ainda não foi aprovado.")
        price=db.execute("SELECT price_aoa FROM africa_promo_prices WHERE kind=? AND duration_days=?",(data.kind,data.duration_days)).fetchone()
        amount=float(price["price_aoa"] or 0) if price else 0
        if amount<=0: raise HTTPException(status_code=409,detail="O preço desta promoção ainda não foi definido pelo administrador.")
        label=(target.get("artist_name") if data.kind=="artist" else target.get("label")) or data.kind
        cur=db.execute("""INSERT INTO africa_promo_orders
            (user_id,kind,target_id,target_label,duration_days,amount,payment_method,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,'pending',?,?) RETURNING id""",
            (user["id"],data.kind,str(data.target_id),str(label),data.duration_days,amount,data.payment_method,now,now))
        order=cur.fetchone()
    return {"success":True,"order_id":order["id"],"amount":amount,"currency":"AOA","status":"pending","message":"Pedido criado. Efetua o pagamento indicado e aguarda a confirmação administrativa."}

@router.get("/api/artist/promotions/orders")
def my_promo_orders(user=Depends(_user)):
    with get_connection() as db:
        rows=db.execute("SELECT * FROM africa_promo_orders WHERE user_id=? ORDER BY created_at DESC",(user["id"],)).fetchall()
    return {"success":True,"orders":[dict(r) for r in rows]}

@router.get("/api/admin/africa/promotions/orders")
def admin_promo_orders(admin=Depends(_admin)):
    with get_connection() as db:
        rows=db.execute("""SELECT o.*,u.name AS user_name,u.email AS user_email FROM africa_promo_orders o
            JOIN users u ON u.id=o.user_id ORDER BY CASE WHEN o.status='pending' THEN 0 ELSE 1 END,o.created_at DESC""").fetchall()
    return {"success":True,"orders":[dict(r) for r in rows]}

@router.patch("/api/admin/africa/promotions/orders/{order_id}")
def review_promo_order(order_id:int, status:str, admin=Depends(_admin)):
    if status not in {"approved","rejected","cancelled"}: raise HTTPException(status_code=422,detail="Estado inválido.")
    now=datetime.utcnow()
    with get_connection() as db:
        row=db.execute("SELECT * FROM africa_promo_orders WHERE id=?",(order_id,)).fetchone()
        if not row: raise HTTPException(status_code=404,detail="Pedido não encontrado.")
        if row["status"]!="pending": raise HTTPException(status_code=409,detail="Este pedido já foi analisado.")
        starts=now.isoformat() if status=="approved" else None
        ends=(now+timedelta(days=int(row["duration_days"]))).isoformat() if status=="approved" else None
        db.execute("UPDATE africa_promo_orders SET status=?,starts_at=?,ends_at=?,updated_at=? WHERE id=?",(status,starts,ends,now.isoformat(),order_id))
    return {"success":True,"status":status}

@router.put("/api/admin/africa/promotions/prices")
def update_promo_prices(data:PromoPriceUpdate, admin=Depends(_admin)):
    now=datetime.utcnow().isoformat()
    with get_connection() as db:
        for item in data.prices:
            kind=str(item.get("kind",""))
            days=int(item.get("duration_days",0))
            try: price=float(item.get("price_aoa"))
            except Exception: raise HTTPException(status_code=422,detail="Preço inválido.")
            if kind not in PROMO_KINDS or days not in PROMO_DURATIONS or price<0 or price>100000000:
                raise HTTPException(status_code=422,detail="Preço ou plano inválido.")
            db.execute("""INSERT INTO africa_promo_prices(kind,duration_days,price_aoa,updated_at) VALUES(?,?,?,?)
                ON CONFLICT(kind,duration_days) DO UPDATE SET price_aoa=EXCLUDED.price_aoa,updated_at=EXCLUDED.updated_at""",(kind,days,price,now))
    return {"success":True,"message":"Preços atualizados."}

@router.get("/api/music-hub/promotions")
def public_promotions():
    now=datetime.utcnow().isoformat()
    with get_connection() as db:
        rows=db.execute("""SELECT id,kind,target_id,target_label,duration_days,starts_at,ends_at
            FROM africa_promo_orders WHERE status='approved' AND starts_at<=? AND ends_at>? ORDER BY starts_at DESC""",(now,now)).fetchall()
    return {"success":True,"promotions":[dict(r) for r in rows]}

@router.get("/api/admin/africa/ads")
def admin_list_ads(admin=Depends(_admin)):
    with get_connection() as db:
        rows=db.execute("SELECT * FROM africa_ads ORDER BY created_at DESC").fetchall()
    return {"success":True,"ads":[dict(r) for r in rows]}

@router.post("/api/admin/africa/ads")
def admin_create_ad(data:AdCreate, admin=Depends(_admin)):
    if not data.image_url.startswith("https://") or not data.target_url.startswith("https://"):
        raise HTTPException(status_code=422,detail="Imagem e destino devem usar HTTPS.")
    now=datetime.utcnow().isoformat()
    advertiser=data.advertiser.strip()
    title=data.title.strip()
    with get_connection() as db:
        existing=db.execute("""SELECT id,status FROM africa_ads
            WHERE LOWER(TRIM(advertiser))=LOWER(?) AND LOWER(TRIM(title))=LOWER(?)
              AND TRIM(image_url)=? AND TRIM(target_url)=?
              AND status IN ('pending','approved')
            ORDER BY id LIMIT 1""",(advertiser,title,data.image_url.strip(),data.target_url.strip())).fetchone()
        if existing:
            return {"success":True,"ad_id":existing["id"],"status":existing["status"],"duplicate":True,
                    "message":"Este anúncio já está registado; foi reutilizado o registo existente."}
        cur=db.execute("""INSERT INTO africa_ads(advertiser,title,image_url,target_url,status,created_at,updated_at)
            VALUES(?,?,?,?,'pending',?,?) RETURNING id""",(advertiser,title,data.image_url.strip(),data.target_url.strip(),now,now))
        row=cur.fetchone()
    return {"success":True,"ad_id":row["id"],"status":"pending","duplicate":False}

@router.patch("/api/admin/africa/ads/{ad_id}")
def admin_update_ad(ad_id:int,status:str,admin=Depends(_admin)):
    if status not in {"approved","paused","rejected","ended"}: raise HTTPException(status_code=422,detail="Estado inválido.")
    now=datetime.utcnow()
    with get_connection() as db:
        row=db.execute("SELECT id FROM africa_ads WHERE id=?",(ad_id,)).fetchone()
        if not row: raise HTTPException(status_code=404,detail="Anúncio não encontrado.")
        starts=now.isoformat() if status=="approved" else None
        ends=(now+timedelta(days=30)).isoformat() if status=="approved" else None
        db.execute("UPDATE africa_ads SET status=?,starts_at=COALESCE(starts_at,?),ends_at=?,updated_at=? WHERE id=?",(status,starts,ends,now.isoformat(),ad_id))
    return {"success":True,"status":status}

@router.post("/api/admin/africa/ads/deduplicate")
def admin_deduplicate_ads(admin=Depends(_admin)):
    """Consolida anúncios rigorosamente iguais, preservando o registo mais antigo."""
    removed=0
    now=datetime.utcnow().isoformat()
    with get_connection() as db:
        rows=db.execute("""SELECT id,advertiser,title,image_url,target_url,impressions,clicks
            FROM africa_ads ORDER BY id ASC""").fetchall()
        groups={}
        for row in rows:
            key=(str(row["advertiser"] or "").strip().casefold(),
                 str(row["title"] or "").strip().casefold(),
                 str(row["image_url"] or "").strip(),
                 str(row["target_url"] or "").strip())
            groups.setdefault(key,[]).append(dict(row))
        for group in groups.values():
            if len(group)<2:
                continue
            keeper=group[0]
            duplicates=group[1:]
            total_impressions=sum(int(item.get("impressions") or 0) for item in group)
            total_clicks=sum(int(item.get("clicks") or 0) for item in group)
            db.execute("UPDATE africa_ads SET impressions=?,clicks=?,updated_at=? WHERE id=?",
                       (total_impressions,total_clicks,now,keeper["id"]))
            ids=[int(item["id"]) for item in duplicates]
            placeholders=",".join(["?"]*len(ids))
            db.execute(f"DELETE FROM africa_ads WHERE id IN ({placeholders})",ids)
            removed+=len(ids)
    return {"success":True,"removed":removed,"message":f"{removed} anúncio(s) duplicado(s) removido(s)."}

@router.get("/api/music-hub/ads")
def public_ads():
    now=datetime.utcnow().isoformat()
    with get_connection() as db:
        rows=db.execute("SELECT id,advertiser,title,image_url,target_url FROM africa_ads WHERE status='approved' AND starts_at<=? AND ends_at>? ORDER BY created_at DESC",(now,now)).fetchall()
    return {"success":True,"ads":[dict(r) for r in rows]}

@router.post("/api/music-hub/ads/{ad_id}/impression")
def ad_impression(ad_id:int):
    with get_connection() as db:
        db.execute("UPDATE africa_ads SET impressions=impressions+1 WHERE id=? AND status='approved'",(ad_id,))
    return {"success":True}

@router.post("/api/music-hub/ads/{ad_id}/click")
def ad_click(ad_id:int):
    with get_connection() as db:
        db.execute("UPDATE africa_ads SET clicks=clicks+1 WHERE id=? AND status='approved'",(ad_id,))
    return {"success":True}


def _validate_promo_video_url(value: str):
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(status_code=422, detail="O vídeo deve usar um endereço HTTPS.")
    host = parsed.hostname.lower()
    allowed_host = (host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com") or host == "vimeo.com" or host.endswith(".vimeo.com"))
    direct_video = parsed.path.lower().endswith((".mp4", ".webm", ".ogg"))
    if not allowed_host and not direct_video:
        raise HTTPException(status_code=422, detail="Usa um link público do YouTube, Vimeo ou um ficheiro MP4/WebM/OGG HTTPS.")
    return value.strip()

@router.get("/api/site/promo-videos")
def public_site_promo_videos():
    with get_connection() as db:
        rows = db.execute("SELECT id,title,description,video_url,sort_order FROM site_promo_videos WHERE is_active=TRUE ORDER BY sort_order ASC,id DESC LIMIT 24").fetchall()
    return {"success": True, "videos": [dict(row) for row in rows]}

@router.get("/api/admin/site/promo-videos")
def admin_site_promo_videos(admin=Depends(_admin)):
    with get_connection() as db:
        rows = db.execute("SELECT * FROM site_promo_videos ORDER BY sort_order ASC,id DESC").fetchall()
    return {"success": True, "videos": [dict(row) for row in rows]}

@router.post("/api/admin/site/promo-videos")
def create_site_promo_video(data: PromoVideoCreate, admin=Depends(_admin)):
    now = datetime.utcnow().isoformat()
    video_url = _validate_promo_video_url(data.video_url)
    with get_connection() as db:
        cur = db.execute("INSERT INTO site_promo_videos (title,description,video_url,sort_order,is_active,created_at,updated_at) VALUES(?,?,?,?,?,?,?) RETURNING id", (data.title.strip(),data.description.strip(),video_url,data.sort_order,data.is_active,now,now))
        row = cur.fetchone()
    return {"success": True, "id": row["id"]}

@router.patch("/api/admin/site/promo-videos/{video_id}")
def update_site_promo_video(video_id: int, data: PromoVideoCreate, admin=Depends(_admin)):
    now = datetime.utcnow().isoformat()
    video_url = _validate_promo_video_url(data.video_url)
    with get_connection() as db:
        row = db.execute("SELECT id FROM site_promo_videos WHERE id=?", (video_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Vídeo promocional não encontrado.")
        db.execute("UPDATE site_promo_videos SET title=?,description=?,video_url=?,sort_order=?,is_active=?,updated_at=? WHERE id=?", (data.title.strip(),data.description.strip(),video_url,data.sort_order,data.is_active,now,video_id))
    return {"success": True}

@router.delete("/api/admin/site/promo-videos/{video_id}")
def delete_site_promo_video(video_id: int, admin=Depends(_admin)):
    with get_connection() as db:
        result = db.execute("DELETE FROM site_promo_videos WHERE id=?", (video_id,))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Vídeo promocional não encontrado.")
    return {"success": True}
