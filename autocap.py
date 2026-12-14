#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""توقيت الكابشن من الصوت — Arabic reel caption timer.

بياخد نص التعليق + الصوت (WAV أو فيديو)، وبيطلع:
  - توقيت بداية ونهاية كل سطر من الصوت نفسه (onset detection)،
  - ملف SRT جاهز للرفع أو للحرق،
  - ملف JSON بالتوقيتات كلها،
  - أمر ffmpeg جاهز يحرق الكابشن ويظبط الصوت على الصورة.

الاستخدام:
    python3 autocap.py --script script.txt --audio seg1.wav seg2.wav --out captions.srt

أو من فيديو واحد (بيستخرج الصوت بـ ffmpeg الأول):
    python3 autocap.py --script script.txt --video reel.mp4 --out captions.srt --burn out.mp4

مفيش مكتبات خارجية: wave و array من بايثون بس. ffmpeg محتاجينه للحرق بس.
"""

import argparse
import array
import json
import os
import shutil
import subprocess
import sys
import wave

HOP = 0.01          # كل قد إيه بنقيس الطاقة (ثانية)
WINDOW = 0.025      # طول النافذة اللي بنحسب عليها الطاقة
MIN_GAP = 0.18      # أقل سكوت يفصل بين كلمتين
MIN_SEGMENT = 0.12  # أقل حاجة نعتبرها كلام
REL_THRESHOLD = 0.06  # نسبة من أعلى طاقة نعتبرها كلام


def _decode(frames, width, channels):
    """بنحوّل البايتات لأرقام عايمة من -1 لـ 1."""
    if width == 1:
        samples = [(value - 128) / 128.0 for value in frames]
    elif width == 2:
        raw = array.array("h")
        raw.frombytes(frames)
        samples = [value / 32768.0 for value in raw]
    elif width == 4:
        raw = array.array("i")
        raw.frombytes(frames)
        samples = [value / 2147483648.0 for value in raw]
    elif width == 3:
        samples = []
        for index in range(0, len(frames) - 2, 3):
            value = frames[index] | (frames[index + 1] << 8) | (frames[index + 2] << 16)
            if value & 0x800000:
                value -= 0x1000000
            samples.append(value / 8388608.0)
    else:
        raise ValueError("عرض عيّنة مش مدعوم: %d بايت" % width)

    if channels > 1:
        mixed = []
        for index in range(0, len(samples) - channels + 1, channels):
            mixed.append(sum(samples[index:index + channels]) / float(channels))
        return mixed
    return samples


def read_wav(path):
    """بيقرا WAV ويرجّع (العيّنات، معدل العينات)."""
    with wave.open(path, "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    return _decode(frames, width, channels), rate


def frame_energies(samples, rate, hop=HOP, window=WINDOW):
    """طاقة الصوت في كل جزء صغير (RMS)."""
    hop_size = max(1, int(rate * hop))
    window_size = max(1, int(rate * window))
    energies = []
    for start in range(0, len(samples), hop_size):
        chunk = samples[start:start + window_size]
        if not chunk:
            break
        total = 0.0
        for value in chunk:
            total += value * value
        energies.append((total / len(chunk)) ** 0.5)
    return energies


def detect_speech(energies, hop=HOP, min_gap=MIN_GAP, min_segment=MIN_SEGMENT,
                  rel=REL_THRESHOLD):
    """بيطلع أجزاء الكلام من الطاقة: كل جزء (بداية، نهاية) بالثواني."""
    if not energies:
        return []
    ordered = sorted(energies)
    noise = ordered[int(len(ordered) * 0.15)]
    peak = ordered[int(len(ordered) * 0.97)]
    threshold = max(noise * 2.5, peak * rel, 1e-4)

    regions = []
    start = None
    for index, energy in enumerate(energies):
        if energy >= threshold and start is None:
            start = index
        elif energy < threshold and start is not None:
            regions.append([start * hop, index * hop])
            start = None
    if start is not None:
        regions.append([start * hop, len(energies) * hop])

    merged = []
    for region in regions:
        if merged and region[0] - merged[-1][1] < min_gap:
            merged[-1][1] = region[1]
        else:
            merged.append(region)
    return [(round(a, 3), round(b, 3)) for a, b in merged if b - a >= min_segment]


def pauses_between(regions):
    """السكوت اللي بين أجزاء الكلام: (بداية السكوت، نهايته، وسطه)."""
    return [(regions[i][1], regions[i + 1][0], (regions[i][1] + regions[i + 1][0]) / 2.0)
            for i in range(len(regions) - 1)]


# ---------------------------------------------------------------------------
# 2) النص: مقاطع، وبعدين سطور كابشن
# ---------------------------------------------------------------------------

MAX_CHARS = 42  # أقصى طول سطر كابشن قبل ما نقسمه


def read_script(path):
    """نص التعليق مقسّم لمقاطع (سطر فاضي بين كل مقطع)."""
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    blocks = [block.strip() for block in text.replace("\r\n", "\n").split("\n\n")]
    return [block for block in blocks if block]


def _split_keep(text):
    """بنقسّم عند علامات الترقيم وبنحتفظ بيها مع الكلمة اللي قبلها."""
    pieces = []
    current = ""
    for char in text:
        current += char
        if char in "،,.؟!…:;":
            pieces.append(current.strip())
            current = ""
    if current.strip():
        pieces.append(current.strip())
    return [piece for piece in pieces if piece]


def _split_long(block, max_chars=MAX_CHARS):
    """بنقسّم المقطع لسطور كابشن: عند علامة الترقيم الأول، وبعدين عند الكلام."""
    block = " ".join(block.split())
    if len(block) <= max_chars:
        return [block]

    parts = []
    current = ""
    for piece in _split_keep(block):
        candidate = (current + " " + piece).strip() if current else piece
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            parts.append(current)
        current = piece.strip()
        while len(current) > max_chars:
            cut = current.rfind(" ", 0, max_chars)
            if cut <= 0:
                cut = max_chars
            parts.append(current[:cut].strip())
            current = current[cut:].strip()
    if current:
        parts.append(current)
    return [part for part in parts if part]


def chunk_script(blocks, max_chars=MAX_CHARS):
    """لكل مقطع: السطور اللي هتظهر على الشاشة."""
    return [_split_long(block, max_chars) for block in blocks]


# ---------------------------------------------------------------------------
# 3) التوقيت: بنوزّع السطور على أجزاء الكلام
# ---------------------------------------------------------------------------

SNAP_WINDOW = 0.35  # لو فيه سكوت قريب من الحد، بنحرّك الحد عليه


def _weights(chunks):
    return [max(1, len(chunk)) for chunk in chunks]


def _snap(moment, pauses):
    """بنقرّب اللحظة على وسط أقرب سكوت، لو السكوت قريب."""
    best = None
    for _, _, center in pauses:
        distance = abs(center - moment)
        if distance <= SNAP_WINDOW and (best is None or distance < best[0]):
            best = (distance, center)
    return best[1] if best else moment


def allocate(chunks, start, end, pauses):
    """بنقسّم مدة (start، end) على السطور بنسبة طول كل سطر."""
    weights = _weights(chunks)
    total = float(sum(weights))
    captions = []
    cursor = start
    elapsed = 0
    for index, chunk in enumerate(chunks):
        elapsed += weights[index]
        boundary = start + (end - start) * (elapsed / total)
        if index < len(chunks) - 1:
            boundary = _snap(boundary, pauses)
        captions.append({"start": round(cursor, 2), "end": round(boundary, 2), "text": chunk})
        cursor = boundary
    return captions


def allocate_in_regions(chunks, regions, pauses):
    """توزيع السطور على أجزاء الكلام نفسها، مش على الوقت كله."""
    if not regions:
        return []
    w = _weights(chunks)
    tot = float(sum(w))
    speech = sum(end - st for st, end in regions)
    budgets = [x / tot * speech for x in w]
    caps = []
    i = 0
    rem = budgets[0]
    start = None
    last = regions[0][0]
    for rs, re in regions:
        if i >= len(chunks):
            break
        if start is None:
            start = rs
        pos = rs
        while i < len(chunks) and pos < re - 1e-9:
            room = re - pos
            if rem <= room + 1e-9:
                pos += rem
                caps.append({"start": round(start, 2), "end": round(pos, 2), "text": chunks[i]})
                i += 1
                last = pos
                if i >= len(chunks):
                    break
                rem = budgets[i]
                start = pos
                continue
            if rem <= room + budgets[i] * 0.5 and i < len(chunks) - 1:
                caps.append({"start": round(start, 2), "end": round(re, 2), "text": chunks[i]})
                i += 1
                last = re
                if i >= len(chunks):
                    break
                rem = budgets[i]
                start = None
                break
            rem -= room
            pos = re
    while i < len(chunks):
        caps.append({"start": round(last, 2), "end": round(last + 0.6, 2), "text": chunks[i]})
        last += 0.6
        i += 1
    return caps


def _load_audio(path):
    """بيقرا ملف صوت: WAV على طول، أو أي حاجة تانية بـ ffmpeg."""
    if path.lower().endswith(".wav"):
        return read_wav(path)
    temp = os.path.join(_temp_dir(), "autocap-%s.wav" % os.path.basename(path))
    _ffmpeg(["-y", "-i", path, "-ac", "1", "-ar", "16000", temp])
    return read_wav(temp)


def _temp_dir():
    path = os.path.join(os.path.expanduser("~"), ".autocap")
    if not os.path.isdir(path):
        os.makedirs(path)
    return path


def build_captions(blocks, audio_paths):
    """بيرجّع (الكابشنز، تقرير أجزاء الكلام)."""
    chunks_per_block = chunk_script(blocks)

    regions_all = []
    offsets = []
    total_duration = 0.0
    for path in audio_paths:
        samples, rate = _load_audio(path)
        regions = detect_speech(frame_energies(samples, rate))
        duration = len(samples) / float(rate) if rate else 0.0
        offsets.append((total_duration, regions, duration, path))
        regions_all.extend([(a + total_duration, b + total_duration) for a, b in regions])
        total_duration += duration

    pauses = pauses_between(regions_all)
    if not regions_all:
        raise ValueError("مفيش كلام اتلقط في الصوت — اتأكد إن الملف فيه تعليق.")

    if len(offsets) == len(chunks_per_block):
        spans = []
        for offset, regions, duration, _ in offsets:
            if regions:
                spans.append((offset + regions[0][0], offset + regions[-1][1]))
            else:
                spans.append((offset, offset + duration))
    else:
        speech_start = regions_all[0][0]
        speech_end = regions_all[-1][1]
        spans = _distribute_blocks_by_pauses(chunks_per_block, regions_all, pauses)

    captions = []
    for block_index, chunks in enumerate(chunks_per_block):
        start, end = spans[block_index]
        inside = [(a, b) for a, b in regions_all if b > start and a < end]
        if inside:
            captions.extend(allocate_in_regions(chunks, inside, pauses))
        else:
            captions.extend(allocate(chunks, start, end, pauses))

    captions.sort(key=lambda item: item["start"])
    for index, caption in enumerate(captions, start=1):
        caption["index"] = index
        if caption["end"] <= caption["start"]:
            caption["end"] = round(caption["start"] + 0.4, 2)

    report = {
        "audio_files": [path for path in audio_paths],
        "speech_regions": [[round(a, 2), round(b, 2)] for a, b in regions_all],
        "pauses": [[round(a, 2), round(b, 2)] for a, b, _ in pauses],
        "total_duration": round(total_duration, 2),
        "block_spans": [[round(a, 2), round(b, 2)] for a, b in spans],
    }
    return captions, report


def _distribute_blocks_by_pauses(chunks_per_block, regions, pauses):
    """بنقطّع المقاطع على أطول سكتات في الصوت.

    بدل ما نفترض إن كل مقطع بنفس الطول، بنشوف السكوت الطويل (اللي بيبان
    إن المتكلم وقف خالص) ونقطّع عليه. ده بيقرّب التوقيت جدًا من الحقيقة.
    """
    needed = len(chunks_per_block) - 1
    if needed <= 0 or len(pauses) < needed:
        weights = [sum(_weights(chunks)) for chunks in chunks_per_block]
        return _distribute_blocks(chunks_per_block, regions[0][0], regions[-1][1], pauses)

    longest = sorted(pauses, key=lambda item: item[1] - item[0], reverse=True)[:needed]
    longest.sort(key=lambda item: item[2])
    bounds = [item[2] for item in longest]
    starts = [regions[0][0]] + bounds
    ends = bounds + [regions[-1][1]]
    return list(zip(starts, ends))


def _distribute_blocks(chunks_per_block, start, end, pauses):
    """لو الصوت ملف واحد: بنوزّع المقاطع على زمن الكلام كله."""
    weights = [sum(_weights(chunks)) for chunks in chunks_per_block]
    total = float(sum(weights)) or 1.0
    spans = []
    cursor = start
    elapsed = 0
    for index, weight in enumerate(weights):
        elapsed += weight
        boundary = start + (end - start) * (elapsed / total)
        if index < len(weights) - 1:
            boundary = _snap(boundary, pauses)
        spans.append((cursor, boundary))
        cursor = boundary
    return spans


def srt_time(seconds):
    total_ms = int(round(seconds * 1000))
    hours, rest = divmod(total_ms, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, millis = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def to_srt(captions):
    lines = []
    for caption in captions:
        lines.append(str(caption["index"]))
        lines.append("%s --> %s" % (srt_time(caption["start"]), srt_time(caption["end"])))
        lines.append(caption["text"])
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 4) ffmpeg: استخراج الصوت، وحرق الكابشن
# ---------------------------------------------------------------------------

DEFAULT_FONT = "Noto Naskh Arabic"


def _ffmpeg(args, dry_run=False):
    """بينفّذ ffmpeg وبيرجّع اللي اتكتب في الشاشة."""
    binary = shutil.which("ffmpeg")
    if not binary:
        raise RuntimeError("ffmpeg مش موجود على الجهاز — نزّله الأول.")
    command = [binary, "-hide_banner", "-loglevel", "error"] + args
    if dry_run:
        return " ".join(command)
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError("ffmpeg فشل:\n" + (result.stderr or "").strip()[-1200:])
    return result.stdout


def _escape_filter_path(path):
    """المسار جوه فلتر subtitles محتاج هروب خاص."""
    return path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def px_to_style(pixels, video_height):
    """كابشن libass بوحدات ٢٨٨، إحنا بنحسب بالبكسل ونحوّل."""
    return max(1, int(round(pixels * 288.0 / float(video_height))))


def subtitle_style(font=DEFAULT_FONT, size=26, margin=110):
    return ("FontName=%s,FontSize=%d,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            "BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=%d" % (font, size, margin))


def build_ffmpeg_args(video, srt_path, out_path, narration=None, font=DEFAULT_FONT,
                      size=(1080, 1920), font_px=64, margin_px=270, crf=20):
    """أمر ffmpeg جاهز: يحرق الكابشن ويحط التعليق مكان صوت الفيديو."""
    width, height = size
    style = subtitle_style(font=font, size=px_to_style(font_px, height),
                           margin=px_to_style(margin_px, height))
    filters = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
               "subtitles=%s:force_style='%s'"
               % (width, height, width, height, _escape_filter_path(srt_path), style))

    args = ["-y", "-i", video]
    if narration:
        args += ["-i", narration, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
    else:
        args += ["-map", "0:v:0", "-map", "0:a:0?", "-c:a", "copy"]
    args += ["-vf", filters, "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
             "-shortest", "-movflags", "+faststart", out_path]
    return args


def shell_command(args):
    """نفس الأمر بشكل ينفع يتلزق في التيرمنال."""
    pieces = []
    for piece in args:
        if any(char in piece for char in " '\"&|;<>()"):
            pieces.append("'" + piece.replace("'", "'\\''") + "'")
        else:
            pieces.append(piece)
    return "ffmpeg " + " ".join(pieces)


def font_available(font=DEFAULT_FONT):
    """الخط موجود على الجهاز؟ لو مش موجود الكابشن بيطلع مربعات."""
    lister = shutil.which("fc-list")
    if not lister:
        return None
    result = subprocess.run([lister], capture_output=True, text=True, encoding="utf-8")
    return font.lower() in (result.stdout or "").lower()


# ---------------------------------------------------------------------------
# 5) سطر الأوامر
# ---------------------------------------------------------------------------

def _warn_captions(captions):
    warnings = []
    for caption in captions:
        length = caption["end"] - caption["start"]
        if length < 0.45:
            warnings.append("سطر %d قصير أوي (%.2f ثانية): %s"
                            % (caption["index"], length, caption["text"][:30]))
        elif length > 5.0:
            warnings.append("سطر %d طويل (%.2f ثانية): %s"
                            % (caption["index"], length, caption["text"][:30]))
    return warnings


def main(argv=None):
    global MAX_CHARS
    parser = argparse.ArgumentParser(
        description="توقيت كابشن من الصوت: SRT + JSON + أمر ffmpeg جاهز.",
        epilog="مثال: python3 autocap.py --script script.txt --audio a.wav b.wav --out caps.srt",
    )
    parser.add_argument("--script", required=True, help="ملف نص التعليق (سطر فاضي بين كل مقطع)")
    parser.add_argument("--audio", nargs="*", default=[], help="ملفات الصوت بالترتيب")
    parser.add_argument("--video", help="فيديو ناخد منه الصوت، أو نحرق عليه")
    parser.add_argument("--out", default="captions.srt", help="ملف SRT (الافتراضي captions.srt)")
    parser.add_argument("--json-out", help="ملف JSON بالتوقيتات")
    parser.add_argument("--burn", help="ملف MP4 الناتج بعد حرق الكابشن")
    parser.add_argument("--font", default=DEFAULT_FONT, help="الخط المستخدم")
    parser.add_argument("--font-size", type=int, default=64, help="حجم الخط بالبكسل")
    parser.add_argument("--max-chars", type=int, default=MAX_CHARS, help="أقصى طول سطر كابشن")
    parser.add_argument("--crf", type=int, default=20, help="جودة الفيديو (أقل = أحسن)")
    parser.add_argument("--print-only", action="store_true", help="اطبع أمر ffmpeg من غير تنفيذ")
    args = parser.parse_args(argv)

    MAX_CHARS = args.max_chars

    blocks = read_script(args.script)
    if not blocks:
        print("النص فاضي.", file=sys.stderr)
        return 1

    audio_paths = list(args.audio)
    if not audio_paths:
        if not args.video:
            print("محتاج --audio أو --video.", file=sys.stderr)
            return 1
        audio_paths = [args.video]

    try:
        captions, report = build_captions(blocks, audio_paths)
    except (RuntimeError, ValueError) as error:
        print("مش عارف أطلع التوقيت: %s" % error, file=sys.stderr)
        return 2

    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(to_srt(captions))

    json_path = args.json_out or os.path.splitext(args.out)[0] + ".json"
    payload = dict(report)
    payload["captions"] = captions
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    print("الكابشن: %d سطر — %s" % (len(captions), args.out))
    print("التوقيتات: %s" % json_path)
    print("أجزاء الكلام اللي اتلقطت: %d — الصوت %.1f ثانية"
          % (len(report["speech_regions"]), report["total_duration"]))
    for caption in captions[:3]:
        print("  %s → %s  %s" % (srt_time(caption["start"])[:11],
                                 srt_time(caption["end"])[:11], caption["text"]))
    if len(captions) > 3:
        print("  ... و%d سطر كمان" % (len(captions) - 3))

    for warning in _warn_captions(captions):
        print("تنبيه: " + warning)

    if args.video:
        narration = args.audio[0] if args.audio else None
        burn_args = build_ffmpeg_args(args.video, args.out, args.burn or "out.mp4",
                                      narration=narration, font=args.font,
                                      font_px=args.font_size, crf=args.crf)
        print("\nأمر الحرق:")
        print(shell_command(burn_args))
        if args.burn and not args.print_only:
            if font_available(args.font) is False:
                print("تنبيه: الخط %s مش متسطّب — الكابشن ممكن يطلع مربعات." % args.font)
            _ffmpeg(burn_args)
            print("\nاتحرق: " + args.burn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
