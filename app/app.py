from fastapi import FastAPI, HTTPException, File, UploadFile, Depends, Form
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from contextlib import asynccontextmanager
from app.schemas import PostCreate, PostResponse, UserRead, UserCreate, UserUpdate, PostUpdate
from app.db import Post, create_db_and_tables, get_async_session, User, engine
from app.images import imagekit
from imagekitio.models.UploadFileRequestOptions import UploadFileRequestOptions

import tempfile
import shutil
import os
import uuid
import logging
import json
from app.users import current_active_user, auth_backend, fastapi_users
from typing import Optional
from datetime import datetime

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def add_missing_columns():
    """Add missing columns to existing tables for SQLite"""
    try:
        import sqlite3
        conn = sqlite3.connect('test.db')
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(posts)")
        columns = [col[1] for col in cursor.fetchall()]
        conn.close()
        
        # Check and add missing columns
        async with engine.begin() as conn:
            if 'updated_at' not in columns:
                logger.info("Adding updated_at column...")
                await conn.execute(text("ALTER TABLE posts ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP"))
                logger.info("updated_at column added")
            
            if 'likes_count' not in columns:
                logger.info("Adding likes_count column...")
                await conn.execute(text("ALTER TABLE posts ADD COLUMN likes_count INTEGER DEFAULT 0"))
                logger.info("likes_count column added")
            
            if 'liked_by' not in columns:
                logger.info("Adding liked_by column...")
                await conn.execute(text("ALTER TABLE posts ADD COLUMN liked_by TEXT DEFAULT '[]'"))
                logger.info("liked_by column added")
                
    except Exception as e:
        logger.warning(f"Migration warning: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_db_and_tables()
    await add_missing_columns()
    logger.info("Database initialized")
    yield


app = FastAPI(lifespan=lifespan)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "*",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"])
app.include_router(fastapi_users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_users_router(UserRead, UserUpdate), prefix="/users", tags=["users"])
app.include_router(fastapi_users.get_reset_password_router(), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_verify_router(UserRead), prefix="/auth", tags=["auth"])

# Serve frontend
BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    caption: str = Form(...),
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
):
    temp_file_path = None

    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=os.path.splitext(file.filename)[1],
        ) as temp_file:
            temp_file_path = temp_file.name
            shutil.copyfileobj(file.file, temp_file)

        with open(temp_file_path, "rb") as f:
            upload_result = imagekit.upload_file(
                file=f,
                file_name=file.filename,
                options=UploadFileRequestOptions(
                    use_unique_file_name=True,
                    tags=["backend-upload"],
                ),
            )

        if not upload_result.url:
            raise HTTPException(
                status_code=500,
                detail="Image upload failed."
            )

        post = Post(
            user_id=user.id,
            caption=caption,
            url=upload_result.url,
            file_type="video" if file.content_type.startswith("video/") else "image",
            file_name=upload_result.name,
            likes_count=0,
            liked_by='[]'
        )

        session.add(post)
        await session.commit()
        await session.refresh(post)

        logger.info("Upload successful: %s", post.id)

        return {
            "message": "Upload successful",
            "id": str(post.id),
            "caption": post.caption,
            "url": post.url,
            "file_name": post.file_name,
            "file_type": post.file_type,
        }

    except Exception as e:
        logger.exception("Upload failed")
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if temp_file_path and os.path.exists(temp_file_path):
            os.unlink(temp_file_path)
        file.file.close()


@app.get("/feed")
async def get_feed(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user)
):
    try:
        result = await session.execute(
            select(Post).order_by(Post.created_at.desc())
        )
        posts = result.scalars().all()
        
        result = await session.execute(select(User))
        users = result.scalars().all()
        user_dict = {u.id: u.email for u in users}

        # Parse liked_by JSON and check if current user has liked
        user_id_str = str(user.id) if user else None

        return {
            "posts": [
                {
                    "id": str(post.id),
                    "user_id": str(post.user_id),
                    "caption": post.caption,
                    "url": post.url,
                    "file_type": post.file_type,
                    "file_name": post.file_name,
                    "created_at": post.created_at.isoformat(),
                    "updated_at": post.updated_at.isoformat() if post.updated_at else post.created_at.isoformat(),
                    "is_owner": post.user_id == user.id if user else False,
                    "email": user_dict.get(post.user_id, "Unknown"),
                    "like_count": post.likes_count or 0,
                    "is_liked": user_id_str in json.loads(post.liked_by) if post.liked_by else False,
                }
                for post in posts
            ]
        }

    except Exception as e:
        logger.exception("Failed to fetch feed")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/posts/{post_id}/like")
async def like_post(
    post_id: str,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Like a post"""
    try:
        post_uuid = uuid.UUID(post_id)
        
        result = await session.execute(select(Post).where(Post.id == post_uuid))
        post = result.scalars().first()
        
        if not post:
            raise HTTPException(status_code=404, detail="Post not found")
        
        # Parse existing liked_by
        liked_by = json.loads(post.liked_by) if post.liked_by else []
        user_id_str = str(user.id)
        
        # Check if already liked
        if user_id_str in liked_by:
            raise HTTPException(status_code=400, detail="Post already liked")
        
        # Add user to liked_by and increment count
        liked_by.append(user_id_str)
        post.liked_by = json.dumps(liked_by)
        post.likes_count = (post.likes_count or 0) + 1
        
        await session.commit()
        
        return {
            "message": "Post liked successfully",
            "post_id": str(post.id),
            "like_count": post.likes_count,
            "is_liked": True
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Failed to like post")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/posts/{post_id}/like")
async def unlike_post(
    post_id: str,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Unlike a post"""
    try:
        post_uuid = uuid.UUID(post_id)
        
        result = await session.execute(select(Post).where(Post.id == post_uuid))
        post = result.scalars().first()
        
        if not post:
            raise HTTPException(status_code=404, detail="Post not found")
        
        # Parse existing liked_by
        liked_by = json.loads(post.liked_by) if post.liked_by else []
        user_id_str = str(user.id)
        
        # Check if liked
        if user_id_str not in liked_by:
            raise HTTPException(status_code=400, detail="Post not liked")
        
        # Remove user from liked_by and decrement count
        liked_by.remove(user_id_str)
        post.liked_by = json.dumps(liked_by)
        post.likes_count = max(0, (post.likes_count or 0) - 1)
        
        await session.commit()
        
        return {
            "message": "Post unliked successfully",
            "post_id": str(post.id),
            "like_count": post.likes_count,
            "is_liked": False
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Failed to unlike post")
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/posts/{post_id}")
async def update_post(
    post_id: str,
    caption: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
):
    temp_file_path = None

    try:
        post_uuid = uuid.UUID(post_id)
        result = await session.execute(select(Post).where(Post.id == post_uuid))
        post = result.scalars().first()

        if not post:
            raise HTTPException(status_code=404, detail="Post not found")

        if post.user_id != user.id:
            raise HTTPException(status_code=403, detail="Not authorized to update this post")

        if caption is not None:
            post.caption = caption

        if file:
            with tempfile.NamedTemporaryFile(
                delete=False,
                suffix=os.path.splitext(file.filename)[1],
            ) as temp_file:
                temp_file_path = temp_file.name
                shutil.copyfileobj(file.file, temp_file)

            with open(temp_file_path, "rb") as f:
                upload_result = imagekit.upload_file(
                    file=f,
                    file_name=file.filename,
                    options=UploadFileRequestOptions(
                        use_unique_file_name=True,
                        tags=["backend-upload-update"],
                    ),
                )

            if not upload_result.url:
                raise HTTPException(
                    status_code=500,
                    detail="Image upload failed."
                )

            post.url = upload_result.url
            post.file_type = "video" if file.content_type.startswith("video/") else "image"
            post.file_name = upload_result.name

        post.updated_at = datetime.utcnow()
        await session.commit()
        await session.refresh(post)

        return {
            "message": "Post updated successfully",
            "id": str(post.id),
            "caption": post.caption,
            "url": post.url,
            "file_name": post.file_name,
            "file_type": post.file_type,
            "updated_at": post.updated_at.isoformat(),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Failed to update post")
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if temp_file_path and os.path.exists(temp_file_path):
            os.unlink(temp_file_path)
        if file:
            file.file.close()


@app.delete("/posts/{post_id}")
async def delete_post(
    post_id: str,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user)
):
    try:
        post_uuid = uuid.UUID(post_id)
        result = await session.execute(select(Post).where(Post.id == post_uuid))
        post = result.scalars().first()

        if not post:
            raise HTTPException(status_code=404, detail="Post not found")

        if post.user_id != user.id:
            raise HTTPException(status_code=403, detail="Not authorized to delete this post")

        await session.delete(post)
        await session.commit()

        return {"message": "Post deleted successfully", "id": str(post.id)}
    except Exception as e:
        logger.exception("Failed to delete post")
        raise HTTPException(status_code=500, detail=str(e))