"""FastAPI search, detail, dashboard and export endpoints."""
from __future__ import annotations
import csv, io, os
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import Workbook
from myd_bizdata.api.repository import DatabaseNotConfigured, PostgresBusinessRepository
from myd_bizdata.ingestion.repository import IngestionRepository

MAX_EXPORT_ROWS=10_000
COLUMNS=(("business_id","شناسه"),("name","نام"),("category","دسته‌بندی"),
("phone","تلفن"),("website","وب‌سایت"),("address","نشانی"),("city","شهر"),
("region","استان/منطقه"),("country_code","کشور"),("latitude","عرض جغرافیایی"),
("longitude","طول جغرافیایی"),("is_active","فعال"),("last_seen_at","آخرین مشاهده"))

def get_repository(request: Request):
    return request.app.state.repository

def get_ingestion_repository(request: Request):
    return request.app.state.ingestion_repository

def json_value(value: Any):
    if isinstance(value,(datetime,date,UUID)): return value.isoformat() if not isinstance(value,UUID) else str(value)
    return value

def serialize(row): return {k:json_value(v) for k,v in row.items()}

def safe_spreadsheet_cell(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value

def search_args(q,category,city,region,country_code,active,south=None,west=None,north=None,east=None):
    return dict(q=q,category=category,city=city,region=region,country_code=country_code,
                active=active,south=south,west=west,north=north,east=east)

app=FastAPI(title="MYD BizData API",description="جست‌وجو، مشاهده و خروجی بانک اطلاعات کسب‌وکارها",version="0.4.0")
app.state.repository=PostgresBusinessRepository()
app.state.ingestion_repository=IngestionRepository()
WEB_DIR=Path(__file__).resolve().parent.parent/"web"
app.mount("/assets",StaticFiles(directory=str(WEB_DIR)),name="assets")

@app.get("/",response_class=HTMLResponse,include_in_schema=False)
def dashboard(): return HTMLResponse((WEB_DIR/"index.html").read_text(encoding="utf-8"))

@app.get("/health")
def health(): return {"status":"ok","service":"myd-bizdata-api"}

@app.get("/api/v1/config")
def public_config():
    return {
        "map_tile_url": os.getenv("MAP_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png"),
        "map_tile_attribution": os.getenv("MAP_TILE_ATTRIBUTION", "&copy; OpenStreetMap contributors"),
    }

@app.get("/api/v1/ops/status")
def ingestion_status(limit: int = Query(25, ge=1, le=100),
                     repository=Depends(get_ingestion_repository)):
    try:
        return serialize(repository.operational_status(limit=limit))
    except RuntimeError as exc:
        raise HTTPException(503, detail=str(exc)) from exc

@app.get("/api/v1/stats")
def stats(repository=Depends(get_repository)):
    try: return repository.stats()
    except DatabaseNotConfigured as exc: raise HTTPException(503,detail=str(exc)) from exc

@app.get("/api/v1/facets")
def facets(repository=Depends(get_repository)):
    try: return repository.facets()
    except DatabaseNotConfigured as exc: raise HTTPException(503,detail=str(exc)) from exc

@app.get("/api/v1/businesses")
def search_businesses(q:str|None=Query(None,max_length=160),
    category:str|None=Query(None,max_length=120),city:str|None=Query(None,max_length=120),
    region:str|None=Query(None,max_length=120),country_code:str|None=Query(None,min_length=2,max_length=2),
    active:bool|None=None,south:float|None=Query(None,ge=-90,le=90),
    west:float|None=Query(None,ge=-180,le=180),north:float|None=Query(None,ge=-90,le=90),
    east:float|None=Query(None,ge=-180,le=180),limit:int=Query(25,ge=1,le=100),
    offset:int=Query(0,ge=0),sort:str=Query("name",pattern="^(name|recent|city)$"),
    repository=Depends(get_repository)):
    bounds=(south,west,north,east)
    if any(v is not None for v in bounds) and not all(v is not None for v in bounds):
        raise HTTPException(422,detail="چهار ضلع محدوده جغرافیایی الزامی است")
    if south is not None and south>=north: raise HTTPException(422,detail="south باید کوچک‌تر از north باشد")
    if west is not None and west>=east: raise HTTPException(422,detail="west باید کوچک‌تر از east باشد")
    try:
        rows,total=repository.search(**search_args(q,category,city,region,country_code,active,
            south,west,north,east),limit=limit,offset=offset,sort=sort)
    except DatabaseNotConfigured as exc: raise HTTPException(503,detail=str(exc)) from exc
    except ValueError as exc: raise HTTPException(422,detail=str(exc)) from exc
    return {"items":[serialize(x) for x in rows],"total":total,"limit":limit,"offset":offset,
            "has_more":offset+len(rows)<total}

@app.get("/api/v1/businesses/{business_id:uuid}")
def business_detail(business_id:UUID,repository=Depends(get_repository)):
    try: result=repository.get(business_id)
    except DatabaseNotConfigured as exc: raise HTTPException(503,detail=str(exc)) from exc
    if result is None: raise HTTPException(404,detail="کسب‌وکار پیدا نشد")
    return serialize(result)

def export_rows(repository,args):
    rows,total=repository.search(**args,limit=MAX_EXPORT_ROWS,offset=0,sort="name")
    if total>MAX_EXPORT_ROWS:
        raise HTTPException(413,detail=f"تعداد نتایج {total} است؛ فیلترها را محدود کنید (سقف {MAX_EXPORT_ROWS})")
    return rows

@app.get("/api/v1/businesses/export.csv")
def export_csv(q:str|None=None,category:str|None=None,city:str|None=None,region:str|None=None,
    country_code:str|None=None,active:bool|None=None,repository=Depends(get_repository)):
    try: rows=export_rows(repository,search_args(q,category,city,region,country_code,active))
    except DatabaseNotConfigured as exc: raise HTTPException(503,detail=str(exc)) from exc
    stream=io.StringIO(newline=""); writer=csv.writer(stream)
    writer.writerow([label for _,label in COLUMNS])
    for row in rows: writer.writerow([safe_spreadsheet_cell(json_value(row.get(key))) if row.get(key) is not None else "" for key,_ in COLUMNS])
    data="\ufeff"+stream.getvalue()
    return StreamingResponse(iter([data.encode("utf-8")]),media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition":'attachment; filename="myd-bizdata.csv"'})

@app.get("/api/v1/businesses/export.xlsx")
def export_xlsx(q:str|None=None,category:str|None=None,city:str|None=None,region:str|None=None,
    country_code:str|None=None,active:bool|None=None,repository=Depends(get_repository)):
    try: rows=export_rows(repository,search_args(q,category,city,region,country_code,active))
    except DatabaseNotConfigured as exc: raise HTTPException(503,detail=str(exc)) from exc
    book=Workbook(); sheet=book.active; sheet.title="کسب‌وکارها"
    sheet.append([label for _,label in COLUMNS])
    for row in rows: sheet.append([safe_spreadsheet_cell(json_value(row.get(key))) if row.get(key) is not None else None for key,_ in COLUMNS])
    sheet.freeze_panes="A2"; sheet.auto_filter.ref=sheet.dimensions
    for column in sheet.columns:
        width=min(max(max(len(str(cell.value or "")) for cell in column)+2,12),42)
        sheet.column_dimensions[column[0].column_letter].width=width
    buffer=io.BytesIO(); book.save(buffer); buffer.seek(0)
    return StreamingResponse(buffer,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":'attachment; filename="myd-bizdata.xlsx"'})
