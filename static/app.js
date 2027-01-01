const $ = (selector) => document.querySelector(selector);
const form = $('#upload-form');
let jobId = null;
let osmd = null;
let chart = null;
let cursor = null;
let lastBar = -1;
let playbackFrame = null;
let activePlayer = null;

function setSensitivityInput(range, output) {
  range.addEventListener('input', () => output.textContent = Number(range.value).toFixed(2).replace(/0$/, '') + '×');
}
setSensitivityInput($('[name=sensitivity]'), $('#sensitivity-out'));
setSensitivityInput($('#rq-sensitivity'), $('#rq-out'));

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  if (!String(data.get('bpm') || '').trim()) data.delete('bpm');
  $('#status').classList.remove('hidden');
  $('#result').classList.add('hidden');
  $('#status-label').textContent = 'Uploading';
  $('#status-progress').textContent = 'Sending audio…';
  document.querySelectorAll('.steps span').forEach((item) => item.className = '');
  try {
    const response = await fetch('/api/jobs', { method: 'POST', body: data });
    if (!response.ok) {
      const payload = await response.json();
      const detail = Array.isArray(payload.detail)
        ? payload.detail.map((item) => item.msg || item).join(', ')
        : (payload.detail || 'Upload failed');
      throw new Error(detail);
    }
    const job = await response.json();
    jobId = job.id;
    poll(job.id);
  } catch (error) {
    $('#status-label').textContent = 'Error';
    $('#status-progress').textContent = error.message;
  }
});

async function poll(id) {
  const response = await fetch(`/api/jobs/${id}`);
  const job = await response.json();
  updateStatus(job);
  if (job.stage === 'done') {
    showResult(job);
    return;
  }
  if (job.stage === 'error') return;
  setTimeout(() => poll(id), 1000);
}

function updateStatus(job) {
  const order = ['separate', 'transcribe', 'engrave', 'done'];
  const index = order.indexOf(job.stage);
  $('#status-label').textContent = job.stage === 'queued' ? 'Queued' : job.stage[0].toUpperCase() + job.stage.slice(1);
  $('#status-progress').textContent = job.progress;
  document.querySelectorAll('.steps span').forEach((item) => {
    const itemIndex = order.indexOf(item.dataset.stage);
    item.className = itemIndex < index ? 'done' : itemIndex === index ? 'active' : '';
  });
}

async function showResult(job) {
  $('#status').classList.add('hidden');
  $('#upload-card').classList.add('hidden');
  $('#result').classList.remove('hidden');
  $('#score-title').textContent = job.title || 'Drums';
  $('#original').src = job.files.original;
  $('#drums').src = job.files.drums;
  const noDrumsToggle = $('#no-drums-toggle');
  noDrumsToggle.checked = false;
  noDrumsToggle.dataset.originalSrc = job.files.original;
  noDrumsToggle.dataset.noDrumsSrc = job.files.no_drums;
  $('#download-xml').href = job.files.musicxml;
  $('#download-midi').href = job.files.midi;
  $('#download-wav').href = job.files.drums_export;
  const exportDrums = $('#export-drums');
  exportDrums.href = job.files.drums_export;
  const exportMidiHeader = $('#export-midi-header');
  exportMidiHeader.dataset.url = job.files.midi;
  const safeTitle = String(job.title || 'Drums')
    .replace(/[<>:"/\\|?*\x00-\x1F]/g, '-')
    .replace(/\s+/g, ' ')
    .trim();
  exportDrums.download = `${safeTitle || 'Drums'}-drums.flac`;
  exportMidiHeader.dataset.filename = `${safeTitle || 'Drums'}-drums.mid`;
  $('#download-wav').download = exportDrums.download;
  $('#download-midi').download = exportMidiHeader.download;
  chart = job.chart;
  $('#bpm').textContent = Math.round(chart.bpm);
  $('#bars').textContent = chart.bar_starts.length;

  const xmlResponse = await fetch(job.files.musicxml);
  const xml = await xmlResponse.text();
  if (!osmd) {
    osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay('osmd', {
      autoResize: true,
      drawTitle: false,
      drawSubtitle: false,
      followCursor: true,
      cursorOptions: { type: 0, color: '#1d5a42', alpha: 0.8, follow: true }
    });
  }
  await osmd.load(xml);
  osmd.render();
  if (typeof osmd.cursor !== 'undefined') {
    cursor = osmd.cursor;
    cursor.show();
  }
  window.drumscribeOSMD = osmd;
  window.drumscribeCursor = cursor;
  setupAudioCursor();
}

function setupAudioCursor() {
  const original = $('#original');
  const drums = $('#drums');
  activePlayer = null;

  if (cursor) {
    try { cursor.hide(); } catch (_) {}
  }

  let highlight = null;
  let highlightedBar = -1;

  function highlightBar(barIndex) {
    if (highlightedBar === barIndex) return;
    highlightedBar = barIndex;

    const svg = document.querySelector('#osmd svg');
    if (!svg) return;

    if (!highlight || highlight.ownerSVGElement !== svg) {
      highlight = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      highlight.setAttribute('id', 'green-bar-highlight');
      highlight.setAttribute('rx', '4');
      highlight.setAttribute('fill', '#d9ef77');
      highlight.setAttribute('fill-opacity', '0.72');
      highlight.setAttribute('stroke', '#1d5a42');
      highlight.setAttribute('stroke-width', '4');
      svg.insertBefore(highlight, svg.firstChild);
    }

    const svgRect = svg.getBoundingClientRect();
    const labels = [...svg.querySelectorAll('text')]
      .filter((text) => /^\d+$/.test(text.textContent.trim()))
      .map((text) => {
        const rect = text.getBoundingClientRect();
        return {
          number: Number(text.textContent.trim()),
          x: rect.left - svgRect.left,
          y: rect.top - svgRect.top,
        };
      })
      .sort((a, b) => a.number - b.number);

    let label = labels.find((item) => item.number === barIndex + 1);
    const shortScore = (chart?.bar_starts || []).length <= 12;
    if (shortScore) label = null;
    if (!label && labels.length && !shortScore) {
      label = labels.reduce((closest, item) =>
        Math.abs(item.number - (barIndex + 1)) < Math.abs(closest.number - (barIndex + 1))
          ? item : closest,
      labels[0]);
    }

    let x = 40;
    let y = 40;
    let width = 640;

    if (label) {      y = label.y - 64;
      x = label.x - 10;

      const sameRow = labels
        .filter((item) => Math.abs(item.y - label.y) < 40)
        .sort((a, b) => a.number - b.number);
      const next = sameRow.find((item) => item.number > label.number);

      if (next) {
        width = Math.max(80, next.x - label.x);
      } else {
        const rightBoundary = [...svg.querySelectorAll('rect')]
          .map((rect) => rect.getBoundingClientRect())
          .filter((rect) => rect.height > 35)
          .filter((rect) => Math.abs((rect.top - svgRect.top) - (label.y - 6)) < 55)
          .map((rect) => rect.right - svgRect.left)
          .sort((a, b) => b - a)[0];
        width = rightBoundary ? Math.max(80, rightBoundary - x) : 640;
      }
    } else {
      const bars = chart ? (chart.bar_starts || []).length : 1;
      width = 640 / Math.max(1, bars);
      x = 40 + barIndex * width;
    }

    highlight.setAttribute('x', String(Math.max(40, x)));
    highlight.setAttribute('y', String(Math.max(0, y)));
    highlight.setAttribute('width', String(width));
    highlight.setAttribute('height', '160');

    try { highlight.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (_) {}
  }

  function syncCursor(audio) {
    if (!chart) return;

    const elapsed = Number(audio.currentTime) || 0;
    const starts = chart.bar_starts || [];
    let bar = 0;
    for (let i = 0; i < starts.length; i++) {
      if (starts[i] <= elapsed) bar = i;
      else break;
    }

    $('#current-bar').textContent = `${bar + 1} of ${starts.length}`;
    highlightBar(bar);
  }

  function animateCursor(audio) {
    syncCursor(audio);
    if (!audio.paused && !audio.ended) {
      playbackFrame = requestAnimationFrame(() => animateCursor(audio));
    }
  }

  function connectPlayer(audio) {
    const other = audio === original ? drums : original;
    audio.addEventListener('pointerdown', () => {
      activePlayer = audio;
    });
    audio.addEventListener('focus', () => {
      activePlayer = audio;
    });
    audio.addEventListener('play', () => {
      activePlayer = audio;
      other.pause();
      if (playbackFrame) cancelAnimationFrame(playbackFrame);
      animateCursor(audio);
    });
    audio.addEventListener('timeupdate', () => syncCursor(audio));
    audio.addEventListener('pause', () => {
      if (playbackFrame) cancelAnimationFrame(playbackFrame);
      syncCursor(audio);
    });
    audio.addEventListener('seeked', () => syncCursor(audio));
    audio.addEventListener('ended', () => syncCursor(audio));
  }

  highlightedBar = -1;
  connectPlayer(original);
  connectPlayer(drums);
  syncCursor(original);
}

function formatPlayerTime(seconds) {
  if (!Number.isFinite(seconds)) return '0:00';
  const minutes = Math.floor(seconds / 60);
  const remaining = Math.floor(seconds % 60);
  return `${minutes}:${String(remaining).padStart(2, '0')}`;
}

document.querySelectorAll('.custom-player').forEach((player) => {
  const audio = player.querySelector('audio');
  const playButton = player.querySelector('.player-play');
  const time = player.querySelector('.player-time');
  const seek = player.querySelector('.player-seek');
  const speed = player.querySelector('.player-speed');
  const volume = player.querySelector('.player-volume');

  playButton.addEventListener('click', () => {
    if (audio.paused) audio.play().catch(() => {});
    else audio.pause();
  });
  audio.addEventListener('play', () => { playButton.textContent = '❚❚'; });
  audio.addEventListener('pause', () => { playButton.textContent = '▶'; });
  audio.addEventListener('ended', () => { playButton.textContent = '▶'; });
  audio.addEventListener('timeupdate', () => {
    if (!seek.matches(':active') && Number.isFinite(audio.duration)) {
      seek.value = String((audio.currentTime / audio.duration) * 100);
    }
    time.textContent = `${formatPlayerTime(audio.currentTime)} / ${formatPlayerTime(audio.duration)}`;
  });
  audio.addEventListener('loadedmetadata', () => {
    time.textContent = `0:00 / ${formatPlayerTime(audio.duration)}`;
  });
  seek.addEventListener('input', () => {
    if (Number.isFinite(audio.duration)) {
      audio.currentTime = (Number(seek.value) / 100) * audio.duration;
    }
  });
  speed.addEventListener('change', () => {
    audio.playbackRate = Number(speed.value);
  });
  volume.addEventListener('input', () => {
    audio.volume = Number(volume.value);
  });
});

const noDrumsToggle = $('#no-drums-toggle');
noDrumsToggle.addEventListener('change', () => {
  const original = $('#original');
  const wasPlaying = !original.paused;
  const position = Number(original.currentTime) || 0;
  const playbackRate = original.playbackRate;
  original.src = noDrumsToggle.checked
    ? noDrumsToggle.dataset.noDrumsSrc
    : noDrumsToggle.dataset.originalSrc;
  original.load();
  original.playbackRate = playbackRate;
  original.addEventListener('loadedmetadata', () => {
    original.currentTime = Math.min(position, Number.isFinite(original.duration) ? original.duration : position);
    if (wasPlaying) original.play().catch(() => {});
  }, { once: true });
});

document.addEventListener('keydown', (event) => {
  if (event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;

  const target = event.target;
  if (target instanceof HTMLElement) {
    const isEditable = target.isContentEditable
      || target.tagName === 'INPUT'
      || target.tagName === 'TEXTAREA'
      || target.tagName === 'SELECT'
      || target.tagName === 'BUTTON'
      || target.tagName === 'A';
    if (isEditable) return;
  }

  const player = activePlayer || $('#original');
  if (!player) return;

  if (event.code === 'Space') {
    event.preventDefault();
    if (player.paused || player.ended) {
      player.play().catch(() => {});
    } else {
      player.pause();
    }
  } else if (event.key.toLowerCase() === 'b') {
    event.preventDefault();
    player.currentTime = Math.max(0, (Number(player.currentTime) || 0) - 5);
  } else if (event.key.toLowerCase() === 't') {
    event.preventDefault();
    player.currentTime = 0;
  }
});

$('#requantize').addEventListener('click', async () => {
  if (!jobId) return;
  const data = new FormData();
  data.set('sensitivity', $('#rq-sensitivity').value);
  const bpm = $('#rq-bpm').value;
  if (bpm) data.set('bpm', bpm);
  data.set('rotation', $('#rq-rotation').value);
  $('#requantize').disabled = true;
  const response = await fetch(`/api/jobs/${jobId}/requantize`, { method: 'POST', body: data });
  $('#requantize').disabled = false;
  if (!response.ok) throw new Error((await response.json()).detail || 'Re-quantize failed');
  showResult(await response.json());
});

$('#print').addEventListener('click', () => window.print());

$('#export-midi-header').addEventListener('click', async () => {
  const button = $('#export-midi-header');
  const url = button.dataset.url;
  if (!url) return;

  button.disabled = true;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error('Could not download the MIDI file');
    const blob = await response.blob();
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = button.dataset.filename || 'drums.mid';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(downloadUrl);
  } catch (error) {
    alert(error.message);
  } finally {
    button.disabled = false;
  }
});


$('#choose-another').addEventListener('click', () => {
  if (playbackFrame) cancelAnimationFrame(playbackFrame);
  const original = $('#original');
  const drums = $('#drums');
  original.pause();
  drums.pause();
  original.removeAttribute('src');
  drums.removeAttribute('src');
  original.load();
  drums.load();
  $('#result').classList.add('hidden');
  $('#status').classList.add('hidden');
  $('#upload-card').classList.remove('hidden');
  form.reset();
  jobId = null;
  chart = null;
  cursor = null;
  lastBar = -1;
  window.scrollTo({ top: 0, behavior: 'smooth' });
});
