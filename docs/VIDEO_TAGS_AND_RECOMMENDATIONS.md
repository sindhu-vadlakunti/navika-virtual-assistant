# Video topics and Assistant recommendations

In **Technical Library → Pictures & Videos → Videos**, Admin and Super Admin
can upload a video with a title, description and up to 20 tags. Every existing
video has **Edit / Add tags**: editing metadata preserves its ID, file and URL.
Enter adds a typed tag; arrow keys select suggestions; Backspace on an empty
tag input removes the last selected tag. Tags are normalized and reused without
case or whitespace duplicates.

**Manage tags** creates topics, renames them across their videos, and removes
unused tags. Used tags cannot be deleted, including through a direct API call.
Readers can search names, descriptions, categories and tags, and select multiple
tag filters (a video must match all selected topics).

Assistant text, voice and external RAG answers include up to three relevant
reference videos. Empty results produce no related-video panel. **Watch** in
either the library or chat opens the same native HTML5 player in a modal;
closing it preserves the conversation and returns focus to the Watch action.
Codec support remains dependent on the browser, as in the existing player.
Thumbnails use a cached OpenCV still, with a play-icon fallback for unsupported
media. Preview generation is independent of answer generation.

## Storage and compatibility

- Media stays in `media/procedure_videos/`, including the existing single-level
  category subfolders. Existing extensions and manually distributed videos work.
- Stable IDs derive from the relative media path. Editing a title does not
  rename the file. Moving a file manually changes its ID; use the editor for
  title changes. Files added manually require the same startup/refresh as before.
- `data/video_library.json` contains normalized tag entities and video metadata
  with `tag_ids` relationships, creation and update timestamps. It uses the same
  atomic JSON-file, single-backend-process architecture as existing NAVIKA data.
  No tags are stored as comma-separated text.
- Metadata commits use an in-process lock, fsync and atomic replacement.
  The cached keyword/tag indexes rebuild only after uploads or metadata changes.
  Chat requests consult token postings rather than walking the media folder or
  rescanning every video's text. The shared collection ID set is cached too.
- Missing files are excluded from reads and candidate recommendations. Reopening
  history resolves saved video IDs against current metadata/access. Watching
  rechecks the ID before playback. Assistant recommendation failures return the
  answer normally; no video error becomes an answer failure.
- Corrupt metadata is preserved for recovery. Existing media remains readable,
  but metadata writes are blocked until the file is repaired and reloaded.
- Runtime metadata and generated `media/video_thumbnails/` are ignored by Git.
  Back up `data/video_library.json` together with the procedure video files.

## Matching and access

The initial recommender uses normalized words and a small set of technical word
forms (inspect/inspection, replace/replacement, etc.). Tags and title matches
carry higher weight than descriptions. Multiple matching tags and concepts
increase relevance. A generic inspection/maintenance match cannot stand in for
an unrelated specific topic. Single weak description matches are omitted.
This is deterministic lexical matching, not a new AI model or semantic embedder.

The existing reference library is **shared/public read**, including its static
media URLs; there is no existing per-video private collection or ACL. This
feature preserves that access model and does not grant new upload/edit rights.
Upload, metadata edits and tag mutations use `require_admin_role`; a normal user
with `documents.manage` still cannot mutate reference videos. Bearer sessions
are validated when supplied. Recommendation and saved-ID resolution endpoints
require a valid session. Legacy unauthenticated AI callers see only the same
shared collection.

`reference_videos.accessible_ids(session)` is the common server-side read
boundary, applied **before** recommendation candidate retrieval and to library
reads, tag counts, thumbnails and ID resolution. Operational Logbook videos and
uploaded Documents are never part of this reference collection. If a private
video policy is introduced later, it must also replace the current public static
media mount with guarded media serving; an index predicate alone cannot make a
public file private.

## API

| Route | Access | Purpose |
|---|---|---|
| `GET /reference/gallery/videos?search=…&tags=id,id` | Existing shared read | Search and intersect tag filters |
| `POST /reference/gallery/videos/upload` | Admin / Super Admin | Existing multipart upload plus `description` and JSON-array `tags` |
| `GET /reference/gallery/videos/{id}` | Existing shared read | Resolve current metadata/playback URL |
| `PATCH /reference/gallery/videos/{id}` | Admin / Super Admin | `{name, description, tags: [names]}` |
| `GET /reference/gallery/videos/{id}/thumbnail` | Existing shared read | Cached still or clean fallback |
| `GET /reference/gallery/video-tags` | Existing shared read | Used topics/counts; admins also see unused topics |
| `POST /reference/gallery/video-tags` | Admin / Super Admin | Create/reuse `{name}` |
| `PATCH /reference/gallery/video-tags/{id}` | Admin / Super Admin | Rename `{name}`, preserving relationships |
| `DELETE /reference/gallery/video-tags/{id}` | Admin / Super Admin | Remove unused tag only |
| `POST /reference/gallery/videos/recommendations` | Signed in | `{query}` → structured top-three `videos` |
| `POST /reference/gallery/videos/resolve` | Signed in | `{ids: […]}` → current accessible videos, max three |

`/ask`, `/ask_audio` and `/rag/query` responses now include `related_videos`.
The frontend renders that structured field directly; it performs no matching
and makes no duplicate recommendation request for a new answer.

## Verification

Use the existing virtual environment:

```powershell
.venv/Scripts/python.exe -m unittest discover -s backend -p test_video_library.py -v
.venv/Scripts/python.exe -m unittest discover -s backend -p test_conversations.py -v
node --check web/script.js
# JSDOM_MODULE points to an installed jsdom module (test dependency only).
node scripts/test_video_library.cjs
node scripts/test_assistant_history.cjs
```

The Python checks use real isolated media/metadata storage and the actual HTTP
routes and authorization dependencies; only heavyweight AI generation is mocked
for chat integration. They cover legacy edits, persistence, tag reuse, rename/
deletion safety, ranking, title/description fallback, shared access, denied search
candidates, expired sessions, deleted/out-of-collection files, atomic failures,
corrupt metadata, thumbnails and answer-only failure fallback. DOM checks execute
the real page/script and cover keyboard tags, role controls, filters, edits,
management, recommendation cards, the shared player, errors and account races.
DOM checks do not prove pixel layout or real browser codec playback.

The implementation was verified with 52 targeted backend checks (video library,
conversations, Logbook, maintenance schedule and work answers) and both DOM
suites. Live localhost checks confirmed all three existing procedure videos,
ranked DRC recommendations, no matches for an unrelated question, a real JPEG
thumbnail, HTTP 206 media streaming, durable tag create/reuse/rename/delete,
actual `/rag/query` and deferred `/ask` responses, saved recommendation metadata,
and rejection of unauthenticated recommendation calls. Temporary test data was
removed and the operational Logbook hash remained unchanged. No browser surface
was available for screenshot/layout or real browser playback review.
