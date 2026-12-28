"""FFmpeg-based video & audio assembler combining multi-engine outputs with Arabic RTL captions."""

from __future__ import annotations

import asyncio
import subprocess
import textwrap
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from app.models import AdScript, SceneSpec
from app.providers.visual_providers import dimensions_for_ratio

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoKufiArabic-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _load_arabic_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _text_kwargs() -> dict:
    return {"direction": "rtl", "language": "ar"}


def _wrap_ar(text: str, max_chars: int) -> List[str]:
    words = text.split()
    if not words:
        return []
    lines: List[str] = []
    current: List[str] = []
    for w in words:
        cand = " ".join(current + [w])
        if len(cand) <= max_chars or not current:
            current.append(w)
        else:
            lines.append(" ".join(current))
            current = [w]
    if current:
        lines.append(" ".join(current))
    return lines[:3]


def _render_caption_overlay(
    scene: SceneSpec,
    script: AdScript,
    width: int,
    height: int,
    out_png: Path,
    include_captions: bool,
    is_last: bool,
) -> Path:
    """Create a sleek transparent RGBA overlay with native HarfBuzz Arabic RTL typography."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    tk = _text_kwargs()

    is_vertical = height > width
    base_unit = min(width, height)

    # Top minimal editorial brand mark
    brand_font = _load_arabic_font(max(20, int(base_unit * 0.036)))
    brand_text = script.brand_name
    bb = draw.textbbox((0, 0), brand_text, font=brand_font, **tk)
    bw = bb[2] - bb[0]
    bh = bb[3] - bb[1]
    pad_x = int(base_unit * 0.038)
    pad_y = int(base_unit * 0.018)
    top_y = int(height * (0.06 if is_vertical else 0.055))
    bx2 = width - int(width * 0.06)
    bx1 = bx2 - bw - pad_x * 2
    by2 = top_y + bh + pad_y * 2
    draw.rounded_rectangle(
        (bx1, top_y, bx2, by2),
        radius=999,
        fill=(14, 15, 19, 185),
        outline=(229, 169, 76, 155),
        width=2,
    )
    draw.text(
        (bx1 + pad_x - bb[0], top_y + pad_y - bb[1]),
        brand_text,
        font=brand_font,
        fill=(244, 242, 237, 255),
        **tk,
    )

    if include_captions:
        eyebrow_font = _load_arabic_font(max(18, int(base_unit * 0.028)))
        eyebrow = scene.title
        eb = draw.textbbox((0, 0), eyebrow, font=eyebrow_font, **tk)
        ew = eb[2] - eb[0]
        eh = eb[3] - eb[1]

        cap_font = _load_arabic_font(max(24, int(base_unit * 0.044)))
        max_chars = 26 if is_vertical else 42
        lines = _wrap_ar(scene.narration, max_chars=max_chars)

        line_boxes = [draw.textbbox((0, 0), ln, font=cap_font, **tk) for ln in lines]
        line_widths = [b[2] - b[0] for b in line_boxes]
        line_heights = [b[3] - b[1] for b in line_boxes]

        gap = int(base_unit * 0.02)
        total_h = sum(line_heights) + gap * max(0, len(line_heights) - 1)
        bottom_anchor = int(height * (0.88 if is_vertical else 0.89))
        y_start = bottom_anchor - total_h

        max_lw = max(line_widths) if line_widths else 220
        plate_w = min(int(width * 0.90), max(max_lw, ew) + int(base_unit * 0.10))
        plate_x1 = (width - plate_w) // 2
        plate_y1 = y_start - eh - int(base_unit * 0.068)
        plate_y2 = bottom_anchor + int(base_unit * 0.042)
        draw.rounded_rectangle(
            (plate_x1, plate_y1, plate_x1 + plate_w, plate_y2),
            radius=int(base_unit * 0.032),
            fill=(10, 11, 14, 175),
            outline=(255, 255, 255, 34),
            width=1,
        )

        # Amber eyebrow accent label
        ey_x = (width - ew) // 2 - eb[0]
        ey_y = plate_y1 + int(base_unit * 0.028) - eb[1]
        draw.text((ey_x, ey_y), eyebrow, font=eyebrow_font, fill=(229, 169, 76, 255), **tk)

        cur_y = y_start
        for ln, box, lw, lh in zip(lines, line_boxes, line_widths, line_heights):
            tx = (width - lw) // 2 - box[0]
            ty = cur_y - box[1]
            draw.text((tx + 2, ty + 2), ln, font=cap_font, fill=(0, 0, 0, 185), **tk)
            draw.text((tx, ty), ln, font=cap_font, fill=(247, 245, 240, 255), **tk)
            cur_y += lh + gap

    # Clean CTA stamp on final scene
    if is_last and script.cta:
        cta_font = _load_arabic_font(max(20, int(base_unit * 0.036)))
        cta_txt = script.cta
        cb = draw.textbbox((0, 0), cta_txt, font=cta_font, **tk)
        cw = cb[2] - cb[0]
        ch = cb[3] - cb[1]
        c_pad_x = int(base_unit * 0.058)
        c_pad_y = int(base_unit * 0.022)
        cx1 = (width - cw) // 2 - c_pad_x
        cx2 = (width + cw) // 2 + c_pad_x
        cy1 = int(height * (0.44 if is_vertical else 0.43))
        draw.rounded_rectangle(
            (cx1, cy1, cx2, cy1 + ch + c_pad_y * 2),
            radius=999,
            fill=(229, 169, 76, 242),
        )
        draw.text(
            (cx1 + c_pad_x - cb[0], cy1 + c_pad_y - cb[1]),
            cta_txt,
            font=cta_font,
            fill=(16, 14, 10, 255),
            **tk,
        )

    img.save(out_png, format="PNG")
    return out_png


def _render_scene_segment(
    scene: SceneSpec,
    overlay_png: Path,
    out_mp4: Path,
    width: int,
    height: int,
    fps: int = 24,
) -> float:
    """Render one scene combining visual source + voiceover audio + caption overlay."""
    duration = max(2.8, float(scene.audio_duration or scene.duration_hint or 4.5) + 0.45)
    frames = max(int(duration * fps), fps * 2)

    if scene.visual_kind == "video" and scene.visual_path and Path(scene.visual_path).exists():
        # Combine stock/AI video clip + overlay + voiceover
        vf = (
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,fps={fps},"
            f"eq=contrast=1.06:saturation=0.92:brightness=-0.04,"
            f"fade=t=in:st=0:d=0.35,fade=t=out:st={max(0.5, duration - 0.35):.2f}:d=0.35[bg];"
            f"[bg][1:v]overlay=0:0:format=auto[v]"
        )
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", str(scene.visual_path),
            "-i", str(overlay_png),
            "-i", str(scene.audio_path),
            "-filter_complex", vf,
            "-map", "[v]", "-map", "2:a",
            "-af", f"apad=whole_dur={duration:.2f}",
            "-t", f"{duration:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-crf", "22",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
            str(out_mp4),
        ]
    else:
        # Smooth Ken Burns motion on cinema still + crisp Arabic overlay + voiceover
        if scene.index % 2 == 1:
            z_expr = "min(zoom+0.0012,1.10)"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        else:
            z_expr = "if(eq(on,1),1.10,max(1.0,zoom-0.0011))"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"

        # Oversample slightly before zoompan for silky-smooth sub-pixel motion
        up_w, up_h = int(width * 1.15), int(height * 1.15)
        vf = (
            f"[0:v]scale={up_w}:{up_h}:force_original_aspect_ratio=increase,"
            f"crop={up_w}:{up_h},"
            f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps},"
            f"setsar=1,fade=t=in:st=0:d=0.35,fade=t=out:st={max(0.5, duration - 0.35):.2f}:d=0.35[bg];"
            f"[bg][1:v]overlay=0:0:format=auto[v]"
        )
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", str(scene.visual_path),
            "-i", str(overlay_png),
            "-i", str(scene.audio_path),
            "-filter_complex", vf,
            "-map", "[v]", "-map", "2:a",
            "-af", f"apad=whole_dur={duration:.2f}",
            "-t", f"{duration:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-crf", "22",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
            str(out_mp4),
        ]

    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    return duration


async def assemble_final_ad(
    script: AdScript,
    scenes: List[SceneSpec],
    aspect_ratio: str,
    job_dir: Path,
    music_path: Optional[Path],
    include_captions: bool,
) -> Tuple[Path, float]:
    """Assemble all scenes + voiceover tracks + ambient music into a final polished MP4."""
    width, height = dimensions_for_ratio(aspect_ratio)
    segment_paths: List[Path] = []
    total_duration = 0.0

    for idx, scene in enumerate(scenes):
        overlay_png = job_dir / f"overlay_{scene.index}.png"
        await asyncio.to_thread(
            _render_caption_overlay,
            scene,
            script,
            width,
            height,
            overlay_png,
            include_captions,
            idx == len(scenes) - 1,
        )
        seg_mp4 = job_dir / f"segment_{scene.index}.mp4"
        seg_dur = await asyncio.to_thread(
            _render_scene_segment, scene, overlay_png, seg_mp4, width, height
        )
        segment_paths.append(seg_mp4)
        total_duration += seg_dur

    concat_list = job_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.name}'" for p in segment_paths),
        encoding="utf-8",
    )

    joined_mp4 = job_dir / "joined.mp4"
    await asyncio.to_thread(
        subprocess.run,
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy", str(joined_mp4),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=True,
    )

    final_mp4 = job_dir / "final_ad.mp4"
    if music_path and music_path.exists():
        # Mix voiceover cleanly on top of soft ambient music with smooth fade-out
        fade_start = max(0.5, total_duration - 1.8)
        cmd = [
            "ffmpeg", "-y",
            "-i", str(joined_mp4),
            "-stream_loop", "-1", "-i", str(music_path),
            "-filter_complex",
            (
                f"[1:a]volume=0.16,afade=t=in:st=0:d=1.0,afade=t=out:st={fade_start:.2f}:d=1.8[m];"
                f"[0:a][m]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]"
            ),
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(final_mp4),
        ]
        await asyncio.to_thread(subprocess.run, cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    else:
        await asyncio.to_thread(
            subprocess.run,
            [
                "ffmpeg", "-y", "-i", str(joined_mp4),
                "-c", "copy", "-movflags", "+faststart", str(final_mp4),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=True,
        )

    joined_mp4.unlink(missing_ok=True)
    return final_mp4, round(total_duration, 2)
