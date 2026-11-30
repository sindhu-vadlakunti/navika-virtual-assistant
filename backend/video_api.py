"""Video metadata and tags reuse NAVIKA's shared library/admin authorization."""
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
import audit_log
import reference_videos


class VideoMetadataRequest(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    description: str = Field(default="", max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    # None keeps the video in its folder; "" takes it out; a name moves it (new names create the folder).
    folder: Optional[str] = Field(default=None, max_length=80)


class FolderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class TagRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class RecommendationRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)


class ResolveVideosRequest(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=3)


def create_router(get_current_session, require_admin_role, optional_session):
    router = APIRouter(prefix="/reference/gallery", tags=["Video Library"])

    def action(function, *args):
        try:
            return function(*args)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc).strip("'"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @router.get("/video-tags")
    def list_tags(session=Depends(optional_session)):
        return {"success": True, "tags": reference_videos.list_tags(session)}

    @router.post("/video-tags", status_code=201)
    def create_tag(req: TagRequest, session=Depends(require_admin_role)):
        tag = action(reference_videos.create_tag, req.name)
        audit_log.append(session["username"], "reference_tag.create", tag["id"])
        return {"success": True, "tag": tag}

    @router.patch("/video-tags/{tag_id}")
    def rename_tag(tag_id: str, req: TagRequest, session=Depends(require_admin_role)):
        tag = action(reference_videos.rename_tag, tag_id, req.name)
        audit_log.append(session["username"], "reference_tag.rename", tag_id)
        return {"success": True, "tag": tag}

    @router.delete("/video-tags/{tag_id}")
    def delete_tag(tag_id: str, force: bool = False, session=Depends(require_admin_role)):
        """force=true also takes the tag off every video that has it."""
        action(reference_videos.delete_tag, tag_id, force)
        audit_log.append(session["username"], "reference_tag.delete", tag_id)
        return {"success": True}

    @router.get("/video-folders")
    def list_folders(session=Depends(optional_session)):
        return {"success": True, "folders": reference_videos.list_folders(session)}

    @router.post("/video-folders", status_code=201)
    def create_folder(req: FolderRequest, session=Depends(require_admin_role)):
        folder = action(reference_videos.create_folder, req.name)
        audit_log.append(session["username"], "reference_folder.create", folder["id"])
        return {"success": True, "folder": folder}

    @router.post("/videos/recommendations")
    def recommendations(req: RecommendationRequest, session=Depends(get_current_session)):
        return {"success": True, "videos": reference_videos.recommend(req.query, session)}

    @router.post("/videos/resolve")
    def resolve(req: ResolveVideosRequest, session=Depends(get_current_session)):
        videos = []
        for key in dict.fromkeys(req.ids):
            try:
                videos.append(reference_videos.get_video(key, session))
            except KeyError:
                pass
        return {"success": True, "videos": videos}

    @router.get("/videos/{video_id}/thumbnail")
    def thumbnail(video_id: str, session=Depends(optional_session)):
        action(reference_videos.get_video, video_id, session)
        try:
            path = reference_videos.thumbnail(video_id, session)
            return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=300"})
        except Exception:
            # Codecs/preview generation are optional; playback stays available.
            return Response('<svg xmlns="http://www.w3.org/2000/svg" width="480" height="270" viewBox="0 0 480 270"><rect width="480" height="270" fill="#eaf3ff"/><circle cx="240" cy="135" r="35" fill="#0968e8"/><path d="m231 116 27 19-27 19z" fill="white"/></svg>', media_type="image/svg+xml")

    @router.get("/videos/{video_id}")
    def get_video(video_id: str, session=Depends(optional_session)):
        return {"success": True, "video": action(reference_videos.get_video, video_id, session)}

    @router.patch("/videos/{video_id}")
    def update_video(video_id: str, req: VideoMetadataRequest, session=Depends(require_admin_role)):
        video = action(reference_videos.update_video, video_id, req.name, req.description, req.tags, session, req.folder)
        audit_log.append(session["username"], "reference_video.update", video_id)
        return {"success": True, "video": video}

    @router.post("/videos/{video_id}/file")
    async def replace_file(video_id: str, video_file: UploadFile = File(...), session=Depends(require_admin_role)):
        """Replace a video's file; its name, tags, description and folder stay."""
        suffix = Path(video_file.filename or "").suffix.lower()
        if suffix not in reference_videos.VIDEO_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Unsupported video type")

        def write(target):
            # Copied in chunks so a long video is not held in memory.
            with target.open("wb") as out:
                while chunk := video_file.file.read(1024 * 1024):
                    out.write(chunk)

        video = action(reference_videos.replace_video_file, video_id, suffix, write, session)
        audit_log.append(session["username"], "reference_video.replace_file", video["url"])
        return {"success": True, "video": video}

    return router
