from pydantic import BaseModel
from fastapi_users import schemas
import uuid
from typing import Optional
from datetime import datetime

# ========== Post Schemas ==========

class PostCreate(BaseModel):
    """Schema for creating a new post"""
    title: str
    content: str

class PostResponse(BaseModel):
    """Schema for post response"""
    title: str
    content: str

class PostUpdate(BaseModel):
    """Schema for updating a post - all fields optional for PATCH"""
    title: Optional[str] = None
    content: Optional[str] = None

# ========== Like Schemas ==========

class LikeResponse(BaseModel):
    """Schema for like response"""
    id: uuid.UUID
    user_id: uuid.UUID
    post_id: uuid.UUID
    created_at: datetime
    
    class Config:
        from_attributes = True

# ========== User Schemas (FastAPI Users) ==========

class UserRead(schemas.BaseUser[uuid.UUID]):
    """Schema for reading user data"""
    pass

class UserCreate(schemas.BaseUserCreate):
    """Schema for creating a new user"""
    pass

class UserUpdate(schemas.BaseUserUpdate):
    """Schema for updating user data"""
    pass