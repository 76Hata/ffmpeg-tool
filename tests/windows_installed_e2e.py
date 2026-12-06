"""Exercise the installed GUI against real media and the real CPU speech model."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, os.environ['VIDEOTOOL_HOME'])
import app
from lib.ffmpeg_utils import get_ffmpeg_path, get_ffprobe_path

rootdir = Path(tempfile.mkdtemp(prefix='videotool-e2e-'))
# Keep the installed app's settings test separate from the runner's profile.
app.get_settings_path = lambda: rootdir / 'settings.json'
ffmpeg = get_ffmpeg_path()
ffprobe = get_ffprobe_path()
wav = rootdir / 'speech.wav'
# Windows' built-in speech synthesizer produces deterministic, intelligible audio.
script = '''Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SetOutputToWaveFile($env:VIDEOTOOL_E2E_WAV)
$s.Speak('Hello, this is a test of the video transcription system. The second slide describes the results.')
$s.Dispose()'''
os.environ['VIDEOTOOL_E2E_WAV'] = str(wav)
subprocess.run(['powershell', '-NoProfile', '-Command', script], check=True)
video = rootdir / 'lecture.mp4'
subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                '-f', 'lavfi', '-i', 'color=c=white:s=640x360:r=10:d=5',
                '-f', 'lavfi', '-i', 'color=c=blue:s=640x360:r=10:d=5',
                '-i', str(wav), '-filter_complex', '[0:v][1:v]concat=n=2:v=1:a=0[v]',
                '-map', '[v]', '-map', '2:a', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-t', '10', str(video)], check=True)

def fail_dialog(title, message, **kwargs):
    raise AssertionError(f'unexpected dialog {title}: {message}')
messagebox.showerror = fail_dialog
messagebox.showwarning = fail_dialog
messagebox.showinfo = fail_dialog
root = tk.Tk()
ui = app.VideoToolApp(root)
assert ui.scene_threshold_var.get() == '0.05'
assert ui.scene_threshold_box.current() == 3
assert len(ui.scene_threshold_box['values']) == 6
for index, threshold in enumerate(('0.30', '0.15', '0.10', '0.05', '0.02', '0.01')):
    assert threshold in ui.scene_threshold_box['values'][index]

def select_threshold(index):
    ui.scene_threshold_box.current(index)
    ui.scene_threshold_box.event_generate('<<ComboboxSelected>>')
    root.update()
    assert ui.scene_threshold_var.get() == app.SLIDE_THRESHOLDS[index]

# Exercise the actual selection event, durable settings and a fresh application instance.
select_threshold(5)
ui._on_close()
assert json.loads((rootdir / 'settings.json').read_text(encoding='utf-8'))['scene_threshold'] == 0.01
root = tk.Tk()
ui = app.VideoToolApp(root)
assert ui.scene_threshold_var.get() == '0.01'
assert ui.scene_threshold_box.current() == 5
select_threshold(3)
ui.model_var.set('tiny')
ui.lang_var.set('en')

def run(name, mode, timestamp=False, also=False, source=video, expect_error=False):
    ui._clear_files()
    ui._append_paths([str(source)])
    assert len(ui.files) == 1, (name, 'input not added')
    output = rootdir / name
    output.mkdir()
    ui.output_var.set(str(output))
    ui.mode_var.set(mode)
    ui._on_mode_change()
    ui.timestamp_json_var.set(timestamp)
    ui.also_transcribe_var.set(also)
    ui._on_mode_change()
    if mode == app.MODE_SLIDES:
        assert (str(ui.model_box['state']) != 'disabled') == also
        assert (str(ui.language_entry['state']) != 'disabled') == also
    ui.start_btn.invoke()
    deadline = time.monotonic() + 900
    while ui.busy and time.monotonic() < deadline:
        root.update()
        time.sleep(0.05)
    root.update()
    assert not ui.busy, f'{name}: timeout'
    item = ui.files[0]
    expected = app.STATUS_ERROR if expect_error else app.STATUS_DONE
    assert item.status == expected, (name, item.status, item.message, ui.status_var.get())
    if expect_error:
        assert ui.status_var.get() != ui._('finished'), ui.status_var.get()
    print(f'{name}: {item.status}, {ui.status_var.get()}', flush=True)
    return output

def probe(path):
    result = subprocess.run([ffprobe, '-v', 'error', '-show_streams', '-of', 'json', str(path)],
                            check=True, capture_output=True, text=True)
    return json.loads(result.stdout)['streams']

def transcript(out, timestamp, combined=False):
    folder = out / 'lecture_lecture' if combined else out
    txt = (folder / 'lecture.txt').read_text(encoding='utf-8')
    assert txt.strip(), 'empty real transcription'
    if timestamp:
        json_path = folder / ('transcript.json' if combined else 'lecture.transcript.json')
        data = json.loads(json_path.read_text(encoding='utf-8'))
        assert data['segments'], data
        assert all(0 <= s['start_time'] <= s['end_time'] <= 10.1 and s['text'].strip()
                   for s in data['segments']), data

def slides(out, stem='lecture'):
    folder = out / f'{stem}_lecture'
    data = json.loads((folder / 'images.json').read_text(encoding='utf-8'))
    candidates = data['candidates']
    assert len(candidates) >= 2, candidates
    if stem == 'lecture':
        assert candidates[0]['start_time'] < 1 and any(4.5 <= c['capture_time'] <= 5.5 for c in candidates), candidates
    for c in candidates:
        image = folder / c['file']
        assert image.is_file()
        stream = probe(image)[0]
        assert (stream['width'], stream['height']) == (640, 360), stream
    return data

try:
    output = run('resize', app.MODE_RESIZE)
    streams = probe(output / 'lecture_resized.mp4')
    assert any(s['codec_type'] == 'video' and s['width'] == 1280 and s['height'] == 720 for s in streams)
    output = run('audio', app.MODE_EXTRACT)
    assert any(s['codec_type'] == 'audio' for s in probe(output / ('lecture.' + ui.audio_fmt_var.get())))
    output = run('plain', app.MODE_TRANSCRIBE)
    transcript(output, False)
    assert {p.name for p in output.iterdir()} == {'lecture.txt'}
    output = run('timestamp', app.MODE_TRANSCRIBE, timestamp=True)
    transcript(output, True)
    assert {p.name for p in output.iterdir()} == {'lecture.txt', 'lecture.transcript.json'}
    output = run('slides', app.MODE_SLIDES)
    slides(output)
    assert {p.name for p in output.iterdir()} == {'lecture_lecture'}
    assert {p.name for p in (output / 'lecture_lecture').iterdir()} == {'images', 'images.json'}
    output = run('combined', app.MODE_SLIDES, also=True)
    transcript(output, True, combined=True)
    slides(output)
    assert {p.name for p in output.iterdir()} == {'lecture_lecture'}
    assert {p.name for p in (output / 'lecture_lecture').iterdir()} == {
        'images', 'images.json', 'lecture.txt', 'transcript.json'
    }
    # The mid-gray transition is below 0.30 but above 0.01; the white
    # transition is large. Both runs use the same real video and GUI path.
    subtle = rootdir / 'subtle.mp4'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=c=black:s=640x360:r=10:d=2',
                    '-f', 'lavfi', '-i', 'color=c=0x202020:s=640x360:r=10:d=2',
                    '-f', 'lavfi', '-i', 'color=c=white:s=640x360:r=10:d=2',
                    '-filter_complex', '[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]',
                    '-map', '[v]', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(subtle)], check=True)
    select_threshold(0)
    low = slides(run('threshold_low', app.MODE_SLIDES, source=subtle), 'subtle')
    select_threshold(5)
    high = slides(run('threshold_high', app.MODE_SLIDES, source=subtle), 'subtle')
    assert low['detector']['parameters']['threshold'] == 0.30, low
    assert high['detector']['parameters']['threshold'] == 0.01, high
    assert len(high['candidates']) > len(low['candidates']), (low, high)
    assert not any(1.8 <= c['capture_time'] <= 2.2 for c in low['candidates']), low
    assert any(1.8 <= c['capture_time'] <= 2.2 for c in high['candidates']), high
    print('Threshold persistence and real media sensitivity verified', flush=True)
    broken = rootdir / 'broken.mp4'
    broken.write_bytes(b'not a media file')
    run('failure', app.MODE_RESIZE, source=broken, expect_error=True)
    print('Installed GUI real-media E2E passed', flush=True)
finally:
    ui._on_close()
