#!/usr/bin/env python3
"""Build a vertical scary-story Short from a story JSON file.

Usage: python3 make_short.py story.json out.mp4

story.json:
{
  "title": "...",
  "lines": [
    {"text": "Narrated line shown as subtitle."},
    {"text": "Narrated line.", "phone": "Text shown in a phone message bubble"}
  ]
}
Needs: ffmpeg, espeak-ng with the mbrola-us2 voice (apt-get install espeak-ng mbrola mbrola-us2).
"""
import json, os, subprocess, sys, tempfile, textwrap, wave, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
SR = 22050
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
ENC = ["-c:v", "libx264", "-crf", "26", "-maxrate", "5M", "-bufsize", "10M", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def tts(text, path):
    run(["espeak-ng", "-v", "mb-us2", "-s", "132", "-p", "35", "-w", path, text])
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def background(seed):
    rnd = random.Random(seed)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W * rnd.uniform(0.35, 0.65), H * rnd.uniform(0.3, 0.5)
    d = np.sqrt((x - cx) ** 2 + ((y - cy) * 0.8) ** 2) / (H * 0.7)
    glow = np.clip(1 - d, 0, 1) ** 2.2
    tint = np.array([18, 24, 38], np.float32) if seed % 2 else np.array([30, 14, 18], np.float32)
    img = glow[..., None] * tint * 2.2 + 4
    # faint window-frame silhouette for atmosphere
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    if seed % 3 == 0:
        x0 = int(W * rnd.uniform(0.2, 0.5)); y0 = int(H * 0.12)
        dr.rectangle([x0, y0, x0 + 420, y0 + 620], outline=(40, 46, 60), width=10)
        dr.line([x0 + 210, y0, x0 + 210, y0 + 620], fill=(40, 46, 60), width=10)
        dr.line([x0, y0 + 310, x0 + 420, y0 + 310], fill=(40, 46, 60), width=10)
    return im.filter(ImageFilter.GaussianBlur(6))


def fit_lines(text, font, maxw, dr):
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if dr.textlength(t, font=font) <= maxw:
            cur = t
        else:
            lines.append(cur); cur = wd
    if cur:
        lines.append(cur)
    return lines


def draw_text_block(dr, text, font, cy, fill=(240, 240, 240)):
    lines = fit_lines(text, font, W - 160, dr)
    lh = font.size + 22
    y = cy - lh * len(lines) / 2
    for ln in lines:
        tw = dr.textlength(ln, font=font)
        x = (W - tw) / 2
        dr.text((x, y), ln, font=font, fill=fill, stroke_width=6, stroke_fill=(0, 0, 0))
        y += lh


def draw_phone(im, msg):
    px, py, pw, ph = 250, 330, 580, 900
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).rounded_rectangle([px - 40, py - 40, px + pw + 40, py + ph + 40], 90, fill=60)
    glow = glow.filter(ImageFilter.GaussianBlur(60))
    im.paste(Image.new("RGB", (W, H), (90, 110, 150)), (0, 0), glow)
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([px, py, px + pw, py + ph], 60, fill=(8, 8, 12), outline=(70, 70, 80), width=8)
    dr.rounded_rectangle([px + 25, py + 70, px + pw - 25, py + ph - 70], 30, fill=(16, 18, 24))
    dr.text((px + 60, py + 100), "Me", font=ImageFont.truetype(REG, 30), fill=(150, 160, 180))
    f = ImageFont.truetype(REG, 38)
    lines = fit_lines(msg, f, pw - 170, dr)
    bh = len(lines) * 50 + 40
    bx, by = px + 50, py + 180
    dr.rounded_rectangle([bx, by, px + pw - 60, by + bh], 28, fill=(52, 120, 246))
    for i, ln in enumerate(lines):
        dr.text((bx + 28, by + 20 + i * 50), ln, font=f, fill=(255, 255, 255))
    return im


def frame(i, line, title=None):
    im = background(i)
    if line.get("phone"):
        im = draw_phone(im, line["phone"])
    dr = ImageDraw.Draw(im)
    if title:
        draw_text_block(dr, title.upper(), ImageFont.truetype(SERIF, 72), 330, fill=(200, 30, 30))
    sub_y = 1450 if line.get("phone") else 960
    draw_text_block(dr, line["text"], ImageFont.truetype(BOLD, 66), sub_y)
    return im


def ambient(dur, buzz_at=None):
    n = int(dur * SR)
    t = np.arange(n) / SR
    drone = 0.18 * np.sin(2 * np.pi * 55 * t) + 0.12 * np.sin(2 * np.pi * 58.3 * t)
    drone *= 0.6 + 0.4 * np.sin(2 * np.pi * 0.07 * t)
    noise = np.random.default_rng(1).standard_normal(n)
    noise = np.convolve(noise, np.ones(200) / 200, mode="same") * 0.6
    a = drone + noise
    a *= np.clip(t / 2.0, 0, 1) * np.clip((dur - t) / 1.5, 0, 1)
    if buzz_at is not None:
        for k in range(3):
            s = int((buzz_at + k * 0.45) * SR); e = min(n, s + int(0.25 * SR))
            tt = np.arange(e - s) / SR
            a[s:e] += 0.5 * np.sign(np.sin(2 * np.pi * 150 * tt)) * np.sin(2 * np.pi * 2 * tt / 0.5)
    return (np.clip(a, -1, 1) * 0.35 * 32767).astype(np.int16)


def main(story_path, out):
    story = json.load(open(story_path))
    tmp = tempfile.mkdtemp()
    scenes, voices, t = [], [], 0.6
    starts = []
    for i, line in enumerate(story["lines"]):
        wav = os.path.join(tmp, f"v{i}.wav")
        d = tts(line["text"], wav)
        dur = d + 0.45
        starts.append(t); voices.append(wav)
        im = frame(i, line, story["title"] if i == 0 else None)
        png = os.path.join(tmp, f"f{i}.png"); im.save(png)
        lead = 0.6 if i == 0 else 0
        sdur = dur + lead + (1.8 if i == len(story["lines"]) - 1 else 0)
        vf = (f"format=yuv420p,loop=-1:1,trim=duration={sdur:.3f},"
              f"noise=alls=8:allf=t,eq=brightness='0.025*sin(t*11)*sin(t*3.1)':eval=frame,"
              f"vignette=PI/4")
        if i == len(story["lines"]) - 1:
            vf += f",fade=t=out:st={sdur-1.2:.3f}:d=1.2"
        part = os.path.join(tmp, f"s{i}.tmp.mp4")
        run(["ffmpeg", "-y", "-framerate", str(FPS), "-i", png, "-vf", vf, *ENC, part])
        os.rename(part, part.replace(".tmp.mp4", ".mp4"))
        scenes.append(part.replace(".tmp.mp4", ".mp4"))
        t += dur + (lead if i else 0)
    total = t + 1.8
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{s}'\n" for s in scenes))
    silent = os.path.join(tmp, "video.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", silent])
    amb = os.path.join(tmp, "amb.wav")
    buzz = starts[-1] + 2.2 if story.get("buzz_end") else None
    with wave.open(amb, "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(ambient(total, buzz).tobytes())
    inputs, filt = ["-i", silent, "-i", amb], []
    for k, (v, s) in enumerate(zip(voices, starts)):
        inputs += ["-i", v]
        ms = int(s * 1000)
        filt.append(f"[{k+2}:a]aresample={SR},adelay={ms}|{ms},volume=1.6[a{k}]")
    mix = "".join(f"[a{k}]" for k in range(len(voices)))
    filt.append(f"[1:a]{mix}amix=inputs={len(voices)+1}:normalize=0,aecho=0.6:0.5:60:0.25,alimiter[aout]")
    tmp_out = out + ".tmp.mp4"
    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filt), "-map", "0:v", "-map", "[aout]",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", tmp_out])
    os.rename(tmp_out, out)
    print(out, f"{total:.1f}s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
