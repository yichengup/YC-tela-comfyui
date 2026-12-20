"""Tela Video Preview — ComfyUI node.

Takes the `video_path` STRING output of TelaVideoRender and shows the finished
MP4 directly inside ComfyUI as a playable video preview (no CreateVideo /
SaveVideo re-encode round-trip needed).

- If the file already lives inside ComfyUI's output directory, it is shown
  in place (zero copy).
- Otherwise it is hard-linked (or copied) into the output directory first, so
  ComfyUI's web server can serve it.
"""

import json
import os
import shutil
import subprocess
import time

import folder_paths

_VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}


def _probe_video(path):
    """Best-effort video metadata via ffprobe; never fatal."""
    meta = {"kind": "video"}
    try:
        out = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries",
                "stream=codec_type,width,height,r_frame_rate,avg_frame_rate,nb_frames,duration:format=duration",
                "-of", "json", path,
            ],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        data = json.loads(out)
        vstream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
        audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
        if vstream:
            meta["width"] = int(vstream.get("width") or 0)
            meta["height"] = int(vstream.get("height") or 0)
            fps = 0.0
            for key in ("avg_frame_rate", "r_frame_rate"):
                raw = vstream.get(key) or ""
                if "/" in raw:
                    try:
                        num, den = raw.split("/", 1)
                        if float(den) != 0.0:
                            fps = float(num) / float(den)
                            if fps > 0:
                                break
                    except (ValueError, ZeroDivisionError):
                        pass
            meta["fps"] = round(fps, 3)
            dur = vstream.get("duration") or data.get("format", {}).get("duration")
            try:
                meta["duration"] = round(float(dur), 4)
            except (TypeError, ValueError):
                pass
            n = vstream.get("nb_frames")
            try:
                meta["frame_count"] = int(n)
            except (TypeError, ValueError):
                if meta.get("fps") and meta.get("duration"):
                    meta["frame_count"] = int(round(meta["fps"] * meta["duration"]))
        meta["has_audio"] = bool(audio)
    except Exception:
        pass
    return meta


class TelaVideoPreview:
    """Show a Tela-rendered MP4 inside ComfyUI without re-encoding."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "video_path": ("STRING", {"default": "", "multiline": False, "tooltip": "video_path output of Tela Video Render (local .mp4 path)"}),
            },
            "optional": {
                "filename_prefix": ("STRING", {"default": "tela"}),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("video_file",)
    FUNCTION = "preview"
    CATEGORY = "tela"
    OUTPUT_NODE = True

    @classmethod
    def IS_CHANGED(cls, video_path, filename_prefix="tela"):
        # Re-run whenever the path or the file's mtime changes.
        raw = (video_path or "").strip().strip('"').strip("'")
        try:
            return f"{raw}:{os.path.getmtime(os.path.expanduser(raw))}"
        except Exception:
            return raw

    def preview(self, video_path, filename_prefix="tela"):
        raw = (video_path or "").strip().strip('"').strip("'")
        if not raw:
            raise ValueError("Tela Video Preview: video_path is empty. Connect the video_path output of Tela Video Render.")
        src = os.path.abspath(os.path.expanduser(raw))
        if not os.path.exists(src):
            raise FileNotFoundError(f"Tela Video Preview: video file not found: {src}")
        if os.path.isdir(src):
            raise IsADirectoryError(f"Tela Video Preview: video_path is a directory, need a file path: {src}")
        if os.path.splitext(src)[1].lower() not in _VIDEO_EXT:
            raise ValueError(f"Tela Video Preview: not a supported video file: {src}")

        output_root = os.path.abspath(folder_paths.get_output_directory())
        subfolder, filename = "", ""
        shown_path = src

        # Already inside ComfyUI's output dir -> serve in place, no copy.
        try:
            rel = os.path.relpath(src, output_root)
        except ValueError:
            rel = None
        if rel and not rel.startswith("..") and not os.path.isabs(rel):
            rel = rel.replace(os.sep, "/")
            subfolder, filename = os.path.split(rel)

        if not filename:
            prefix = (filename_prefix or "tela").strip() or "tela"
            # Ask ComfyUI for a collision-free counter under output/<prefix dirs>/.
            full_folder, base, counter, sub, _ = folder_paths.get_save_image_path(prefix, output_root)
            os.makedirs(full_folder, exist_ok=True)
            ext = os.path.splitext(src)[1].lower() or ".mp4"
            filename = f"{base}_{counter:05d}_{ext}"
            dest = os.path.join(full_folder, filename)
            try:
                os.link(src, dest)          # cheap same-filesystem link
            except OSError:
                shutil.copy2(src, dest)    # cross-filesystem fallback
            subfolder = sub.replace(os.sep, "/").strip("/")
            shown_path = dest

        meta = _probe_video(shown_path)
        meta.setdefault("fps", 24.0)
        meta.setdefault("frame_count", 0)
        entry = {"filename": filename, "subfolder": subfolder, "type": "output", "metadata": meta}
        return {"ui": {"images": [entry], "animated": [True]}, "result": (shown_path,)}


NODE_CLASS_MAPPINGS = {"TelaVideoPreview": TelaVideoPreview}
NODE_DISPLAY_NAME_MAPPINGS = {"TelaVideoPreview": "Tela 视频预览"}
