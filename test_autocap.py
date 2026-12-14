#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبارات توقيت الكابشن. شغّلها كده:

    python3 test_autocap.py
"""

import array
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

import autocap


def write_wav(path, seconds, bursts, rate=16000):
    """ملف WAV فيه "كلام" (نغمات) وسكوت، عشان نختبر اللقط."""
    total = int(seconds * rate)
    data = array.array("h", [0] * total)
    for start, length in bursts:
        first = int(start * rate)
        last = int((start + length) * rate)
        for index in range(first, min(last, total)):
            moment = index / float(rate)
            value = 0.4 * math.sin(2 * math.pi * 180 * moment)
            data[index] = int(value * 32000)
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(data.tobytes())


class TestAudio(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_read_wav_returns_samples_and_rate(self):
        path = os.path.join(self.dir, "a.wav")
        write_wav(path, 1.0, [(0.1, 0.5)])
        samples, rate = autocap.read_wav(path)
        self.assertEqual(rate, 16000)
        self.assertEqual(len(samples), 16000)

    def test_detect_speech_finds_the_bursts(self):
        path = os.path.join(self.dir, "b.wav")
        write_wav(path, 4.0, [(0.5, 1.0), (2.5, 1.0)])
        samples, rate = autocap.read_wav(path)
        regions = autocap.detect_speech(autocap.frame_energies(samples, rate))
        self.assertEqual(len(regions), 2)
        self.assertAlmostEqual(regions[0][0], 0.5, delta=0.1)
        self.assertAlmostEqual(regions[1][1], 3.5, delta=0.1)

    def test_silence_has_no_speech(self):
        path = os.path.join(self.dir, "c.wav")
        write_wav(path, 2.0, [])
        samples, rate = autocap.read_wav(path)
        self.assertEqual(autocap.detect_speech(autocap.frame_energies(samples, rate)), [])

    def test_pauses_between_regions(self):
        pauses = autocap.pauses_between([(0.5, 1.5), (2.5, 3.5)])
        self.assertEqual(len(pauses), 1)
        self.assertAlmostEqual(pauses[0][2], 2.0, delta=0.01)


class TestText(unittest.TestCase):
    def test_short_line_stays_one_caption(self):
        self.assertEqual(autocap._split_long("جملة قصيرة"), ["جملة قصيرة"])

    def test_long_line_is_split(self):
        line = "النهاردة هنتكلم عن حاجة بسيطة، وفيها معلومة مهمة جداً عن المدينة القديمة"
        parts = autocap._split_long(line, 40)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(part) <= 40 for part in parts))

    def test_no_words_are_lost(self):
        line = "كلمة " * 30
        parts = autocap._split_long(line.strip(), 40)
        self.assertEqual(" ".join(parts).split(), line.split())

    def test_script_blocks(self):
        path = os.path.join(tempfile.mkdtemp(), "s.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("مقطع أول.\n\nمقطع تاني.\n")
        blocks = autocap.read_script(path)
        self.assertEqual(blocks, ["مقطع أول.", "مقطع تاني."])
        os.remove(path)


class TestAlignment(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_one_file_per_block_uses_its_own_span(self):
        paths = []
        for index, bursts in enumerate([[(0.3, 1.0)], [(0.2, 1.2)]]):
            path = os.path.join(self.dir, "p%d.wav" % index)
            write_wav(path, 3.0, bursts)
            paths.append(path)
        captions, report = autocap.build_captions(["مقطع أول", "مقطع تاني"], paths)
        self.assertEqual(len(captions), 2)
        self.assertLess(captions[0]["start"], 1.0)
        self.assertGreater(captions[1]["start"], 3.0)
        self.assertEqual(len(report["block_spans"]), 2)

    def test_captions_do_not_overlap(self):
        path = os.path.join(self.dir, "one.wav")
        write_wav(path, 8.0, [(0.4, 1.2), (2.0, 1.5), (4.5, 1.0), (6.2, 1.2)])
        captions, _ = autocap.build_captions(
            ["مقطع أول طويل شوية عشان يتقسم", "مقطع تاني برضه طويل شوية"], [path])
        for first, second in zip(captions, captions[1:]):
            self.assertLessEqual(first["end"], second["start"] + 0.01)

    def test_srt_format(self):
        srt = autocap.to_srt([{"index": 1, "start": 1.5, "end": 3.25, "text": "أهلاً"}])
        self.assertIn("00:00:01,500 --> 00:00:03,250", srt)
        self.assertIn("أهلاً", srt)

    def test_empty_audio_raises(self):
        path = os.path.join(self.dir, "silence.wav")
        write_wav(path, 1.0, [])
        with self.assertRaises(ValueError):
            autocap.build_captions(["كلام"], [path])


class TestFfmpegCommand(unittest.TestCase):
    def test_burn_command_has_both_inputs_and_subtitles(self):
        args = autocap.build_ffmpeg_args("in.mp4", "caps.srt", "out.mp4",
                                         narration="voice.wav", font_px=64, margin_px=270)
        text = " ".join(args)
        self.assertIn("in.mp4", text)
        self.assertIn("voice.wav", text)
        self.assertIn("subtitles=", text)
        self.assertIn("libx264", text)

    def test_pixel_sizes_are_converted(self):
        self.assertEqual(autocap.px_to_style(288, 1920), 43)
        self.assertEqual(autocap.px_to_style(1920, 1920), 288)

    def test_video_audio_path_needs_no_second_input(self):
        args = autocap.build_ffmpeg_args("in.mp4", "caps.srt", "out.mp4")
        self.assertEqual(args.count("-i"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
