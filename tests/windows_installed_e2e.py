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
# The installed VERSION file is the only source of the version shown in the title and the About dialog.
expected_version = os.environ['VIDEOTOOL_EXPECTED_VERSION']
assert (Path(os.environ['VIDEOTOOL_HOME']) / 'VERSION').read_text(encoding='utf-8').strip() == expected_version
assert root.title() == f'VideoTool v{expected_version}', root.title()

def dialog_labels():
    labels, stack = [], [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    while stack:
        widget = stack.pop()
        stack.extend(widget.winfo_children())
        if widget.winfo_class() in ('TLabel', 'Label'):
            labels.append(str(widget.cget('text')))
    return labels

ui._show_author()
root.update()
about = dialog_labels()
assert any(f'v{expected_version}' in text for text in about), about
for widget in [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]:
    widget.destroy()
root.update()
print(f'Title bar and About dialog show v{expected_version} from the installed VERSION', flush=True)
assert not ui.timestamp_json_var.get()
assert ui.also_transcribe_var.get()
assert ui.output_resolution_var.get() == 'original'
assert ui.output_resolution_box.current() == 0
assert len(ui.output_resolution_box['values']) == 5
assert ui.scene_threshold_var.get() == '0.05'
assert ui.scene_threshold_box.current() == 3
assert len(ui.scene_threshold_box['values']) == 6
for index, threshold in enumerate(('0.30', '0.15', '0.10', '0.05', '0.02', '0.01')):
    assert threshold in ui.scene_threshold_box['values'][index]

def select_threshold(index):
    root.update()
    ui.scene_threshold_box.current(index)
    ui.scene_threshold_box.event_generate('<<ComboboxSelected>>')
    root.update()
    assert ui.scene_threshold_var.get() == app.SLIDE_THRESHOLDS[index]

def select_resolution(index, value):
    root.update()
    ui.output_resolution_box.current(index)
    ui.output_resolution_box.event_generate('<<ComboboxSelected>>')
    root.update()
    assert ui.output_resolution_var.get() == value

# Removing selected rows must not delete their original files or other rows.
second_video = rootdir / 'second.mp4'
second_video.write_bytes(video.read_bytes())
ui._append_paths([str(video), str(second_video)])
assert len(ui.files) == 2
ui.tree.selection_set(ui.tree.get_children()[0])
ui.btn_remove_files.invoke()
root.update()
assert len(ui.files) == 1 and Path(ui.files[0].path) == second_video
assert video.is_file() and second_video.is_file()
ui._clear_files()

# Exercise the actual selection event, durable settings and a fresh application instance.
select_threshold(5)
select_resolution(4, '640x360')
ui._on_close()
assert json.loads((rootdir / 'settings.json').read_text(encoding='utf-8'))['scene_threshold'] == 0.01
assert json.loads((rootdir / 'settings.json').read_text(encoding='utf-8'))['output_resolution'] == '640x360'
root = tk.Tk()
ui = app.VideoToolApp(root)
assert ui.output_resolution_var.get() == '640x360'
assert ui.output_resolution_box.current() == 4
select_resolution(0, 'original')
assert ui.scene_threshold_var.get() == '0.01'
assert ui.scene_threshold_box.current() == 5
select_threshold(3)
ui.model_var.set('tiny')
ui.lang_var.set('en')

def run(name, mode, timestamp=False, also=False, source=video, expect_error=False, output=None):
    ui._clear_files()
    ui._append_paths([str(source)])
    assert len(ui.files) == 1, (name, 'input not added')
    if output is None:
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

def slides(out, stem='lecture', dimensions=(640, 360), resolution=None):
    folder = out / f'{stem}_lecture'
    data = json.loads((folder / 'images.json').read_text(encoding='utf-8'))
    assert data['output_resolution'] == resolution, data
    candidates = data['candidates']
    assert len(candidates) >= 2, candidates
    if stem == 'lecture':
        assert candidates[0]['start_time'] < 1 and any(4.5 <= c['capture_time'] <= 5.5 for c in candidates), candidates
    for c in candidates:
        image = folder / c['file']
        assert image.is_file()
        stream = probe(image)[0]
        assert (stream['width'], stream['height']) == dimensions, stream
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
    # A larger requested bound must not enlarge a 640x360 source.
    select_resolution(1, '1920x1080')
    slides(run('no_upscale', app.MODE_SLIDES), resolution=[1920, 1080])
    # 4:3 content is fitted inside the selected 16:9 bound without distortion.
    four_by_three = rootdir / 'four_by_three.mp4'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=c=white:s=800x600:r=10:d=2',
                    '-f', 'lavfi', '-i', 'color=c=blue:s=800x600:r=10:d=2',
                    '-filter_complex', '[0:v][1:v]concat=n=2:v=1:a=0[v]',
                    '-map', '[v]', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(four_by_three)], check=True)
    select_resolution(4, '640x360')
    slides(run('four_by_three', app.MODE_SLIDES, source=four_by_three),
           'four_by_three', dimensions=(480, 360), resolution=[640, 360])
    select_resolution(0, 'original')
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

    # Audio-less real-structure clip: extract/transcribe skip, slides continue.
    # Reuse the same white/blue transition that the with-audio lecture fixture uses.
    silent = rootdir / 'silent.mp4'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=c=white:s=640x360:r=10:d=5',
                    '-f', 'lavfi', '-i', 'color=c=blue:s=640x360:r=10:d=5',
                    '-filter_complex', '[0:v][1:v]concat=n=2:v=1:a=0[v]',
                    '-map', '[v]', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-t', '10',
                    str(silent)], check=True)
    select_threshold(3)
    ui._clear_files()
    ui._append_paths([str(silent), str(video)])
    out_skip = rootdir / 'no_audio_batch'
    out_skip.mkdir()
    ui.output_var.set(str(out_skip))
    ui.mode_var.set(app.MODE_EXTRACT)
    ui._on_mode_change()
    ui.start_btn.invoke()
    deadline = time.monotonic() + 900
    while ui.busy and time.monotonic() < deadline:
        root.update()
        time.sleep(0.05)
    root.update()
    assert ui.files[0].status == app.STATUS_DONE and ui.files[1].status == app.STATUS_DONE, (
        ui.files[0].status, ui.files[0].message, ui.files[1].status, ui.files[1].message)
    log_text = ui.log.get('1.0', 'end')
    assert f'{silent.name} この動画ファイルは音声なしです。' in log_text, log_text
    assert not list(out_skip.glob(silent.stem + '.*'))
    assert list(out_skip.glob(video.stem + '.*')), list(out_skip.iterdir())
    run('silent_transcribe', app.MODE_TRANSCRIBE, source=silent)
    assert f'{silent.name} この動画ファイルは音声なしです。' in ui.log.get('1.0', 'end')
    assert not (rootdir / 'silent_transcribe' / 'silent.txt').exists()
    slides(run('silent_slides', app.MODE_SLIDES, source=silent), 'silent')
    out_combined = run('silent_combined', app.MODE_SLIDES, also=True, source=silent)
    slides(out_combined, 'silent')
    assert {p.name for p in (out_combined / 'silent_lecture').iterdir()} == {'images', 'images.json'}
    assert f'{silent.name} この動画ファイルは音声なしです。' in ui.log.get('1.0', 'end')
    print('No-audio skip and slide-continue verified', flush=True)

    # 2.0.2: finished images survive a cancel, a GUI re-run continues from them with
    # the same frames as the full-decode method, and changed settings are refused untouched.
    from lib.cancel import CancelToken, CancelledError
    from lib.lecture.capture import capture_slides
    from lib.lecture.models import LectureOptions
    from lib.lecture.use_case import run_lecture_job
    colours = ['red', 'blue', 'green', 'yellow', 'white', 'gray']
    steps_base = rootdir / 'steps_base.mp4'
    colour_inputs = []
    for colour in colours:
        colour_inputs += ['-f', 'lavfi', '-i', f'color=c={colour}:s=640x360:r=10:d=2']
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', *colour_inputs,
                    '-filter_complex', ''.join(f'[{i}:v]' for i in range(len(colours))) + f'concat=n={len(colours)}:v=1:a=0[v]',
                    '-map', '[v]', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(steps_base)], check=True)
    steps = rootdir / 'steps.mp4'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(steps_base),
                    '-c', 'copy', '-output_ts_offset', '2.5', str(steps)], check=True)

    def interrupt_after_three(folder):
        folder.mkdir()
        token = CancelToken()
        def stop(ratio, key, **kwargs):
            if key == 'capture_progress' and kwargs['current'] == 3:
                token.cancel()
        try:
            run_lecture_job(steps, folder, LectureOptions(False, True), progress_cb=stop, cancel=token)
        except CancelledError:
            pass
        else:
            raise AssertionError('job was not cancelled')
        partial = folder / 'steps_lecture.partial'
        assert sorted(p.name for p in (partial / 'images').iterdir()) == ['c000001.png', 'c000002.png', 'c000003.png']
        assert not (folder / 'steps_lecture').exists()
        return partial

    # Record every FFmpeg command of the capture module to prove the seek method is
    # used with the bundled Windows FFmpeg (a silent fall-back would still pass the
    # byte comparison below but would not fix the slow capture).
    import lib.lecture.capture as capture_module
    capture_commands = []
    original_run = capture_module._run
    def recording_run(cmd, cancel):
        capture_commands.append(list(cmd))
        return original_run(cmd, cancel)
    capture_module._run = recording_run

    resumed = rootdir / 'resume_gui'
    interrupt_after_three(resumed)
    run('resume_gui', app.MODE_SLIDES, source=steps, output=resumed)
    saves = [c for c in capture_commands if '-frames:v' in c and '-y' in c]
    assert len(saves) == len(colours), (len(saves), saves)
    assert all('-ss' in c and c.index('-ss') < c.index('-i') for c in saves), saves
    data = slides(resumed, 'steps')
    assert [round(c['start_time']) for c in data['candidates']] == [0, 2, 4, 6, 8, 10], data['candidates']
    assert {p.name for p in resumed.iterdir()} == {'steps_lecture'}
    assert {p.name for p in (resumed / 'steps_lecture').iterdir()} == {'images', 'images.json'}
    reference = rootdir / 'reference'
    reference.mkdir()
    full_decode = capture_slides(steps, reference)
    assert [c['start_time'] for c in data['candidates']] == [c['start_time'] for c in full_decode]
    for got, want in zip(data['candidates'], full_decode):
        assert (resumed / 'steps_lecture' / got['file']).read_bytes() == (reference / want['file']).read_bytes(), got['id']

    mismatch = rootdir / 'mismatch_gui'
    kept = interrupt_after_three(mismatch)
    select_threshold(4)
    run('mismatch_gui', app.MODE_SLIDES, source=steps, expect_error=True, output=mismatch)
    select_threshold(3)
    assert str(kept) in ui.log.get('1.0', 'end'), ui.log.get('1.0', 'end')
    assert sorted(p.name for p in (kept / 'images').iterdir()) == ['c000001.png', 'c000002.png', 'c000003.png']
    assert not (mismatch / 'steps_lecture').exists()
    capture_module._run = original_run
    print('Interrupted slide job kept its images, resumed with identical frames, and refused changed settings', flush=True)

    broken = rootdir / 'broken.mp4'
    broken.write_bytes(b'not a media file')
    run('failure', app.MODE_RESIZE, source=broken, expect_error=True)
    print('Installed GUI real-media E2E passed', flush=True)
finally:
    ui._on_close()
