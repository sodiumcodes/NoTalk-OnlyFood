#APIRouter lets us organize endpoints into separate files and register them with the main application. 
from fastapi import APIRouter, Depends
from app.core.security import get_staff_cafe_id

common = "/api/v1"
health_router = APIRouter( prefix=f"{common}/health", tags=["Health"] )
cafe_router = APIRouter( prefix=f"{common}/cafes", tags=["Cafes"] )
session_router = APIRouter( prefix=f"{common}/sessions", tags=["Sessions"] )
chat_router = APIRouter( prefix=f"{common}/chat", tags=["Chat"] )
cart_router = APIRouter( prefix=f"{common}/cart", tags=["Cart"] )
order_router = APIRouter( prefix=f"{common}/orders", tags=["Orders"] )
staff_auth_router = APIRouter( prefix=f"{common}/staff", tags=["Staff Auth"] )
staff_router = APIRouter( prefix=f"{common}/staff", tags=["Staff"], dependencies=[Depends(get_staff_cafe_id)] )
