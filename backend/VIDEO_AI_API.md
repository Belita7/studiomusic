# StudioMusic Video AI — API

All routes require the existing StudioMusic JWT: `Authorization: Bearer <token>`.
All project lookups are scoped to the authenticated user's ID. Administrators bypass monthly quotas.

## Routes

- `GET /api/video/limits` — current plan, monthly usage, remaining allowance and R2 configuration status.
- `POST /api/video/projects` — JSON `{"title":"Meu videoclipe"}`; creates a draft project.
- `POST /api/video/projects/{id}/images` — multipart field `file`; JPG, PNG or WebP, up to 12 MB each, maximum 30 images.
- `POST /api/video/projects/{id}/audio` — multipart field `file`; MP3, WAV, M4A, AAC or OGG, up to 30 MB.
- `POST /api/video/projects/{id}/generate` — JSON `{"resolution":"720p","style":"cinematic"}`; returns HTTP 202 and queues rendering.
- `GET /api/video/projects/{id}/status` — project status.
- `GET /api/video/history` — authenticated user's recent projects.
- `GET /api/video/projects/{id}/download` — returns a private signed R2 URL valid for 15 minutes.
- `DELETE /api/video/projects/{id}` — marks the project deleted and attempts to remove its private R2 objects.

## Initial monthly allowances

| Plan | Videos/month | Maximum duration/video | Resolution |
|---|---:|---:|---|
| Free | 2 | 30 seconds | 720p |
| Starter | 4 | 60 seconds | 720p |
| Basic | 8 | 120 seconds | 720p |
| Premium | 16 | 180 seconds | 1080p |
| Admin | Unlimited | 300 seconds | 1080p |

The quota is reserved atomically when a render is accepted and returned if rendering fails. A render uses FFmpeg to animate the uploaded images and keeps the supplied audio track. The `depth3d` style is a 2D pan/zoom treatment, not generated stereoscopic 3D.

## Deployment prerequisites

- Render must install `backend/apt.txt` (FFmpeg) and `backend/requirements.txt`.
- Cloudflare R2 must be private and accessible with the existing R2 environment variables.
- The backend startup migration creates `video_projects` and `video_monthly_usage`.
- These routes are on the feature branch only until the PR is reviewed and merged.
